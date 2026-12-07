"""A rede com consenso, de verdade: 4 processos, HTTP, blocos certificados.

Sobe 3 validadores e 1 nó de entrada (que NÃO é validador) em processos
separados, cada um com seu CAPSULA_HOME, e conversa com eles por HTTP como um
navegador faria. Nada de mock: é o mesmo `uvicorn capsula.api.main:app` que roda
em produção.

O que precisa valer:
  - nenhum nó minera sozinho: bloco só nasce com quórum de validadores;
  - um pedido feito no nó de entrada (que não vota) vira bloco em todos;
  - todos os nós terminam com a MESMA chain (mesmo hash de topo);
  - a transferência precisa da transação assinada no navegador (X-Capsula-Tx);
  - repetir a mesma requisição assinada em OUTRO nó não gasta o dinheiro duas
    vezes (o nonce já está na chain);
  - evento forjado injetado direto em /consenso/evento nunca vira bloco.

CAPSULA_TESTE_MANTER=1 guarda a pasta dos nós (ledger, votos, logs) depois do
teste, para investigar uma falha.
"""

import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import httpx  # noqa: E402
from capsula.crypto.capsula_assinatura import SigningKey  # noqa: E402

from capsula.auth import requisicao_assinada as RA  # noqa: E402
from capsula.consenso import autorizacao as A  # noqa: E402
from capsula.wallet.capsula_wallet import Wallet  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="capsula_rede_consenso_"))
ALICE = Wallet.from_seed("camera current regret cable negative control erode movie sponsor large roast regular")
BOB = Wallet.from_seed("abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about")

VALIDADORES = 3          # quórum 3 (2*3//3+1): todos precisam concordar
SEGREDO_WEBHOOK = "segredo-de-teste"


# ---------------------------------------------------------------------------
# Subir a rede
# ---------------------------------------------------------------------------

def porta_livre() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class No:
    def __init__(self, nome: str, porta: int, chave: SigningKey | None, operador: SigningKey | None):
        self.nome = nome
        self.porta = porta
        self.url = f"http://127.0.0.1:{porta}"
        self.home = TMP / nome
        (self.home / "node").mkdir(parents=True, exist_ok=True)
        self.chave = chave
        self.operador = operador
        self.proc: subprocess.Popen | None = None

    def escrever_peers(self, urls: list[str]) -> None:
        (self.home / "node" / "peers.json").write_text(json.dumps(urls), encoding="utf-8")

    def iniciar(self, config: Path) -> None:
        env = dict(os.environ)
        env.update({
            "CAPSULA_HOME": str(self.home),
            "CAPSULA_REDE_CONFIG": str(config),
            "CAPSULA_PEERS_PERMITIR_LOCAL": "1",
            "CAPSULA_SELF_URL": self.url,
            "CAPSULA_SYNC_INTERVALO": "1",
            "CAPSULA_SPAM_ENABLED": "0",
            "CAPSULA_BUY_WEBHOOK_SECRET": SEGREDO_WEBHOOK,
            "CAPSULA_PIX_KEY": "pix-de-teste",
            "PYTHONPATH": str(RAIZ),
            "PYTHONIOENCODING": "utf-8",
        })
        if self.chave:
            env["CAPSULA_VALIDADOR_CHAVE"] = bytes(self.chave).hex()
        if self.operador:
            env["CAPSULA_OPERADOR_CHAVE"] = bytes(self.operador).hex()
        log = open(TMP / f"{self.nome}.log", "wb")
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "capsula.api.main:app",
             "--host", "127.0.0.1", "--port", str(self.porta), "--log-level", "warning"],
            cwd=str(RAIZ), env=env, stdout=log, stderr=subprocess.STDOUT)

    def parar(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def log(self) -> str:
        try:
            return (TMP / f"{self.nome}.log").read_text(encoding="utf-8", errors="replace")[-3000:]
        except Exception:
            return ""

    # ---- HTTP ----
    def get(self, caminho: str, **kw):
        return httpx.get(self.url + caminho, timeout=10.0, **kw)

    def head_chain(self) -> dict:
        return self.get("/chain/head").json()

    def saldo(self, endereco: str) -> float:
        r = self.get(f"/token/balance?address={endereco}")
        return float(r.json().get("balance") or 0)


def assinado(carteira, metodo, caminho, corpo=b"", *, tx=None, nonce=None, ts=None):
    """O mesmo pedido que chaves.js monta no navegador: (cabeçalhos, corpo que viaja).

    As assinaturas vão na frente do corpo: são grandes demais para cabeçalho.
    """
    ts = str(int(ts if ts is not None else time.time()))
    nonce = nonce or secrets.token_hex(16)
    sk = carteira._auth_signing_key()
    assinatura = sk.sign(RA.mensagem(metodo, caminho, ts, nonce, corpo)).signature
    assinatura_tx = b""
    h = {"X-Capsula-Chave": carteira.auth_public_key, "X-Capsula-Ts": ts, "X-Capsula-Nonce": nonce,
         "X-Capsula-Assinatura": RA.NO_CORPO, "Content-Type": "application/json"}
    if tx:
        msg = A.mensagem_tx(carteira.address, nonce, tx["para"], tx["valor"], tx.get("token") or "CEDUCOIN")
        assinatura_tx = sk.sign(msg).signature
        h["X-Capsula-Tx"] = json.dumps(tx)
    return h, RA.embrulhar(assinatura, corpo, assinatura_tx)


def post(no: No, carteira, caminho, dados, **kw):
    corpo = json.dumps(dados).encode()
    h, viaja = assinado(carteira, "POST", caminho, corpo, **kw)
    return httpx.post(no.url + caminho, content=viaja, headers=h, timeout=15.0)


def esperar(condicao, segundos=30.0, passo=0.5, oquê=""):
    limite = time.time() + segundos
    ultimo = None
    while time.time() < limite:
        ultimo = condicao()
        if ultimo:
            return ultimo
        time.sleep(passo)
    raise AssertionError(f"tempo esgotado esperando {oquê} (último: {ultimo})")


def alturas(nos) -> dict:
    out = {}
    for n in nos:
        try:
            out[n.nome] = n.head_chain().get("index")
        except Exception as e:
            out[n.nome] = f"erro: {e}"
    return out


def subir_rede():
    chaves = [SigningKey.generate() for _ in range(VALIDADORES)]
    operador = SigningKey.generate()
    config = TMP / "rede.json"
    config.write_text(json.dumps({
        "nome": "teste-consenso",
        "validadores": [k.verify_key.encode().hex() for k in chaves],
        "operador": operador.verify_key.encode().hex(),
        "segundos_por_rodada": 2.0,
    }), encoding="utf-8")

    nos = [No(f"validador{i}", porta_livre(), chaves[i], None) for i in range(VALIDADORES)]
    # o nó de entrada não vota; tem a chave do operador porque é ele quem atende
    # o webhook do Pix (fato que nenhum nó consegue conferir sozinho)
    entrada = No("entrada", porta_livre(), None, operador)
    nos.append(entrada)

    urls = [n.url for n in nos]
    for n in nos:
        n.escrever_peers([u for u in urls if u != n.url])
        n.iniciar(config)

    def todos_de_pe():
        try:
            return all(n.get("/health").status_code == 200 for n in nos)
        except Exception:
            return False

    try:
        esperar(todos_de_pe, 90.0, oquê="os nós subirem")
    except AssertionError:
        for n in nos:
            print(f"--- log {n.nome} ---\n{n.log()}")
        raise
    return nos, entrada, config


# ---------------------------------------------------------------------------
# Testes
# ---------------------------------------------------------------------------

def rodar():
    nos, entrada, config = subir_rede()
    validadores = [n for n in nos if n.chave]
    try:
        test_status(nos, entrada)
        test_ninguem_minera_sozinho(nos, entrada)
        test_airdrop_do_operador_vira_bloco_em_todos(nos, entrada)
        test_compra_com_pix_credita_em_todos(nos, entrada)
        test_transferencia_assinada_no_navegador(nos, entrada)
        test_transferencia_sem_tx_nao_entra_na_chain(nos, entrada)
        test_repetir_a_mesma_requisicao_em_outro_no(nos, entrada, validadores)
        test_evento_forjado_injetado_no_consenso(nos, entrada, validadores)
        test_chains_identicas(nos)
    except Exception:
        for n in nos:
            try:
                print(f"--- {n.nome}: {n.get('/consenso/status').json()}")
            except Exception as e:
                print(f"--- {n.nome}: sem status ({e})")
            print(n.log()[-1500:])
        raise
    finally:
        for n in nos:
            n.parar()
        if os.environ.get("CAPSULA_TESTE_MANTER") != "1":
            shutil.rmtree(TMP, ignore_errors=True)
        else:
            print(f"(dados dos nos em {TMP})")


def test_status(nos, entrada):
    for n in nos:
        s = n.get("/consenso/status").json()
        assert s["ativo"] is True, (n.nome, s)
        assert s["validador"] == bool(n.chave), (n.nome, s)
        assert s["quorum"] == 3 and s["validadores"] == 3, s
    assert entrada.get("/chain/head").json()["consenso"] is True
    print("  OK 3 validadores + 1 nó de entrada; quórum 3, entrada não vota")


def test_ninguem_minera_sozinho(nos, entrada):
    r = httpx.post(entrada.url + "/ledger/mine", timeout=10.0)
    assert r.status_code == 409, r.text
    assert all(n.head_chain()["index"] == 1 for n in nos), alturas(nos)
    print("  OK /ledger/mine recusado e todos parados no genesis")


def _esperar_saldo(nos, endereco, valor, segundos=40.0):
    return esperar(lambda: all(abs(n.saldo(endereco) - valor) < 1e-9 for n in nos),
                   segundos, oquê=f"saldo {valor} de {endereco[:12]} em todos os nós")


def test_airdrop_do_operador_vira_bloco_em_todos(nos, entrada):
    r = httpx.post(entrada.url + "/token/airdrop", json={"address": ALICE.address}, timeout=15.0)
    assert r.status_code == 200, r.text
    valor = float(r.json().get("amount") or 0)
    assert valor > 0, r.text
    _esperar_saldo(nos, ALICE.address, valor)
    assert all(n.head_chain()["index"] >= 2 for n in nos), alturas(nos)
    print(f"  OK airdrop assinado pelo operador virou bloco certificado em todos os nós ({valor:g} CEDU)")


def test_compra_com_pix_credita_em_todos(nos, entrada):
    """Compra por Pix: só o operador atesta que o dinheiro chegou."""
    antes = entrada.saldo(ALICE.address)
    r = httpx.post(entrada.url + "/token/buy/create_order",
                   json={"address": ALICE.address, "amount_cedu": 10.0}, timeout=15.0)
    assert r.status_code == 200, r.text
    ordem = r.json()["order_id"]
    r = httpx.post(entrada.url + "/token/buy/webhook",
                   json={"order_id": ordem, "webhook_secret": SEGREDO_WEBHOOK}, timeout=15.0)
    assert r.status_code == 200, r.text
    _esperar_saldo(nos, ALICE.address, antes + 10.0)
    print("  OK compra por Pix confirmada pelo operador: 10 CEDU em todos os nós")


def test_transferencia_assinada_no_navegador(nos, entrada):
    antes_a, antes_b = entrada.saldo(ALICE.address), entrada.saldo(BOB.address)
    valor = 1.0
    r = post(entrada, ALICE, "/token/transfer", {"to": BOB.address, "amount": valor, "token": "CEDUCOIN"},
             tx={"para": BOB.address, "valor": A.para_micro(valor), "token": "CEDUCOIN"})
    assert r.status_code == 200, r.text
    _esperar_saldo(nos, BOB.address, antes_b + valor)
    # a taxa da rota também saiu (0.02), e em todos os nós
    esperado = round(antes_a - valor - 0.02, 8)
    esperar(lambda: all(abs(n.saldo(ALICE.address) - esperado) < 1e-9 for n in nos), 30.0,
            oquê="a taxa sair em todos os nós")
    assert entrada.get(f"/consenso/vez/{ALICE.auth_public_key}").status_code == 404   # não existe mais contador
    print("  OK transferência com X-Capsula-Tx e assinaturas no corpo: dinheiro e taxa iguais em todos os nós")


def test_transferencia_sem_tx_nao_entra_na_chain(nos, entrada):
    """Sem a transação assinada, o nó até aceita o pedido — mas o bloco não."""
    antes = entrada.saldo(BOB.address)
    r = post(entrada, ALICE, "/token/transfer", {"to": BOB.address, "amount": 1.0, "token": "CEDUCOIN"})
    assert r.status_code == 200, r.text          # o nó de entrada respondeu ok...
    time.sleep(8)
    for n in nos:                                 # ...mas nenhum validador põe isso num bloco
        assert abs(n.saldo(BOB.address) - antes) < 1e-9, (n.nome, n.saldo(BOB.address), antes)
    print("  OK débito sem transação assinada no navegador nunca vira bloco")


def test_repetir_a_mesma_requisicao_em_outro_no(nos, entrada, validadores):
    """Replay entre nós: a mesma requisição assinada, mandada a outro nó."""
    valor = 1.0
    caminho = "/token/transfer"
    corpo = json.dumps({"to": BOB.address, "amount": valor, "token": "CEDUCOIN"}).encode()
    cab, viaja = assinado(ALICE, "POST", caminho, corpo,
                          tx={"para": BOB.address, "valor": A.para_micro(valor), "token": "CEDUCOIN"})

    antes_b = entrada.saldo(BOB.address)
    r1 = httpx.post(entrada.url + caminho, content=viaja, headers=cab, timeout=15.0)
    assert r1.status_code == 200, r1.text
    _esperar_saldo(nos, BOB.address, antes_b + valor)

    outro = validadores[0]
    r2 = httpx.post(outro.url + caminho, content=viaja, headers=cab, timeout=15.0)
    # o nonce já está na chain: o outro nó recusa logo na porta
    assert r2.status_code == 401 and "repetida" in r2.text, (r2.status_code, r2.text)
    time.sleep(8)
    for n in nos:
        assert abs(n.saldo(BOB.address) - (antes_b + valor)) < 1e-9, (
            n.nome, "a repetição foi paga de novo", n.saldo(BOB.address))
    print(f"  OK mesma requisição repetida em outro nó (HTTP {r2.status_code}) não pagou duas vezes")


def test_evento_forjado_injetado_no_consenso(nos, entrada, validadores):
    """Nó malicioso manda o evento direto: sem prova do dono, nenhum bloco o leva."""
    antes = entrada.saldo(ALICE.address)
    evento = {
        "type": "TOKEN_TRANSFER", "address": "", "fingerprint": "", "bid": 0, "file_hash": "",
        "filename": None, "size_original": None, "timestamp": time.time(),
        "meta": {"token": "CEDUCOIN", "from": ALICE.address, "to": BOB.address, "amount": antes},
    }
    for n in validadores:
        httpx.post(n.url + "/consenso/evento", json={"evento": evento}, timeout=10.0)
    time.sleep(8)
    for n in nos:
        assert abs(n.saldo(ALICE.address) - antes) < 1e-9, (n.nome, "o roubo entrou", n.saldo(ALICE.address))
    print("  OK evento forjado aceito na fila, mas nenhum validador o põe num bloco")


def test_chains_identicas(nos):
    def iguais():
        cabecas = [n.head_chain() for n in nos]
        return len({(c["index"], c["hash"]) for c in cabecas}) == 1 and cabecas[0]["index"] >= 3
    esperar(iguais, 40.0, oquê="todos os nós na mesma cabeça de chain")
    cabeca = nos[0].head_chain()
    # e cada bloco tem certificado com quórum
    for i in range(2, cabeca["index"] + 1):
        bloco = nos[-1].get(f"/chain/block?index={i}").json()
        cert = bloco.get("certificado") or {}
        assert len(cert.get("votos") or []) >= 3, (i, cert)
    print(f"  OK {len(nos)} nós na mesma chain (altura {cabeca['index']}, "
          f"hash {cabeca['hash'][:16]}…) e todo bloco com quórum")


if __name__ == "__main__":
    print("=== REDE COM CONSENSO (processos de verdade) ===")
    rodar()
    print("\nTODOS OS TESTES PASSARAM")
