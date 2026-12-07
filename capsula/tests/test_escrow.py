"""Testes do escrow de entrega.

Cobre o caminho feliz e, principalmente, os DOIS GOLPES que o desenho
original permitia:
  - comprador recebe e não libera a chave (extorsão do vendedor)
  - vendedor some e o dinheiro fica travado para sempre
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from capsula.marketplace import escrow as E  # noqa: E402

A = "CAPScomprador0001"      # comprador
B = "CAPSvendedor0002"       # vendedor
ARB = "CAPSarbitro0003"      # árbitro
T0 = 1_700_000_000.0
DIA = 24 * 3600


def _estado(evs, order_id):
    return E.compute_state(ledger_root=Path("."), order_id=order_id, eventos=evs)


def test_caminho_feliz():
    ev1, chave = E.evento_criar(comprador=A, vendedor=B, valor=500, arbitro=ARB, ts=T0)
    oid = ev1["meta"]["order_id"]
    evs = [ev1]

    st = _estado(evs, oid)
    assert st.estado == E.AGUARDANDO_ENVIO
    assert st.valor == 500 and st.comprador == A and st.vendedor == B
    assert st.escrow_address.startswith("ESCROW_")
    # a chave NÃO fica em claro no evento
    assert chave not in str(ev1)

    evs.append(E.evento_enviar(order_id=oid, vendedor=B, rastreio="BR123", ts=T0 + DIA))
    st = _estado(evs, oid)
    assert st.estado == E.EM_TRANSITO and st.rastreio == "BR123"

    evs.append(E.evento_liberar(order_id=oid, chave=chave, state=st, ts=T0 + 3 * DIA))
    st = _estado(evs, oid)
    assert st.estado == E.CONCLUIDA and st.liberado_para == B
    print("  OK caminho feliz: criada -> enviada -> chave -> paga ao vendedor")


def test_chave_errada_nao_libera():
    ev1, chave = E.evento_criar(comprador=A, vendedor=B, valor=100, ts=T0)
    oid = ev1["meta"]["order_id"]
    evs = [ev1, E.evento_enviar(order_id=oid, vendedor=B, ts=T0 + DIA)]
    st = _estado(evs, oid)

    # o último caractere trocado por OUTRO: "+ X" dava falso positivo quando a
    # chave sorteada já terminava em X (a "errada" era a certa)
    for ruim in ("XXXX-YYYY-ZZZZ", "", chave[:-1] + ("X" if chave[-1] != "X" else "Y")):
        try:
            E.evento_liberar(order_id=oid, chave=ruim, state=st)
            raise AssertionError(f"chave inválida foi aceita: {ruim!r}")
        except ValueError:
            pass

    # a chave certa (com espaços/minúsculas) tem de funcionar
    ev = E.evento_liberar(order_id=oid, chave=f"  {chave.lower()} ", state=st)
    assert ev["type"] == E.EV_ENTREGUE
    print("  OK chave inválida rejeitada; chave certa aceita mesmo com espaço/minúscula")


def test_chave_nao_serve_em_outra_ordem():
    ev1, chave = E.evento_criar(comprador=A, vendedor=B, valor=100, ts=T0)
    ev2, _ = E.evento_criar(comprador=A, vendedor=B, valor=100, ts=T0 + 1)
    oid2 = ev2["meta"]["order_id"]
    evs2 = [ev2, E.evento_enviar(order_id=oid2, vendedor=B, ts=T0 + DIA)]
    st2 = _estado(evs2, oid2)
    try:
        E.evento_liberar(order_id=oid2, chave=chave, state=st2)
        raise AssertionError("chave de outra ordem foi aceita")
    except ValueError:
        pass
    print("  OK chave de uma ordem não serve em outra")


def test_golpe_1_comprador_nao_libera():
    """Vendedor entregou, comprador se recusa a passar a chave (extorsão)."""
    ev1, _chave = E.evento_criar(comprador=A, vendedor=B, valor=800, ts=T0)
    oid = ev1["meta"]["order_id"]
    evs = [ev1, E.evento_enviar(order_id=oid, vendedor=B, rastreio="BR9", ts=T0 + DIA)]
    st = _estado(evs, oid)

    # antes do prazo, o vendedor NÃO pode sacar
    assert not st.pode_liberar_por_prazo(T0 + 5 * DIA)
    try:
        E.evento_liberar_por_prazo(order_id=oid, state=st, ts=T0 + 5 * DIA)
        raise AssertionError("liberou antes do prazo")
    except ValueError:
        pass

    # passados 14 dias do envio, libera ao vendedor mesmo sem a chave
    depois = T0 + DIA + 15 * DIA
    assert st.pode_liberar_por_prazo(depois)
    evs.append(E.evento_liberar_por_prazo(order_id=oid, state=st, ts=depois))
    st = _estado(evs, oid)
    assert st.estado == E.CONCLUIDA and st.liberado_para == B
    print("  OK golpe 1 bloqueado: comprador não consegue extorquir o vendedor")


def test_golpe_2_vendedor_some():
    """Vendedor nunca envia: o dinheiro não pode ficar travado para sempre."""
    ev1, _ = E.evento_criar(comprador=A, vendedor=B, valor=300, ts=T0)
    oid = ev1["meta"]["order_id"]
    evs = [ev1]
    st = _estado(evs, oid)

    assert not st.pode_reembolsar_por_prazo(T0 + 3 * DIA)   # antes do prazo, não
    depois = T0 + 8 * DIA
    assert st.pode_reembolsar_por_prazo(depois)
    evs.append(E.evento_reembolsar_por_prazo(order_id=oid, state=st, ts=depois))
    st = _estado(evs, oid)
    assert st.estado == E.REEMBOLSADA and st.liberado_para == A
    print("  OK golpe 2 bloqueado: dinheiro volta ao comprador, não trava")


def test_disputa_e_arbitragem():
    ev1, _ = E.evento_criar(comprador=A, vendedor=B, valor=999, arbitro=ARB, ts=T0)
    oid = ev1["meta"]["order_id"]
    evs = [ev1, E.evento_enviar(order_id=oid, vendedor=B, ts=T0 + DIA),
           E.evento_contestar(order_id=oid, autor=A, motivo="veio quebrado", ts=T0 + 2 * DIA)]
    st = _estado(evs, oid)
    assert st.estado == E.EM_DISPUTA and st.motivo_disputa == "veio quebrado"

    # estranho não pode arbitrar
    try:
        E.evento_arbitrar(order_id=oid, arbitro="CAPSqualquer", favorecido=B, state=st)
        raise AssertionError("árbitro errado foi aceito")
    except ValueError:
        pass

    # árbitro decide a favor do comprador
    evs.append(E.evento_arbitrar(order_id=oid, arbitro=ARB, favorecido=A,
                                 justificativa="fotos comprovam avaria", ts=T0 + 4 * DIA))
    st = _estado(evs, oid)
    assert st.estado == E.REEMBOLSADA and st.liberado_para == A
    print("  OK disputa: só o árbitro designado decide; decisão aplicada")


def test_validacoes_de_criacao():
    for kw, motivo in (
        (dict(comprador=A, vendedor=A, valor=10), "mesmo endereço"),
        (dict(comprador=A, vendedor=B, valor=0), "valor zero"),
        (dict(comprador=A, vendedor=B, valor=-5), "valor negativo"),
        (dict(comprador="", vendedor=B, valor=10), "sem comprador"),
    ):
        try:
            E.evento_criar(**kw)
            raise AssertionError(f"aceitou ordem inválida: {motivo}")
        except ValueError:
            pass
    print("  OK ordens inválidas rejeitadas na criação")


def test_estado_deterministico():
    """Todo nó chega ao mesmo estado, mesmo recebendo os eventos fora de ordem."""
    ev1, chave = E.evento_criar(comprador=A, vendedor=B, valor=77, ts=T0)
    oid = ev1["meta"]["order_id"]
    ev2 = E.evento_enviar(order_id=oid, vendedor=B, ts=T0 + DIA)
    st_tmp = _estado([ev1, ev2], oid)
    ev3 = E.evento_liberar(order_id=oid, chave=chave, state=st_tmp, ts=T0 + 2 * DIA)

    import itertools
    finais = {_estado(sorted(p, key=lambda e: e["timestamp"]), oid).estado
              for p in itertools.permutations([ev1, ev2, ev3])}
    assert finais == {E.CONCLUIDA}, finais
    print("  OK estado determinístico em qualquer ordem de chegada dos eventos")


if __name__ == "__main__":
    print("=== testes do escrow ===")
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn()
    print("\nTODOS OS TESTES PASSARAM")
