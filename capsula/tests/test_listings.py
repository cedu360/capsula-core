"""Testes dos anúncios de produto (catálogo + busca)."""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from capsula.marketplace import listings as L  # noqa: E402

V1 = "CAPSvendedor0001"
V2 = "CAPSvendedor0002"
T0 = 1_700_000_000.0


def _catalogo(evs):
    """Aplica eventos direto (sem tocar disco)."""
    cat = {}
    for ev in sorted(evs, key=lambda e: e["timestamp"]):
        L._aplicar(cat, ev)
    return cat


def test_criar_e_estado():
    ev = L.evento_criar(vendedor=V1, titulo="Tênis Nike Air", preco=250,
                        categoria="calcados", descricao="tamanho 42, pouco uso",
                        estoque=2, regiao="MG", ts=T0)
    lid = ev["meta"]["listing_id"]
    it = _catalogo([ev])[lid]
    assert it.titulo == "Tênis Nike Air" and it.preco == 250
    assert it.estoque == 2 and it.disponivel()
    print("  OK anúncio criado com os campos certos")


def test_validacoes():
    casos = [
        (dict(titulo="", preco=10), "título vazio"),
        (dict(titulo="x" * 200, preco=10), "título longo demais"),
        (dict(titulo="ok", preco=0), "preço zero"),
        (dict(titulo="ok", preco=-5), "preço negativo"),
        (dict(titulo="ok", preco=10, estoque=0), "estoque zero"),
        (dict(titulo="ok", preco=10, categoria="xpto"), "categoria inválida"),
        (dict(titulo="ok", preco=10, tipo="etereo"), "tipo inválido"),
        (dict(titulo="ok", preco=10, fotos=["h"] * 20), "fotos demais"),
    ]
    for kw, motivo in casos:
        try:
            L.evento_criar(vendedor=V1, **{"categoria": "outros", "tipo": "fisico", **kw})
            raise AssertionError(f"aceitou anúncio inválido: {motivo}")
        except ValueError:
            pass
    print("  OK anúncios inválidos rejeitados")


def test_so_o_dono_altera():
    ev = L.evento_criar(vendedor=V1, titulo="Violão", preco=400, ts=T0)
    lid = ev["meta"]["listing_id"]
    # um estranho tenta baixar o preço
    fraude = L.evento_atualizar(listing_id=lid, vendedor=V2, campos={"preco": 1}, ts=T0 + 10)
    it = _catalogo([ev, fraude])[lid]
    assert it.preco == 400, "estranho conseguiu alterar o anúncio!"
    # o dono altera
    ok = L.evento_atualizar(listing_id=lid, vendedor=V1, campos={"preco": 350}, ts=T0 + 20)
    it = _catalogo([ev, fraude, ok])[lid]
    assert it.preco == 350
    print("  OK só o dono altera o anúncio")


def test_venda_baixa_estoque_e_esgota():
    ev = L.evento_criar(vendedor=V1, titulo="Camiseta", preco=50, estoque=2, ts=T0)
    lid = ev["meta"]["listing_id"]
    v1 = L.evento_vendido(listing_id=lid, order_id="o1", ts=T0 + 1)
    it = _catalogo([ev, v1])[lid]
    assert it.estoque == 1 and it.vendas == 1 and it.disponivel()

    v2 = L.evento_vendido(listing_id=lid, order_id="o2", ts=T0 + 2)
    it = _catalogo([ev, v1, v2])[lid]
    assert it.estoque == 0 and it.estado == L.ESGOTADO and not it.disponivel()
    print("  OK venda baixa estoque e esgota o anúncio")


def test_pausar_reativar_encerrar():
    ev = L.evento_criar(vendedor=V1, titulo="Mesa", preco=300, ts=T0)
    lid = ev["meta"]["listing_id"]

    p = L.evento_pausar(listing_id=lid, vendedor=V1, ts=T0 + 1)
    assert _catalogo([ev, p])[lid].estado == L.PAUSADO

    r = L.evento_reativar(listing_id=lid, vendedor=V1, ts=T0 + 2)
    assert _catalogo([ev, p, r])[lid].estado == L.ATIVO

    e = L.evento_encerrar(listing_id=lid, vendedor=V1, ts=T0 + 3)
    it = _catalogo([ev, p, r, e])[lid]
    assert it.estado == L.ENCERRADO and not it.disponivel()
    print("  OK pausar / reativar / encerrar")


def test_busca_sem_acento_e_ranking():
    evs = [
        L.evento_criar(vendedor=V1, titulo="Tênis Nike Air Max", preco=300,
                       categoria="calcados", descricao="corrida", ts=T0),
        L.evento_criar(vendedor=V2, titulo="Meia esportiva", preco=20,
                       categoria="roupas", descricao="combina com tênis", ts=T0 + 1),
        L.evento_criar(vendedor=V1, titulo="Notebook Dell", preco=2500,
                       categoria="eletronicos", ts=T0 + 2),
    ]
    cat = _catalogo(evs)

    # busca sem acento tem de achar "Tênis"
    termos = L.tokens("tenis")
    achou = [i for i in cat.values() if termos & L.tokens(i.titulo + " " + i.descricao)]
    assert len(achou) == 2, [i.titulo for i in achou]

    # título vale mais que descrição
    def pontos(i):
        return (sum(3 for x in termos if x in L.tokens(i.titulo))
                + sum(1 for x in termos if x in L.tokens(i.descricao)))
    ranked = sorted(achou, key=lambda i: -pontos(i))
    assert ranked[0].titulo.startswith("Tênis"), "título deveria rankear acima da descrição"
    print("  OK busca ignora acento e prioriza o título")


def test_catalogo_deterministico(tmp=None):
    """Eventos fora de ordem produzem o mesmo catálogo."""
    ev = L.evento_criar(vendedor=V1, titulo="Cadeira", preco=100, estoque=3, ts=T0)
    lid = ev["meta"]["listing_id"]
    up = L.evento_atualizar(listing_id=lid, vendedor=V1, campos={"preco": 90}, ts=T0 + 5)
    sold = L.evento_vendido(listing_id=lid, order_id="o1", ts=T0 + 9)

    import itertools
    finais = {(c[lid].preco, c[lid].estoque)
              for p in itertools.permutations([ev, up, sold])
              if (c := _catalogo(list(p)))}
    assert finais == {(90, 2)}, finais
    print("  OK catálogo determinístico em qualquer ordem de chegada")


def test_persistencia_no_ledger():
    """carregar_catalogo lê de verdade os arquivos do ledger."""
    import json
    d = Path(tempfile.mkdtemp())
    (d / "blocks").mkdir()
    (d / "pending").mkdir()
    ev = L.evento_criar(vendedor=V1, titulo="Bicicleta", preco=800, ts=T0)
    lid = ev["meta"]["listing_id"]
    (d / "blocks" / "block_00000001.block").write_text(
        json.dumps({"index": 1, "events": [ev]}), encoding="utf-8")

    cat = L.carregar_catalogo(ledger_root=d)
    assert lid in cat and cat[lid].titulo == "Bicicleta"

    res = L.buscar(ledger_root=d, q="bicicleta")
    assert res["total"] == 1 and res["itens"][0]["preco"] == 800
    print("  OK catálogo e busca lendo do ledger em disco")


if __name__ == "__main__":
    print("=== testes de anúncios ===")
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn()
    print("\nTODOS OS TESTES PASSARAM")
