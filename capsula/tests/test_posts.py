"""Testes do feed social (posts, curtidas, comentários)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from capsula.social import posts as S  # noqa: E402

A = "CAPSalice001"
B = "CAPSbob002"
C = "CAPScarol003"
T0 = 1_700_000_000.0


def _feed(evs):
    f = {}
    for ev in sorted(evs, key=lambda e: e["timestamp"]):
        S._aplicar(f, ev)
    return f


def test_publicar_e_hashtags():
    ev = S.evento_publicar(autor=A, texto="Vendendo meu #tenis na #loja do Capsula", ts=T0)
    pid = ev["meta"]["post_id"]
    p = _feed([ev])[pid]
    assert p.autor == A and "tenis" in p.hashtags and "loja" in p.hashtags
    print("  OK post publicado, hashtags extraídas")


def test_validacoes():
    for texto, motivo in ((" ", "vazio"), ("", "vazio"), ("x" * 2000, "longo demais")):
        try:
            S.evento_publicar(autor=A, texto=texto)
            raise AssertionError(f"aceitou post {motivo}")
        except ValueError:
            pass
    try:
        S.evento_comentar(post_id="x", autor=A, texto="")
        raise AssertionError("aceitou comentário vazio")
    except ValueError:
        pass
    print("  OK posts e comentários inválidos rejeitados")


def test_curtida_e_idempotencia():
    ev = S.evento_publicar(autor=A, texto="oi", ts=T0)
    pid = ev["meta"]["post_id"]

    # bob curte duas vezes -> a segunda DESCURTE (alternável)
    l1 = S.evento_curtir(post_id=pid, quem=B, ts=T0 + 1)
    assert len(_feed([ev, l1])[pid].curtidas) == 1
    l2 = S.evento_curtir(post_id=pid, quem=B, ts=T0 + 2)
    assert len(_feed([ev, l1, l2])[pid].curtidas) == 0

    # bob e carol curtem -> 2 (sem duplicar)
    l3 = S.evento_curtir(post_id=pid, quem=B, ts=T0 + 3)
    l4 = S.evento_curtir(post_id=pid, quem=C, ts=T0 + 4)
    p = _feed([ev, l1, l2, l3, l4])[pid]
    assert len(p.curtidas) == 2
    assert p.to_dict(eu=B)["eu_curti"] is True
    assert p.to_dict(eu="CAPSestranho")["eu_curti"] is False
    print("  OK curtida alternável, sem duplicar por carteira")


def test_comentarios():
    ev = S.evento_publicar(autor=A, texto="alguém usa isso?", ts=T0)
    pid = ev["meta"]["post_id"]
    c1 = S.evento_comentar(post_id=pid, autor=B, texto="eu uso!", ts=T0 + 1)
    c2 = S.evento_comentar(post_id=pid, autor=C, texto="também", ts=T0 + 2)
    p = _feed([ev, c1, c2])[pid]
    assert len(p.comentarios) == 2 and p.comentarios[0].autor == B
    print("  OK comentários em ordem")


def test_so_o_autor_apaga():
    ev = S.evento_publicar(autor=A, texto="segredo", ts=T0)
    pid = ev["meta"]["post_id"]

    fraude = S.evento_apagar(post_id=pid, autor=B, ts=T0 + 1)
    p = _feed([ev, fraude])[pid]
    assert not p.apagado and p.texto == "segredo", "estranho apagou post alheio!"

    ok = S.evento_apagar(post_id=pid, autor=A, ts=T0 + 2)
    p = _feed([ev, fraude, ok])[pid]
    assert p.apagado and p.texto == ""
    print("  OK só o autor apaga o próprio post")


def test_feed_deterministico():
    ev = S.evento_publicar(autor=A, texto="ordem", ts=T0)
    pid = ev["meta"]["post_id"]
    evs = [ev,
           S.evento_curtir(post_id=pid, quem=B, ts=T0 + 1),
           S.evento_curtir(post_id=pid, quem=C, ts=T0 + 2),
           S.evento_comentar(post_id=pid, autor=B, texto="ok", ts=T0 + 3)]

    import itertools
    finais = {(len(f[pid].curtidas), len(f[pid].comentarios))
              for perm in itertools.permutations(evs) if (f := _feed(list(perm)))}
    assert finais == {(2, 1)}, finais
    print("  OK feed determinístico em qualquer ordem de chegada")


def test_listagem_em_disco():
    import json
    import tempfile
    d = Path(tempfile.mkdtemp())
    (d / "blocks").mkdir()
    (d / "pending").mkdir()

    e1 = S.evento_publicar(autor=A, texto="primeiro #capsula", ts=T0)
    e2 = S.evento_publicar(autor=B, texto="segundo post", ts=T0 + 10)
    like = S.evento_curtir(post_id=e2["meta"]["post_id"], quem=A, ts=T0 + 11)
    (d / "blocks" / "block_00000001.block").write_text(
        json.dumps({"index": 1, "events": [e1, e2, like]}), encoding="utf-8")

    r = S.listar(ledger_root=d, eu=A)
    assert r["total"] == 2
    assert r["posts"][0]["texto"] == "segundo post"        # mais recente primeiro
    assert r["posts"][0]["curtidas"] == 1 and r["posts"][0]["eu_curti"] is True

    r2 = S.listar(ledger_root=d, hashtag="capsula")
    assert r2["total"] == 1 and "capsula" in r2["posts"][0]["hashtags"]

    r3 = S.listar(ledger_root=d, autor=B)
    assert r3["total"] == 1 and r3["posts"][0]["autor"] == B
    print("  OK listagem do disco: ordem, curtidas, filtro por hashtag e autor")


if __name__ == "__main__":
    print("=== testes do feed social ===")
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn()
    print("\nTODOS OS TESTES PASSARAM")
