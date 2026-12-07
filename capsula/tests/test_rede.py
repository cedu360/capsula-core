"""Testes da rede: genesis fixo, sincronização da chain e lista de peers.

Os cenários que motivaram a mudança:
  - cada nó criava o próprio bloco 1 e cunhava 10 milhões de moedas;
  - um nó dois blocos atrás nunca mais alcançava a rede;
  - a rede inteira dependia de um único endereço.
E os golpes que a nova versão precisa aguentar: bloco adulterado, peer de
outra rede, anúncio apontando para a rede interna, lista inflada por um peer.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_TMP = Path(tempfile.mkdtemp(prefix="capsula_rede_test_"))
os.environ["CAPSULA_HOME"] = str(_TMP / "home")   # nada escreve no ~/.capsula real

from capsula.consensus.block_validator import canonical_json_bytes, hash_block_core, merkle_root  # noqa: E402
from capsula.node import genesis as G  # noqa: E402
from capsula.node import ledger_sync as S  # noqa: E402
from capsula.node import peers as P  # noqa: E402
from capsula.storage.events import CapsulaEvent  # noqa: E402
from capsula.storage.fs_event_ledger import FsEventLedger  # noqa: E402

_contador = 0


def _ledger(nome: str) -> FsEventLedger:
    global _contador
    _contador += 1
    led = FsEventLedger(root_dir=_TMP / f"{nome}_{_contador}", consensus_enabled=False)
    assert G.garantir(led)["compativel"]
    return led


def _minerar(led: FsEventLedger, n: int, marca: str = "x") -> None:
    for i in range(n):
        led.add_event(CapsulaEvent(
            type="TOKEN_TRANSFER", fingerprint="", address="", bid=0, file_hash="",
            timestamp=1_800_000_000.0 + i,
            meta={"token": "CEDUCOIN", "from": "CAPS_POOL_SALE", "to": f"CAPS{marca}{i}",
                  "amount": 1.0}))
        assert led.mine_once(force=True)


class ClienteLocal:
    """Um 'peer' que é outro ledger no disco — sem HTTP."""

    def __init__(self, led: FsEventLedger, genesis: str = G.GENESIS_HASH, mexer=None):
        self.led, self.genesis, self.mexer = led, genesis, mexer

    def head(self):
        return {"index": self.led._last_index, "hash": self.led._last_hash, "genesis": self.genesis}

    def hashes(self, de, ate):
        return S.hashes_locais(self.led.blocks_dir, de, ate)

    def bloco(self, i):
        p = self.led.blocks_dir / f"block_{i:08d}.block"
        if not p.exists():
            return None
        b = json.loads(p.read_text(encoding="utf-8"))
        return self.mexer(i, b) if self.mexer else b


# ---------------------------------------------------------------------------
# genesis
# ---------------------------------------------------------------------------

def test_genesis_e_deterministico_e_travado():
    a, b = G.construir_genesis(), G.construir_genesis()
    assert a == b
    assert a["hash"] == G.GENESIS_HASH, (
        "o genesis mudou — isso cria OUTRA rede. Se foi de propósito, "
        "atualize GENESIS_HASH sabendo que nós antigos não conversam com os novos")
    print(f"  OK genesis determinístico: {G.GENESIS_HASH[:16]}…")


def test_dois_nos_tem_o_mesmo_bloco_1_e_o_supply_nao_duplica():
    a, b = _ledger("a"), _ledger("b")
    assert S.hash_local(a.blocks_dir, 1) == S.hash_local(b.blocks_dir, 1) == G.GENESIS_HASH
    total = sum(v for _, v in G.POOLS_GENESIS)
    assert total == 10_000_000.0
    # rodar garantir de novo não cunha outra vez
    assert G.garantir(a)["status"] == "ok" and a._last_index == 1
    print("  OK dois nós, mesmo bloco 1; o supply é cunhado uma vez só")


def test_chain_antiga_fica_intacta_e_marcada():
    led = FsEventLedger(root_dir=_TMP / "antiga", consensus_enabled=False)
    led.add_event(CapsulaEvent(type="TOKEN_MINT", fingerprint="", address="", bid=0,
                               file_hash="", timestamp=123.0, meta={"amount": 1}))
    led.mine_once(force=True)
    antes = S.hash_local(led.blocks_dir, 1)
    r = G.garantir(led)
    assert r["status"] == "chain_antiga" and not r["compativel"]
    assert S.hash_local(led.blocks_dir, 1) == antes, "apagou/reescreveu a chain do usuário"
    print("  OK chain criada antes do genesis fixo: dados intactos, só marcada")


# ---------------------------------------------------------------------------
# sincronização
# ---------------------------------------------------------------------------

def test_no_atrasado_varios_blocos_alcanca_a_rede():
    # a versão antiga só buscava o último bloco: 7 atrás = "not next height" para sempre
    a, b = _ledger("a"), _ledger("b")
    _minerar(a, 7)
    r = S.sincronizar(b, ClienteLocal(a), G.GENESIS_HASH)
    assert r["status"] == "sincronizado" and r["baixados"] == 7, r
    assert b._last_index == 8 and b._last_hash == a._last_hash
    assert S.sincronizar(b, ClienteLocal(a), G.GENESIS_HASH)["status"] == "em_dia"
    print("  OK nó 7 blocos atrás baixou todos e ficou em dia")


def test_recupera_em_varias_rodadas():
    a, b = _ledger("a"), _ledger("b")
    _minerar(a, 10)
    r1 = S.sincronizar(b, ClienteLocal(a), G.GENESIS_HASH, max_blocos=4)
    assert r1["status"] == "parcial" and b._last_index == 5
    r2 = S.sincronizar(b, ClienteLocal(a), G.GENESIS_HASH, max_blocos=4)
    r3 = S.sincronizar(b, ClienteLocal(a), G.GENESIS_HASH, max_blocos=4)
    assert r3["status"] == "sincronizado" and b._last_hash == a._last_hash, (r2, r3)
    print("  OK 10 blocos em rodadas de 4: continua de onde parou")


def test_golpe_bloco_adulterado_e_recusado():
    a, b = _ledger("a"), _ledger("b")
    _minerar(a, 5)

    def mexer(i, bloco):
        if i == 4:                                   # peer troca o valor e mantém o hash
            bloco["events"][0]["meta"]["amount"] = 1_000_000.0
        return bloco

    r = S.sincronizar(b, ClienteLocal(a, mexer=mexer), G.GENESIS_HASH)
    assert r["status"] == "rejeitado" and r["bloco"] == 4, r
    assert b._last_index == 3, "gravou blocos depois do adulterado"
    assert not (b.blocks_dir / "block_00000004.block").exists()
    print(f"  OK bloco adulterado recusado ({r['detalhe']}); parou antes dele")


def test_golpe_bloco_com_hash_recalculado_mas_fora_da_chain():
    a, b = _ledger("a"), _ledger("b")
    _minerar(a, 3)

    def forjar(i, bloco):
        if i == 3:
            bloco["events"][0]["meta"]["amount"] = 1_000_000.0
            bloco["prev_hash"] = "f" * 64            # não encaixa no bloco 2
            core = {k: bloco[k] for k in ("index", "prev_hash", "timestamp", "events")}
            core["merkle_root"] = merkle_root([canonical_json_bytes(e) for e in bloco["events"]])
            bloco.update(core, hash=hash_block_core(core))
        return bloco

    r = S.sincronizar(b, ClienteLocal(a, mexer=forjar), G.GENESIS_HASH)
    assert r["status"] == "rejeitado" and "prev_hash" in r["detalhe"], r
    print("  OK bloco forjado com hash certo mas encadeamento errado: recusado")


def test_limite_conhecido_bloco_forjado_coerente_entra():
    """O que a sincronização sozinha NÃO protege, para ninguém achar que protege.

    Um peer que monte um bloco novo, coerente (prev_hash, merkle e hash certos),
    cunhando moeda para si, passa aqui: hash não julga se o evento é legítimo.
    Quem julga é o consenso (capsula/consenso/regras.py), e ele só entra em ação
    numa rede com validadores configurados — aí o bloco precisa de certificado e
    cada evento é conferido antes de gravar (tests/test_consenso_rede.py).
    Numa rede sem validadores, a defesa continua sendo baixar blocos só de peers
    CONFIÁVEIS (ver test_descobertos_nao_sao_fonte_de_blocos).
    """
    a, b = _ledger("a"), _ledger("b")
    ev = {"address": "", "bid": 0, "file_hash": "", "filename": None, "fingerprint": "",
          "meta": {"token": "CEDUCOIN", "to": "CAPSatacante", "amount": 5_000_000.0},
          "size_original": None, "timestamp": 1.0, "type": "TOKEN_MINT"}
    core = {"index": 2, "prev_hash": a._last_hash, "timestamp": 1.0, "events": [ev],
            "merkle_root": merkle_root([canonical_json_bytes(ev)])}
    forjado = {**core, "hash": hash_block_core(core)}
    ok, _ = b.accept_block(forjado)
    assert ok, "accept_block passou a julgar eventos: atualize este teste e o README"
    print("  OK (limite documentado) sem validadores, bloco forjado coerente entra no accept_block")


def test_chains_divergentes_sao_reportadas_sem_mexer_em_nada():
    a, b = _ledger("a"), _ledger("b")
    _minerar(a, 2, marca="A")
    _minerar(b, 3, marca="B")            # os dois mineraram coisas diferentes
    antes = b._last_hash
    r = S.sincronizar(b, ClienteLocal(a), G.GENESIS_HASH)
    assert r["status"] == "divergiu", r
    assert r["ancestral_comum"] == 1 and r["divergiu_no_bloco"] == 2, r
    assert b._last_hash == antes and b._last_index == 4, "reescreveu a chain local"
    print("  OK divergência achada no bloco 2; chain local intacta")


def test_peer_de_outra_rede_e_ignorado():
    a, b = _ledger("a"), _ledger("b")
    _minerar(a, 2)
    r = S.sincronizar(b, ClienteLocal(a, genesis="0" * 64), G.GENESIS_HASH)
    assert r["status"] == "outra_rede" and b._last_index == 1
    print("  OK peer com genesis diferente: nenhum bloco baixado")


def test_bloco_redigido_e_explicado():
    a, b = _ledger("a"), _ledger("b")
    _minerar(a, 2)
    r = S.sincronizar(b, ClienteLocal(a, mexer=lambda i, bl: {**bl, "redigido": True}),
                      G.GENESIS_HASH)
    assert r["status"] == "rejeitado" and "dados privados" in r["detalhe"]
    print("  OK bloco sem IP (redigido) recusado com motivo claro")


def test_campos_extras_nao_sao_gravados():
    a, b = _ledger("a"), _ledger("b")
    _minerar(a, 1)
    bl = ClienteLocal(a).bloco(2)
    ok, msg = b.accept_block({**bl, "quorum": {"approvals": 999}, "lixo": "x" * 10_000})
    assert ok, msg
    gravado = json.loads((b.blocks_dir / "block_00000002.block").read_text(encoding="utf-8"))
    assert "quorum" not in gravado and "lixo" not in gravado
    print("  OK só os campos cobertos pelo hash vão para o disco")


def test_ao_aceitar_recebe_cada_bloco():
    a, b = _ledger("a"), _ledger("b")
    _minerar(a, 3)
    vistos = []
    S.sincronizar(b, ClienteLocal(a), G.GENESIS_HASH, ao_aceitar=lambda bl: vistos.append(bl["index"]))
    assert vistos == [2, 3, 4]
    print("  OK índices são atualizados para cada bloco recebido")


# ---------------------------------------------------------------------------
# peers
# ---------------------------------------------------------------------------

def test_normalizar_url():
    casos = {
        "http://8.8.8.8:8001": "http://8.8.8.8:8001",
        "https://No.Exemplo.com/": "https://no.exemplo.com",
        "http://8.8.8.8:8001/chain/head": None,     # caminho: recusado
        "http://user:senha@8.8.8.8": None,
        "ftp://8.8.8.8": None,
        "javascript:alert(1)": None,
        "http://8.8.8.8:99999": None,
        "": None,
    }
    for entrada, esperado in casos.items():
        assert P.normalizar_url(entrada) == esperado, (entrada, P.normalizar_url(entrada))
    print("  OK URLs normalizadas; caminho, usuário e esquemas estranhos recusados")


def test_golpe_endereco_da_rede_interna_e_recusado():
    internos = ["http://127.0.0.1:8000", "http://192.168.0.1", "http://10.0.0.5:5432",
                "http://169.254.169.254", "http://[::1]:8000", "http://172.16.3.4"]
    for u in internos:
        assert not P.endereco_publico(u, permitir_local=False), u
    assert P.endereco_publico("http://8.8.8.8:8001", permitir_local=False)
    print("  OK localhost, rede de casa e metadados de nuvem recusados")


class RedeFalsa:
    """Vários nós imaginários: quem cada um conhece e se estão no ar."""

    def __init__(self):
        self.no_ar: dict[str, str] = {}          # url -> genesis
        self.conhece: dict[str, list[str]] = {}
        self.anuncios: list[tuple[str, str]] = []

    def head(self, url):
        g = self.no_ar.get(url)
        return {"index": 1, "hash": "h", "genesis": g} if g else None

    def peers_de(self, url):
        return self.conhece.get(url) if url in self.no_ar else None

    def anunciar(self, peer, minha):
        self.anuncios.append((peer, minha))
        return True


def _gerente(rede, sementes, nome):
    return P.GerenciadorPeers(G.GENESIS_HASH, pasta=_TMP / nome, head_de=rede.head,
                              peers_de=rede.peers_de, anunciar=rede.anunciar,
                              sementes=sementes, permitir_local=False)


def test_descobre_nos_pelos_outros():
    r = RedeFalsa()
    A, B, C = "http://8.8.8.8:8001", "http://1.1.1.1:8001", "http://9.9.9.9:8001"
    for u in (A, B, C):
        r.no_ar[u] = G.GENESIS_HASH
    r.conhece[A] = [B]
    r.conhece[B] = [C, "http://192.168.0.10:8001"]   # B tenta ensinar um IP de casa

    g = _gerente(r, [A], "descobre")
    g.descobrir()            # aprende B com A
    g.descobrir()            # aprende C com B
    assert set(g.ativos()) == {A, B, C}, g.estado
    assert "http://192.168.0.10:8001" not in g.estado
    print("  OK A->B->C: bastou conhecer um nó para achar os outros; IP de casa ignorado")


def test_descobertos_nao_sao_fonte_de_blocos():
    r = RedeFalsa()
    semente, amigo = "http://8.8.8.8:8001", "http://1.1.1.1:8001"
    r.no_ar[semente] = r.no_ar[amigo] = G.GENESIS_HASH
    r.conhece[semente] = [amigo]
    g = _gerente(r, [semente], "fontes")
    g.descobrir()
    assert amigo in g.ativos()
    assert g.fontes_de_blocos() == [semente], g.fontes_de_blocos()
    os.environ["CAPSULA_SYNC_FONTES"] = "todos"
    try:
        assert set(g.fontes_de_blocos()) == {semente, amigo}
    finally:
        del os.environ["CAPSULA_SYNC_FONTES"]
    print("  OK peer descoberto serve para achar nós, mas não fornece blocos")


def test_golpe_peer_de_outra_rede_ou_fora_do_ar_nao_fica_ativo():
    r = RedeFalsa()
    semente, estranho, morto = "http://8.8.8.8:8001", "http://1.1.1.1:8001", "http://9.9.9.9:8001"
    r.no_ar[semente] = G.GENESIS_HASH
    r.no_ar[estranho] = "0" * 64
    r.conhece[semente] = [estranho, morto]
    g = _gerente(r, [semente], "estranhos")
    g.descobrir()
    assert g.ativos() == [semente]
    assert estranho not in g.para_compartilhar() and morto not in g.para_compartilhar()
    print("  OK nó de outra rede e nó fora do ar não são repassados")


def test_esquece_quem_sumiu_mas_nunca_a_semente():
    r = RedeFalsa()
    semente, sumido = "http://8.8.8.8:8001", "http://1.1.1.1:8001"
    r.no_ar[semente] = r.no_ar[sumido] = G.GENESIS_HASH
    r.conhece[semente] = [sumido]
    g = _gerente(r, [semente], "esquece")
    g.descobrir()
    del r.no_ar[sumido]
    del r.no_ar[semente]                  # a semente também caiu
    for _ in range(P.FALHAS_PARA_ESQUECER):
        for u in g.conhecidos():
            g.verificar(u)
    g.estado[sumido]["ok_em"] -= P.ESQUECE_SE_SUMIDO_HA + 1
    g.esquecer_sumidos()
    assert sumido not in g.estado and semente in g.estado
    print("  OK nó sumido esquecido; semente fica mesmo fora do ar")


def test_golpe_um_peer_nao_enche_a_lista():
    r = RedeFalsa()
    semente = "http://8.8.8.8:8001"
    r.no_ar[semente] = G.GENESIS_HASH
    r.conhece[semente] = [f"http://11.0.{i // 250}.{i % 250 + 1}:8001" for i in range(5000)]
    g = _gerente(r, [semente], "inflar")
    g.descobrir()
    assert len(g.estado) <= 1 + P.MAX_NOVOS_POR_PEER, len(g.estado)
    print(f"  OK peer mandou 5000 endereços; entraram {len(g.estado) - 1}")


def test_anuncio_so_entra_se_for_verdade():
    r = RedeFalsa()
    real, outra, casa = "http://8.8.8.8:8001", "http://1.1.1.1:8001", "http://192.168.1.50:8001"
    r.no_ar[real] = G.GENESIS_HASH
    r.no_ar[outra] = "0" * 64
    g = _gerente(r, [], "anuncio")
    assert g.receber_anuncio(casa)[0] is False
    assert g.receber_anuncio("http://9.9.9.9:8001")[0] is False        # fora do ar
    assert g.receber_anuncio(outra)[0] is False
    ok, msg = g.receber_anuncio(real)
    assert ok, msg
    assert g.estado[real]["origem"] == "anunciado" and real not in g.fontes_de_blocos()
    print("  OK anúncio aceito só de nó real, público e da mesma rede (e não vira fonte)")


def test_peers_json_do_operador_nao_e_reescrito():
    from capsula.node.config import peers_path
    pp = peers_path()
    pp.write_text(json.dumps(["http://8.8.8.8:8001"]), encoding="utf-8")
    r = RedeFalsa()
    r.no_ar["http://8.8.8.8:8001"] = r.no_ar["http://1.1.1.1:8001"] = G.GENESIS_HASH
    r.conhece["http://8.8.8.8:8001"] = ["http://1.1.1.1:8001"]
    g = P.GerenciadorPeers(G.GENESIS_HASH, head_de=r.head, peers_de=r.peers_de,
                           anunciar=r.anunciar, sementes=[], permitir_local=False)
    g.descobrir()
    assert json.loads(pp.read_text(encoding="utf-8")) == ["http://8.8.8.8:8001"]
    # e num novo start o descoberto continua descoberto, não vira "manual"
    g2 = P.GerenciadorPeers(G.GENESIS_HASH, head_de=r.head, peers_de=r.peers_de,
                            anunciar=r.anunciar, sementes=[], permitir_local=False)
    assert g2.estado["http://1.1.1.1:8001"]["origem"] == "descoberto"
    assert g2.estado["http://8.8.8.8:8001"]["origem"] == "manual"
    print("  OK peers.json intocado; descoberto não vira confiável ao reiniciar")


if __name__ == "__main__":
    print("=== testes da rede ===")
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn()
    print("\nTODOS OS TESTES PASSARAM")
