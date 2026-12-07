"""A tríade na rede: o centro faz o papel da chave pública, e o nó aceita a assinatura dela.

Sobe a API de verdade (TestClient) com dados descartáveis e confere:
  - o endereço da tríade sai do centro pela mesma conta das carteiras comuns;
  - um pedido e uma transferência assinados por duas pontas movem saldo;
  - a prova gravada na chain confere de novo em qualquer nó (regras do consenso);
  - três árvores juntas (149.907 bytes) também passam;
  - assinatura de outra tríade, ponta errada e primeiro byte trocado são recusados;
  - a carteira comum continua igual.
ESTUDO: rede de teste, moedas sem valor.
"""

import json
import os
import secrets
import sys
import tempfile
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

_TMP = Path(tempfile.mkdtemp(prefix="capsula_triade_rede_"))
os.environ.update({
    "CAPSULA_HOME": str(_TMP / "home"),
    "CAPSULA_LEDGER_DIR": str(_TMP / "ledger"),
    "CAPSULA_SHARDS_DIR": str(_TMP / "shards"),
    "CAPSULA_SYNC": "0",
    "CAPSULA_SPAM_ENABLED": "0",
})

from fastapi.testclient import TestClient  # noqa: E402

import capsula.api.main as API  # noqa: E402
from capsula.auth import requisicao_assinada as RA  # noqa: E402
from capsula.consenso import autorizacao as AUT  # noqa: E402
from capsula.crypto import assinatura_dono as D  # noqa: E402
from capsula.crypto import capsula_assinatura as A  # noqa: E402
from capsula.crypto import triade as T  # noqa: E402
from capsula.wallet.capsula_wallet import Wallet  # noqa: E402
from capsula.wallet.endereco import endereco_de_chave  # noqa: E402

BOB = Wallet.from_seed("abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about")
PONTAS = [b"ponta um da triade de teste", b"ponta dois da triade de teste", b"ponta tres da triade de teste"]
IDENT = bytes(range(32))
LADOS = T.criar(PONTAS, modo=T.LADOS, ident=IDENT)
TRES = T.criar(PONTAS, modo=T.PONTAS, ident=IDENT)
OUTRA = T.criar([b"outra ponta 1 qualquer", b"outra ponta 2 qualquer", b"outra ponta 3 qualquer"], modo=T.LADOS, ident=IDENT)
REMOTO = TestClient(API.app, client=("200.100.50.25", 5555))
LOCAL = TestClient(API.app)


class Triade:
    """Assina pedidos como o site e o app vão assinar: o centro vai no lugar da chave."""

    def __init__(self, ficha, pontas):
        self.ficha, self.pontas = ficha, pontas
        self.chave = ficha.centro.hex()
        self.address = ficha.endereco

    def assina(self, dados: bytes) -> bytes:
        return T.assinar(self.ficha, self.pontas, dados)


def pedido(quem, caminho, dados, *, tx=None, assina_com=None):
    corpo = json.dumps(dados).encode()
    ts, nonce = str(int(time.time())), secrets.token_hex(16)
    assina = assina_com or quem.assina
    a = assina(RA.mensagem("POST", caminho, ts, nonce, corpo))
    h = {"X-Capsula-Chave": quem.chave, "X-Capsula-Ts": ts, "X-Capsula-Nonce": nonce,
         "X-Capsula-Assinatura": RA.NO_CORPO, "Content-Type": "application/json"}
    a_tx = b""
    if tx is not None:
        a_tx = assina(AUT.mensagem_tx(quem.address, nonce, tx["para"], tx["valor"], tx["token"]))
        h["X-Capsula-Tx"] = json.dumps(tx)
    return REMOTO.post(caminho, content=RA.embrulhar(a, corpo, a_tx), headers=h)


def saldo(endereco):
    return LOCAL.get(f"/token/balance?address={endereco}&token=CEDUCOIN").json()["balance"]


def cunha(endereco, valor):
    from capsula.storage.events import CapsulaEvent
    API.EVENT_LEDGER.add_event(CapsulaEvent(
        type="TOKEN_MINT", fingerprint="teste", address="", bid=0, file_hash="", timestamp=time.time(),
        meta={"token": "CEDUCOIN", "to": endereco, "amount": float(valor), "reason": "teste"}))
    API.EVENT_LEDGER.mine_once(force=True)


# ---------------------------------------------------------------------------

def test_endereco_da_triade_sai_do_centro_pela_mesma_conta():
    assert endereco_de_chave(LADOS.centro)[0] == LADOS.endereco == T.endereco_do_centro(LADOS.centro)
    assert LADOS.endereco != TRES.endereco, "o modo entra no centro"
    print("  OK endereço da tríade = CAPS + sha256('capsula_endereco_v3:' + centro), como o da carteira comum")


def test_primeiro_byte_separa_comum_e_triade():
    sk = A.SigningKey.generate()
    pub = sk.verify_key.encode()
    comum = sk.sign(b"x").signature
    assert comum[0] in (16, 24, 32) and not D.eh_triade(comum)
    assert D.conferir_dono(pub, b"x", comum)
    mexida = b"\x01" + comum[1:]
    assert not D.conferir_dono(pub, b"x", mexida), "assinatura comum com o primeiro byte trocado não vira tríade"
    s = T.assinar(LADOS, {0: PONTAS[0], 1: PONTAS[1]}, b"x")
    assert D.eh_triade(s) and D.conferir_dono(LADOS.centro, b"x", s)
    assert not D.conferir_dono(LADOS.centro, b"y", s)
    assert not D.conferir_dono(OUTRA.centro, b"x", s)
    assert not D.conferir_dono(pub, b"x", s), "assinatura de tríade não fecha na chave de uma carteira comum"
    print("  OK primeiro byte: comum (16/24/32) e tríade (1) não se confundem")


def test_duas_pontas_assinam_um_envio_e_o_saldo_muda():
    quem = Triade(LADOS, {0: PONTAS[0], 2: PONTAS[2]})
    cunha(quem.address, 50)
    tx = {"para": BOB.address, "valor": 7 * AUT.MICRO, "token": "CEDUCOIN"}
    r = pedido(quem, "/token/transfer", {"to": BOB.address, "amount": 7, "token": "CEDUCOIN"}, tx=tx)
    assert r.status_code == 200, r.text
    API.EVENT_LEDGER.mine_once(force=True)
    assert saldo(BOB.address) >= 7.0
    assert saldo(quem.address) < 50.0
    print(f"  OK envio assinado com as pontas 1 e 3: Bob recebeu 7, a tríade ficou com {saldo(quem.address):g}")


def test_regras_do_consenso_aceitam_o_bloco_da_triade():
    """Bloco com a transferência da tríade, julgado pelas regras que todo nó aplica."""
    import hashlib
    from capsula.consensus.block_validator import canonical_json_bytes, hash_block_core, merkle_root
    from capsula.consenso import regras as R
    from capsula.consenso.config import RedeConfig
    from capsula.node.genesis import construir_genesis
    from capsula.storage.events import CapsulaEvent

    validador, operador = A.SigningKey.generate(), A.SigningKey.generate()
    cfg = RedeConfig(validadores=(validador.verify_key.encode().hex(),), operador=operador.verify_key.encode().hex())
    quem = Triade(LADOS, {1: PONTAS[1], 2: PONTAS[2]})

    def evento(tipo, meta, prova=None, tx=None, do_operador=False):
        ev = CapsulaEvent(type=tipo, fingerprint="", address=meta.get("from", ""), bid=0, file_hash="",
                          timestamp=time.time(), meta=dict(meta))
        tokens = AUT.definir_requisicao(prova, tx) if prova is not None else None
        if do_operador:
            os.environ["CAPSULA_OPERADOR_CHAVE"] = operador.encode().hex()
        try:
            AUT.anexar(ev, operador_publico=cfg.operador)
        finally:
            if tokens:
                AUT.restaurar_requisicao(tokens)
            os.environ.pop("CAPSULA_OPERADOR_CHAVE", None)
        return json.loads(ev.to_canonical_json_bytes())

    def aplica(est, eventos):
        core = {"index": est.altura + 1, "prev_hash": est.hash, "timestamp": max(time.time(), est.ts + 1),
                "events": eventos, "merkle_root": merkle_root([canonical_json_bytes(e) for e in eventos])}
        return R.aplicar_bloco(est, {**core, "hash": hash_block_core(core)}, cfg)

    def transferencia(para, valor, para_assinado=None):
        ts, nonce, corpo = str(int(time.time())), secrets.token_hex(16), hashlib.sha256(b"{}").hexdigest()
        prova = {"tipo": "req-v1", "chave": quem.chave, "ts": ts, "nonce": nonce, "metodo": "POST",
                 "caminho": "/token/transfer", "corpo_sha256": corpo,
                 "assinatura": quem.assina(AUT.mensagem_requisicao("POST", "/token/transfer", ts, nonce, corpo)).hex()}
        micro = AUT.para_micro(valor)
        tx = {"de": quem.address, "para": para, "valor": micro, "token": "CEDUCOIN", "nonce": nonce, "chave": quem.chave,
              "assinatura": quem.assina(AUT.mensagem_tx(quem.address, nonce, para_assinado or para, micro, "CEDUCOIN")).hex()}
        return [evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": quem.address, "to": para, "amount": valor}, prova, tx),
                evento("TOKEN_BURN", {"token": "CEDUCOIN", "from": quem.address, "amount": R.TAXA_LEDGER,
                                      "reason": "transfer_gas"}, prova, tx)]

    est = R.aplicar_bloco(R.Estado(), construir_genesis(cfg), cfg)
    est = aplica(est, [evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": "CAPS_POOL_AIRDROP", "to": quem.address,
                                                 "amount": 100.0}, do_operador=True)])
    est = aplica(est, transferencia(BOB.address, 10))
    assert est.saldos.get(BOB.address, 0) == 10 * AUT.MICRO
    assert abs(est.saldos.get(quem.address, 0) / AUT.MICRO - 89.98) < 1e-9
    try:
        aplica(est, transferencia(BOB.address, 5, para_assinado="CAPS" + "1" * 40))
        assert False, "aceitou transação com destino diferente do assinado"
    except R.BlocoInvalido:
        pass
    print("  OK regras do consenso: bloco com transferência da tríade aceito; destino diferente do assinado recusado")


def test_tres_arvores_juntas_tambem_passam():
    quem = Triade(TRES, {0: PONTAS[0], 1: PONTAS[1], 2: PONTAS[2]})
    r = pedido(quem, "/posts/publicar", {"texto": "post assinado pelas três árvores"})
    assert r.status_code == 200, r.text
    print("  OK pedido assinado pelas três árvores (149.907 bytes na frente do corpo)")


def test_golpes():
    quem = Triade(LADOS, {0: PONTAS[0], 1: PONTAS[1]})
    outra = Triade(OUTRA, {0: b"outra ponta 1 qualquer", 1: b"outra ponta 2 qualquer"})
    # outra tríade assina, mas diz que é o centro desta
    r = pedido(quem, "/posts/publicar", {"texto": "golpe"}, assina_com=outra.assina)
    assert r.status_code == 401, r.text
    # transação com destino trocado depois de assinar
    tx = {"para": BOB.address, "valor": 1 * AUT.MICRO, "token": "CEDUCOIN"}
    corpo = json.dumps({"to": BOB.address, "amount": 1, "token": "CEDUCOIN"}).encode()
    ts, nonce = str(int(time.time())), secrets.token_hex(16)
    a = quem.assina(RA.mensagem("POST", "/token/transfer", ts, nonce, corpo))
    a_tx = quem.assina(AUT.mensagem_tx(quem.address, nonce, "CAPS" + "0" * 40, tx["valor"], tx["token"]))
    h = {"X-Capsula-Chave": quem.chave, "X-Capsula-Ts": ts, "X-Capsula-Nonce": nonce,
         "X-Capsula-Assinatura": RA.NO_CORPO, "Content-Type": "application/json", "X-Capsula-Tx": json.dumps(tx)}
    r = REMOTO.post("/token/transfer", content=RA.embrulhar(a, corpo, a_tx), headers=h)
    assert r.status_code == 401, r.text
    # ponta errada: nem chega a assinar
    try:
        T.assinar(LADOS, {0: PONTAS[0], 1: b"ponta errada qualquer"}, b"x")
        assert False, "ponta errada assinou"
    except ValueError:
        pass
    print("  OK golpes: outra tríade, destino trocado e ponta errada recusados")


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_") and callable(f):
            f()
    print("tudo certo")
