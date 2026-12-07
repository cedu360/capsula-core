"""BFT: propositor em rodízio, voto travado, certificado e finalidade.

Os validadores rodam em memória, cada um com seu ledger em disco, ligados por um
"HTTP" de mentira que chama os métodos uns dos outros (e pode ser desligado,
para simular nó fora do ar). As regras de bloco são as reais.

O que precisa valer:
  - com 4 validadores e 1 fora do ar, a rede continua (quórum 3);
  - com 2 fora do ar, nada é finalizado (e nada é finalizado errado);
  - validador malicioso não consegue certificar bloco inválido nem votar duas vezes;
  - propositor fora da vez é ignorado;
  - nó que não é validador aceita bloco certificado de qualquer origem e recusa
    bloco sem quórum.
"""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
_TMP = Path(tempfile.mkdtemp(prefix="capsula_bft_"))
os.environ.setdefault("CAPSULA_HOME", str(_TMP / "home"))

from capsula.crypto.capsula_assinatura import SigningKey  # noqa: E402

from capsula.consenso import bft as B  # noqa: E402
from capsula.consenso import regras as R  # noqa: E402
from capsula.consenso.config import RedeConfig  # noqa: E402
from capsula.node import genesis as G  # noqa: E402
from capsula.storage.fs_event_ledger import FsEventLedger  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
import test_consenso_regras as T  # noqa: E402  (reaproveita as fábricas de eventos assinados)

_n = 0


class Relogio:
    def __init__(self):
        self.t = time.time()

    def __call__(self):
        return self.t


class Resposta:
    def __init__(self, status, corpo):
        self.status_code, self._corpo = status, corpo

    def json(self):
        return self._corpo


class Rede:
    """Roteia chamadas "HTTP" entre nós em memória."""

    def __init__(self):
        self.nos: dict = {}
        self.fora: set = set()

    def cliente(self, origem):
        rede = self

        class Http:
            def post(self, url, json=None, timeout=None):
                return rede._chamar(origem, url, "POST", json)

            def get(self, url, timeout=None):
                return rede._chamar(origem, url, "GET", None)
        return Http()

    def _chamar(self, origem, url, metodo, corpo):
        base, caminho = url.split("/consenso", 1)
        if base in self.fora or origem in self.fora:
            raise ConnectionError("fora do ar")
        no = self.nos[base]
        if metodo == "POST" and caminho == "/votar":
            ok, r = no.votar(corpo)
            return Resposta(200 if ok else 409, r)
        if metodo == "POST" and caminho == "/confirmar":
            ok, msg = no.confirmar(corpo["bloco"], corpo["certificado"])
            return Resposta(200 if ok else 409, {"ok": ok, "detalhe": msg})
        if metodo == "POST" and caminho == "/evento":
            ok, msg = no.receber_evento(corpo["evento"])
            return Resposta(200 if ok else 400, {"ok": ok, "detalhe": msg})
        if metodo == "GET" and caminho.startswith("/voto/"):
            return Resposta(200, no.voto_publico(int(caminho.rsplit("/", 1)[1])))
        raise AssertionError(caminho)


def montar_rede(n_validadores=4, observadores=1):
    global _n
    _n += 1
    chaves = [SigningKey.generate() for _ in range(n_validadores)]
    cfg = RedeConfig(validadores=tuple(k.verify_key.encode().hex() for k in chaves),
                     operador=T.OPERADOR.verify_key.encode().hex(), segundos_por_rodada=4.0)
    rede, relogio = Rede(), Relogio()
    urls = [f"http://v{i}" for i in range(n_validadores)] + [f"http://o{i}" for i in range(observadores)]
    for i, url in enumerate(urls):
        led = FsEventLedger(root_dir=_TMP / f"rede{_n}" / url[7:] / "ledger", consensus_enabled=False)
        assert G.garantir(led, cfg)["compativel"]
        chave = chaves[i].encode().hex() if i < n_validadores else ""
        outros = [u for u in urls if u != url]
        rede.nos[url] = B.No(led, cfg, pasta=_TMP / f"rede{_n}" / url[7:] / "consenso", chave_privada=chave,
                             peers=lambda outros=outros: outros, http=rede.cliente(url), relogio=relogio)
    return rede, relogio, cfg, chaves


def validadores(rede):
    return [n for u, n in rede.nos.items() if u.startswith("http://v")]


def rodar_rodada(rede, relogio):
    """Cada validador tenta propor (só o da vez consegue)."""
    resultados = [n.propor() for u, n in rede.nos.items() if u.startswith("http://v") and u not in rede.fora]
    relogio.t += 4.0
    return resultados


def airdrop_pendente(no, para, valor=100.0):
    ev = T.evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": "CAPS_POOL_AIRDROP", "to": para, "amount": valor},
                  operador=True)
    ok, _ = no.receber_evento(ev)
    assert ok
    return ev


def alturas(rede):
    return {u: n.estado.altura for u, n in rede.nos.items()}


# ---------------------------------------------------------------------------

def test_quorum():
    for n, q, f in ((1, 1, 0), (3, 3, 0), (4, 3, 1), (7, 5, 2), (10, 7, 3)):
        cfg = RedeConfig(validadores=tuple(f"{i:064x}" for i in range(n)), operador="0" * 64)
        assert (cfg.quorum, cfg.tolera) == (q, f), (n, cfg.quorum, cfg.tolera)
    print("  OK quórum > 2/3 e tolerância: 4→3 (aguenta 1), 7→5 (aguenta 2), 10→7 (aguenta 3)")


def test_bloco_certificado_chega_a_todos():
    rede, relogio, cfg, _ = montar_rede()
    ev = airdrop_pendente(rede.nos["http://o0"], T.ALICE.address)     # evento entra por um observador
    rede.nos["http://o0"].repassar_pendentes()
    for _ in range(4):
        rodar_rodada(rede, relogio)
        if all(h == 2 for h in alturas(rede).values()):
            break
    assert all(h == 2 for h in alturas(rede).values()), alturas(rede)
    hashes = {n.estado.hash for n in rede.nos.values()}
    assert len(hashes) == 1
    cert = rede.nos["http://o0"].certificado(2)
    assert cert and len(cert["votos"]) >= cfg.quorum
    chaves_do_cert = [v["validador"] for v in cert["votos"]]
    assert len(chaves_do_cert) == len(set(chaves_do_cert)), (
        "certificado com voto repetido (validador alcançável por duas URLs): " + str(chaves_do_cert))
    assert len(chaves_do_cert) <= cfg.n, chaves_do_cert
    assert R.estado_da_chain(rede.nos["http://o0"].ledger.blocks_dir, cfg).saldos.get(T.ALICE.address) == 100 * 10**8
    print("  OK evento entra por um observador, validador da vez propõe, 4 votos, bloco igual em todos os nós")


def test_um_validador_fora_do_ar_a_rede_continua():
    rede, relogio, cfg, _ = montar_rede()
    rede.fora.add("http://v1")
    airdrop_pendente(rede.nos["http://v0"], T.ALICE.address)
    rede.nos["http://v0"].repassar_pendentes()
    for _ in range(8):
        rodar_rodada(rede, relogio)
    vivos = {u: h for u, h in alturas(rede).items() if u != "http://v1"}
    assert all(h == 2 for h in vivos.values()), vivos
    print("  OK 1 de 4 validadores fora do ar: a vez dele passa e o bloco é finalizado com 3 votos")


def test_dois_fora_do_ar_nada_e_finalizado():
    rede, relogio, cfg, _ = montar_rede()
    rede.fora |= {"http://v1", "http://v2"}
    airdrop_pendente(rede.nos["http://v0"], T.ALICE.address)
    rede.nos["http://v0"].repassar_pendentes()
    for _ in range(8):
        rodar_rodada(rede, relogio)
    assert all(h == 1 for h in alturas(rede).values()), alturas(rede)
    rede.fora.clear()
    for _ in range(8):
        rodar_rodada(rede, relogio)
    assert all(h == 2 for h in alturas(rede).values()), alturas(rede)
    print("  OK 2 de 4 fora do ar: nada finalizado (sem quórum); quando voltam, a rede segue")


def test_validador_nao_assina_bloco_invalido():
    rede, relogio, cfg, chaves = montar_rede()
    no = validadores(rede)[0]
    altura = no.estado.altura + 1
    rodada = no.rodada()
    prop_i = cfg.validadores.index(cfg.propositor(altura, rodada))
    roubo = T.evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": "CAPS_POOL_SALE", "to": T.MALLORY.address,
                                        "amount": 1000})                     # sem operador
    bloco = B.montar_bloco(altura, no.estado.hash, relogio() , [roubo])
    proposta = {"bloco": bloco, "rodada": rodada, "propositor": cfg.validadores[prop_i],
                "assinatura": chaves[prop_i].sign(B.mensagem_proposta(altura, rodada, bloco["hash"])).signature.hex()}
    recusas = [v.votar(proposta) for v in validadores(rede) if v.chave_publica != cfg.validadores[prop_i]]
    assert all(not ok and "sem assinatura do operador" in r["motivo"] for ok, r in recusas), recusas
    print("  OK propositor malicioso manda bloco que tira da pool sem operador: nenhum validador honesto assina")


def test_golpe_certificado_com_votos_de_menos_ou_forjados():
    rede, relogio, cfg, chaves = montar_rede()
    obs = rede.nos["http://o0"]
    bloco = B.montar_bloco(2, obs.estado.hash, relogio(), [T.evento(
        "TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": "CAPS_POOL_AIRDROP", "to": T.MALLORY.address, "amount": 5},
        operador=True)])
    voto = lambda k: {"validador": k.verify_key.encode().hex(), "assinatura": k.sign(B.mensagem_voto(2, bloco["hash"])).signature.hex()}
    dois = {"altura": 2, "hash": bloco["hash"], "votos": [voto(chaves[0]), voto(chaves[1])]}
    assert obs.confirmar(bloco, dois)[0] is False
    repetido = {"altura": 2, "hash": bloco["hash"], "votos": [voto(chaves[0])] * 3}
    assert obs.confirmar(bloco, repetido)[0] is False
    intruso = SigningKey.generate()
    com_intruso = {"altura": 2, "hash": bloco["hash"], "votos": [voto(chaves[0]), voto(chaves[1]), voto(intruso)]}
    assert obs.confirmar(bloco, com_intruso)[0] is False
    tres = {"altura": 2, "hash": bloco["hash"], "votos": [voto(chaves[0]), voto(chaves[1]), voto(chaves[2])]}
    assert obs.confirmar(bloco, tres)[0] is True and obs.estado.altura == 2
    print("  OK certificado com 2 votos, voto repetido ou chave de fora: recusado; com 3 válidos: aceito")


def test_certificado_valido_nao_salva_bloco_invalido():
    # mais de 1/3 malicioso (3 de 4) assina um roubo: o nó honesto confere as regras e não grava
    rede, relogio, cfg, chaves = montar_rede()
    obs = rede.nos["http://o0"]
    roubo = T.evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": "CAPS_POOL_SALE", "to": T.MALLORY.address,
                                        "amount": 1000})
    bloco = B.montar_bloco(2, obs.estado.hash, relogio(), [roubo])
    cert = {"altura": 2, "hash": bloco["hash"], "votos": [
        {"validador": k.verify_key.encode().hex(), "assinatura": k.sign(B.mensagem_voto(2, bloco["hash"])).signature.hex()}
        for k in chaves[:3]]}
    ok, motivo = obs.confirmar(bloco, cert)
    assert not ok and "inválido" in motivo and obs.estado.altura == 1, motivo
    print("  OK mesmo com quórum de validadores maliciosos, bloco que rouba não entra num nó que confere as regras")


def test_voto_travado_nao_assina_dois_blocos_na_mesma_altura():
    rede, relogio, cfg, chaves = montar_rede()
    no = validadores(rede)[3]
    altura, rodada = 2, no.rodada()
    prop = cfg.propositor(altura, rodada)
    k = chaves[cfg.validadores.index(prop)]
    if prop == no.chave_publica:
        no = validadores(rede)[2]

    def proposta(valor):
        ev = T.evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": "CAPS_POOL_AIRDROP", "to": T.BOB.address,
                                         "amount": valor}, operador=True)
        b = B.montar_bloco(altura, no.estado.hash, relogio(), [ev])
        return {"bloco": b, "rodada": rodada, "propositor": prop,
                "assinatura": k.sign(B.mensagem_proposta(altura, rodada, b["hash"])).signature.hex()}

    p1, p2 = proposta(1), proposta(2)
    assert no.votar(p1)[0] is True
    ok, r = no.votar(p2)
    assert not ok and "outro bloco" in r["motivo"], r
    assert no.votar(p1)[0] is True                        # o mesmo bloco pode ser pedido de novo
    # e o voto sobrevive a reinício do processo
    chave_do_no = next(c.encode().hex() for c in chaves if c.verify_key.encode().hex() == no.chave_publica)
    de_novo = B.No(no.ledger, cfg, pasta=no.pasta, chave_privada=chave_do_no, relogio=relogio)
    assert de_novo.votar(p2)[0] is False
    print("  OK validador não assina dois blocos diferentes na mesma altura, nem depois de reiniciar")


def _proposta(cfg, chaves, no, altura, rodada, ts, valor):
    """Uma proposta legítima do propositor daquela rodada."""
    prop = cfg.propositor(altura, rodada)
    k = chaves[cfg.validadores.index(prop)]
    ev = T.evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": "CAPS_POOL_AIRDROP", "to": T.BOB.address,
                                     "amount": valor}, operador=True)
    b = B.montar_bloco(altura, no.estado.hash, ts, [ev])
    return {"bloco": b, "rodada": rodada, "propositor": prop,
            "assinatura": k.sign(B.mensagem_proposta(altura, rodada, b["hash"])).signature.hex()}


def test_empate_entre_propositores_honestos_se_resolve():
    """Duas propostas honestas na mesma altura travam metade dos validadores.

    Acontece sem ninguém agir de má-fé: dois validadores acham, cada um pelo
    próprio relógio, que a vez é sua (rodadas vizinhas). Antes da troca segura de
    voto isso congelava a altura para sempre — ninguém chegava ao quórum.
    """
    rede, relogio, cfg, chaves = montar_rede()
    vs = validadores(rede)
    r = vs[0].rodada()
    pa = _proposta(cfg, chaves, vs[0], 2, r, relogio(), 1)
    pb = _proposta(cfg, chaves, vs[0], 2, r + 1, relogio() + 0.5, 2)
    assert pa["bloco"]["hash"] != pb["bloco"]["hash"]

    assert vs[0].votar(pa)[0] and vs[1].votar(pa)[0]       # metade trava num bloco
    assert vs[2].votar(pb)[0] and vs[3].votar(pb)[0]       # a outra metade, no outro
    assert len({v.voto_na_altura(2)["hash"] for v in vs}) == 2, "o empate não foi montado"

    airdrop_pendente(rede.nos["http://v0"], T.ALICE.address)
    rede.nos["http://v0"].repassar_pendentes()
    for _ in range(10):
        rodar_rodada(rede, relogio)
        if all(n.estado.altura >= 2 for n in rede.nos.values()):
            break
    assert all(n.estado.altura >= 2 for n in rede.nos.values()), alturas(rede)
    assert len({(n.estado.altura, n.estado.hash) for n in rede.nos.values()}) == 1, (
        "os nós não terminaram na mesma chain: " + str(alturas(rede)))
    print("  OK empate entre dois propositores honestos: a altura destrava e todos finalizam o MESMO bloco")


def test_troca_de_voto_recusada_enquanto_o_bloco_antigo_ainda_pode_vencer():
    """A troca só vale quando o bloco antigo já não pode virar certificado."""
    rede, relogio, cfg, chaves = montar_rede()
    vs = validadores(rede)
    r = vs[0].rodada()
    pa = _proposta(cfg, chaves, vs[0], 2, r, relogio(), 1)
    pb = _proposta(cfg, chaves, vs[0], 2, r + 1, relogio() + 0.5, 2)

    # quórum inteiro (3 de 4) assinou o bloco A: ninguém pode mudar de lado
    for v in vs[:3]:
        assert v.votar(pa)[0]
    ok, resposta = vs[0].votar(pb)
    assert not ok and "ainda pode ser certificado" in resposta["motivo"], resposta
    assert vs[0].voto_na_altura(2)["hash"] == pa["bloco"]["hash"]

    # e um validador fora do ar conta como "pode ter assinado" (2 + 1 mudo = quórum)
    rede.fora.add("http://v2")
    ok, resposta = vs[1].votar(pb)
    assert not ok and "ainda pode ser certificado" in resposta["motivo"], resposta
    print("  OK troca de voto recusada enquanto o bloco antigo ainda pode alcançar o quórum "
          "(nó calado conta como possível assinante)")


def test_troca_de_voto_so_para_rodada_maior():
    rede, relogio, cfg, chaves = montar_rede()
    vs = validadores(rede)
    r = vs[0].rodada()
    pa = _proposta(cfg, chaves, vs[0], 2, r + 1, relogio() + 0.5, 1)
    pb = _proposta(cfg, chaves, vs[0], 2, r, relogio(), 2)
    assert vs[0].votar(pa)[0]
    ok, resposta = vs[0].votar(pb)               # rodada menor: não troca, mesmo sozinho
    assert not ok and "rodada não avançou" in resposta["motivo"], resposta
    print("  OK troca de voto só para rodada maior: dois nós não ficam trocando de lado um pelo outro")


def test_propositor_fora_da_vez_e_ignorado():
    rede, relogio, cfg, chaves = montar_rede()
    no = validadores(rede)[0]
    altura, rodada = 2, no.rodada()
    da_vez = cfg.propositor(altura, rodada)
    intruso_i = next(i for i, v in enumerate(cfg.validadores) if v != da_vez)
    ev = T.evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": "CAPS_POOL_AIRDROP", "to": T.BOB.address,
                                     "amount": 1}, operador=True)
    b = B.montar_bloco(altura, no.estado.hash, relogio(), [ev])
    p = {"bloco": b, "rodada": rodada, "propositor": cfg.validadores[intruso_i],
         "assinatura": chaves[intruso_i].sign(B.mensagem_proposta(altura, rodada, b["hash"])).signature.hex()}
    ok, r = no.votar(p)
    assert not ok and "vez" in r["motivo"], r
    print("  OK validador que propõe fora da sua vez: voto recusado")


def test_proximo_propositor_retoma_o_bloco_ja_votado():
    rede, relogio, cfg, _ = montar_rede()
    airdrop_pendente(rede.nos["http://v0"], T.ALICE.address)
    rede.nos["http://v0"].repassar_pendentes()
    # o propositor da vez consegue UM voto e cai antes de juntar o quórum
    altura, rodada = 2, validadores(rede)[0].rodada()
    prop_url = next(u for u, n in rede.nos.items() if n.chave_publica == cfg.propositor(altura, rodada))
    outros = [u for u in rede.nos if u.startswith("http://v") and u != prop_url]
    rede.fora |= set(outros[1:])            # só um validador responde
    rede.nos[prop_url].propor()
    votado = [u for u in outros if rede.nos[u].voto_na_altura(2)]
    assert votado == [outros[0]], votado
    hash_votado = rede.nos[outros[0]].voto_na_altura(2)["hash"]
    rede.fora = {prop_url}                  # propositor cai; os outros voltam
    relogio.t += 4.0
    for _ in range(6):
        rodar_rodada(rede, relogio)
    vivos = [n for u, n in rede.nos.items() if u != prop_url]
    assert all(n.estado.altura == 2 for n in vivos), alturas(rede)
    # finalizou o MESMO bloco que já tinha voto (não montou outro por cima)
    assert all(n.estado.hash == hash_votado for n in vivos), (hash_votado, [n.estado.hash for n in vivos])
    print("  OK propositor cai no meio: o próximo retoma o bloco que já tinha voto e finaliza")


if __name__ == "__main__":
    print("=== BFT ===")
    for nome, fn in list(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn()
    print("\nTODOS OS TESTES PASSARAM")
