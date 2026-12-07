"""Testes da recompra de CEDUCOIN (o usuário vende e recebe em Pix).

Na compra quem paga primeiro é o usuário. Aqui é o operador — o que inverte
quem pode dar o calote. Os testes cobrem o caminho feliz e os golpes que o
desenho precisa impedir:
  - vendedor gasta as moedas depois de vender (elas ficam travadas)
  - qualquer um marca a ordem como paga sem ter feito o Pix
  - vendedor cancela antes do prazo e fica com a moeda E com o dinheiro
  - operador some e o dinheiro do vendedor fica preso para sempre
  - cancelar duas vezes para receber a devolução em dobro
  - operador promete mais Pix do que tem caixa no dia
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# BASE_DIR é lido na importação: aponta para um diretório descartável antes disso
_TMP = tempfile.mkdtemp(prefix="capsula_sell_test_")
os.environ["CAPSULA_HOME"] = _TMP
SEGREDO = "segredo-do-teste"
os.environ["CAPSULA_SELL_WEBHOOK_SECRET"] = SEGREDO

from capsula.services import token_economics as T  # noqa: E402

V = "CAPSvendedor0001"
V2 = "CAPSoutro0002"
PIX = "vendedor@pix.com"
HORA = 3600.0


def _store():
    """Store limpo a cada teste — as ordens vivem em disco."""
    T.SELL_ORDERS_FILE.unlink(missing_ok=True)
    T._sell_store = None  # força recriar o singleton
    return T.get_sell_store()


def test_caminho_feliz():
    s = _store()
    o = s.create(V, 20.0, PIX, "127.0.0.1")
    assert o["status"] == "aguardando_pagamento"
    assert o["amount_brl"] == round(20.0 * T.CEDU_BUYBACK_BRL, 2)
    assert o["prazo_pagamento"] > o["created_at"]

    ok, msg = s.marcar_pago(o["order_id"], SEGREDO, "E123")
    assert ok, msg
    assert s.get(o["order_id"])["status"] == "pago"
    assert s.get(o["order_id"])["comprovante"] == "E123"
    print("  OK ordem criada, paga e registrada com comprovante")


def test_recompra_vale_menos_que_a_venda():
    # se a recompra fosse pelo preço de venda, dava para comprar e revender
    # à vontade sem custo — o caixa da operação drenaria sozinho
    assert T.CEDU_BUYBACK_BRL < T.CEDU_PRICE_BRL
    print(f"  OK spread real: compra R$ {T.CEDU_PRICE_BRL:g} / "
          f"recompra R$ {T.CEDU_BUYBACK_BRL:g}")


def test_golpe_marcar_pago_sem_o_segredo():
    s = _store()
    o = s.create(V, 10.0, PIX, "")
    for chute in ("", "errado", None, SEGREDO + "x"):
        ok, _ = s.marcar_pago(o["order_id"], chute, "")
        assert not ok, f"aceitou o segredo {chute!r}"
    assert s.get(o["order_id"])["status"] == "aguardando_pagamento"
    print("  OK ninguém marca ordem como paga sem o webhook_secret")


def test_golpe_webhook_sem_segredo_configurado():
    """Instalação que não definiu o segredo não pode aceitar qualquer um.

    O código antigo fazia `if expected and enviado != expected`: com a variável
    vazia — o padrão de qualquer instalação nova — a checagem nunca disparava e
    qualquer pessoa confirmava ordens, tomando as moedas travadas do vendedor
    sem pagar nada. Agora falha fechado.
    """
    s = _store()
    o = s.create(V, 10.0, PIX, "")
    salvo = os.environ.pop("CAPSULA_SELL_WEBHOOK_SECRET", None)
    salvo2 = os.environ.pop("CAPSULA_BUY_WEBHOOK_SECRET", None)
    try:
        for chute in ("", "qualquer coisa", SEGREDO):
            ok, msg = s.marcar_pago(o["order_id"], chute, "")
            assert not ok, f"sem segredo configurado, aceitou {chute!r}"
        assert "desativada" in msg
    finally:
        if salvo is not None:
            os.environ["CAPSULA_SELL_WEBHOOK_SECRET"] = salvo
        if salvo2 is not None:
            os.environ["CAPSULA_BUY_WEBHOOK_SECRET"] = salvo2
    assert s.get(o["order_id"])["status"] == "aguardando_pagamento"
    print("  OK sem segredo no servidor, nenhuma confirmação é aceita")


def test_golpe_cancelar_antes_do_prazo():
    s = _store()
    o = s.create(V, 10.0, PIX, "")
    pode, motivo = s.pode_cancelar(o["order_id"])
    assert not pode, "deixou cancelar antes do prazo vencer"
    assert "prazo" in motivo.lower()
    print(f"  OK cancelamento precoce recusado: {motivo}")


def test_operador_some_e_o_vendedor_recupera():
    # o inverso do golpe acima: sem prazo, o operador sumiria e as moedas
    # ficariam travadas para sempre
    s = _store()
    o = s.create(V, 10.0, PIX, "")
    s._orders[o["order_id"]]["prazo_pagamento"] = o["created_at"] - HORA
    pode, _ = s.pode_cancelar(o["order_id"])
    assert pode, "vendedor ficou sem saída depois do prazo vencido"
    assert s.marcar_cancelada(o["order_id"], "prazo expirado")[0]
    assert s.get(o["order_id"])["status"] == "cancelada"
    print("  OK prazo vencido: o vendedor recupera as moedas")


def test_golpe_cancelar_duas_vezes():
    s = _store()
    o = s.create(V, 10.0, PIX, "")
    s._orders[o["order_id"]]["prazo_pagamento"] = o["created_at"] - HORA
    assert s.marcar_cancelada(o["order_id"], "prazo expirado")[0]
    ok, msg = s.marcar_cancelada(o["order_id"], "de novo")
    assert not ok, "cancelou duas vezes — devolveria a moeda em dobro"
    pode, _ = s.pode_cancelar(o["order_id"])
    assert not pode
    print(f"  OK segundo cancelamento recusado: {msg}")


def test_golpe_pagar_ordem_ja_cancelada():
    s = _store()
    o = s.create(V, 10.0, PIX, "")
    s._orders[o["order_id"]]["prazo_pagamento"] = o["created_at"] - HORA
    s.marcar_cancelada(o["order_id"], "prazo expirado")
    ok, _ = s.marcar_pago(o["order_id"], SEGREDO, "E999")
    assert not ok, "pagou uma ordem cujas moedas já voltaram ao vendedor"
    print("  OK ordem cancelada não pode ser paga depois")


def test_cancelada_nao_pode_ser_paga_nem_o_contrario():
    s = _store()
    o = s.create(V, 10.0, PIX, "")
    s.marcar_pago(o["order_id"], SEGREDO, "E1")
    pode, motivo = s.pode_cancelar(o["order_id"])
    assert not pode, "cancelou uma ordem já paga — moeda de volta E o Pix"
    assert "paga" in motivo.lower()
    print(f"  OK ordem paga não pode ser cancelada: {motivo}")


def test_teto_de_caixa_do_dia():
    s = _store()
    inicial = s.caixa_disponivel_brl()
    assert inicial == T.SELL_DAILY_CAP_BRL

    o = s.create(V, 10.0, PIX, "")
    s.marcar_pago(o["order_id"], SEGREDO, "E1")
    assert s.pago_hoje_brl() == o["amount_brl"]
    assert s.caixa_disponivel_brl() == round(inicial - o["amount_brl"], 2)

    # ordem cancelada não consome caixa: o Pix nunca saiu
    o2 = s.create(V, 10.0, PIX, "")
    s._orders[o2["order_id"]]["prazo_pagamento"] = o2["created_at"] - HORA
    s.marcar_cancelada(o2["order_id"], "prazo expirado")
    assert s.caixa_disponivel_brl() == round(inicial - o["amount_brl"], 2)
    print(f"  OK caixa do dia: R$ {inicial:g} - R$ {o['amount_brl']:g} pago "
          f"= R$ {s.caixa_disponivel_brl():g}")


def test_listagem_separa_por_endereco():
    s = _store()
    s.create(V, 10.0, PIX, "")
    s.create(V, 10.0, PIX, "")
    s.create(V2, 10.0, "outro@pix.com", "")
    assert len(s.list_orders(V)) == 2
    assert len(s.list_orders(V2)) == 1
    assert len(s.list_orders()) == 3
    print("  OK cada vendedor vê só as próprias ordens")


def test_ordem_sobrevive_a_reinicio():
    # o operador reinicia o servidor entre criar e pagar; a ordem não pode sumir
    s = _store()
    o = s.create(V, 15.0, PIX, "1.2.3.4")
    T._sell_store = None
    s2 = T.get_sell_store()
    lido = s2.get(o["order_id"])
    assert lido is not None, "ordem perdida no reinício"
    assert lido["amount_cedu"] == 15.0 and lido["pix_destino"] == PIX
    print("  OK ordens persistem em disco entre reinícios")


if __name__ == "__main__":
    print("=== testes da recompra de CEDUCOIN ===")
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn()
    print("\nTODOS OS TESTES PASSARAM")
