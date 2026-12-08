"""Regras do consenso: o que um bloco pode conter.

Cada teste monta blocos como a API monta (CapsulaEvent + provas anexadas) e
confere o julgamento. Os golpes são os que um nó de entrada ou um validador
malicioso tentaria: cunhar moeda, gastar o saldo alheio, mudar valor ou destino
do que o usuário assinou, repetir uma operação, pagar um escrow a quem não deve.
"""

import hashlib
import json
import os
import secrets
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("CAPSULA_HOME", tempfile.mkdtemp(prefix="capsula_regras_"))

from capsula.crypto.capsula_assinatura import SigningKey  # noqa: E402

from capsula.consensus.block_validator import canonical_json_bytes, hash_block_core, merkle_root  # noqa: E402
from capsula.consenso import autorizacao as A  # noqa: E402
from capsula.consenso import regras as R  # noqa: E402
from capsula.consenso.config import RedeConfig  # noqa: E402
from capsula.marketplace import escrow as E  # noqa: E402
from capsula.node.genesis import construir_genesis  # noqa: E402
from capsula.storage.events import CapsulaEvent  # noqa: E402
from capsula.wallet.capsula_wallet import Wallet  # noqa: E402

VALIDADOR = SigningKey.generate()
OPERADOR = SigningKey.generate()
CFG = RedeConfig(validadores=(VALIDADOR.verify_key.encode().hex(),), operador=OPERADOR.verify_key.encode().hex())
OP_PUB = CFG.operador

ALICE = Wallet.from_seed("camera current regret cable negative control erode movie sponsor large roast regular")
BOB = Wallet.from_seed("abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about")
MALLORY = Wallet.from_seed("zoo zoo zoo zoo zoo zoo zoo zoo zoo zoo zoo wrong")


# ---------------------------------------------------------------------------
# como o navegador, o nó e o operador produzem eventos

def pedido(carteira, caminho="/token/transfer", tx=None):
    """Prova de uma requisição assinada (o que o middleware captura)."""
    ts, nonce, corpo = str(int(time.time())), secrets.token_hex(16), hashlib.sha256(b"{}").hexdigest()
    prova = {"tipo": "req-v1", "chave": carteira.auth_public_key, "ts": ts, "nonce": nonce,
             "metodo": "POST", "caminho": caminho, "corpo_sha256": corpo,
             "assinatura": carteira._auth_signing_key().sign(A.mensagem_requisicao("POST", caminho, ts, nonce, corpo)).signature.hex()}
    txd = None
    if tx:
        para, valor = tx
        micro = A.para_micro(valor)
        txd = {"de": carteira.address, "para": para, "valor": micro, "token": "CEDUCOIN", "nonce": nonce,
               "chave": carteira.auth_public_key,
               "assinatura": carteira._auth_signing_key().sign(A.mensagem_tx(carteira.address, nonce, para, micro, "CEDUCOIN")).signature.hex()}
    return prova, txd


def evento(tipo, meta, address="", prova=None, tx=None, operador=False, ts=None):
    ev = CapsulaEvent(type=tipo, fingerprint="", address=address, bid=0, file_hash="",
                      timestamp=ts if ts is not None else time.time(), meta=dict(meta))
    tokens = A.definir_requisicao(prova, tx) if prova is not None else None
    antes = os.environ.get("CAPSULA_OPERADOR_CHAVE")
    if operador:
        os.environ["CAPSULA_OPERADOR_CHAVE"] = OPERADOR.encode().hex()
    try:
        A.anexar(ev, operador_publico=OP_PUB)
    finally:
        if tokens:
            A.restaurar_requisicao(tokens)
        if operador:
            if antes is None:
                os.environ.pop("CAPSULA_OPERADOR_CHAVE", None)
            else:
                os.environ["CAPSULA_OPERADOR_CHAVE"] = antes
    return json.loads(ev.to_canonical_json_bytes())


def bloco(est, eventos, ts=None):
    core = {"index": est.altura + 1, "prev_hash": est.hash, "timestamp": ts or max(time.time(), est.ts + 1),
            "events": eventos, "merkle_root": merkle_root([canonical_json_bytes(e) for e in eventos])}
    return {**core, "hash": hash_block_core(core)}


def genesis():
    return R.aplicar_bloco(R.Estado(), construir_genesis(CFG), CFG)


def aplica(est, eventos, **kw):
    return R.aplicar_bloco(est, bloco(est, eventos, **kw), CFG)


def recusa(est, eventos, trecho, **kw):
    try:
        aplica(est, eventos, **kw)
    except R.BlocoInvalido as e:
        assert trecho in str(e), f"recusou pelo motivo errado: {e}"
        return str(e)
    raise AssertionError(f"aceitou um bloco que devia recusar ({trecho})")


def airdrop(est, para, valor=100.0):
    """Operador tira da pool de venda para um endereço (fato que só ele atesta)."""
    ev = evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": "CAPS_POOL_SALE", "to": para, "amount": valor},
                operador=True)
    return aplica(est, [ev])


def saldo(est, endereco):
    return est.saldos.get(endereco, 0) / A.MICRO


def transferencia(carteira, para, valor, prova=None, tx=None, ts=None):
    """Exatamente os eventos que /token/transfer grava: transferência + gas."""
    if prova is None:
        prova, tx = pedido(carteira, "/token/transfer", tx=(para, valor))
    t = evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": carteira.address, "to": para, "amount": valor},
               address=carteira.address, prova=prova, tx=tx, ts=ts)
    g = evento("TOKEN_BURN", {"token": "CEDUCOIN", "from": carteira.address, "amount": R.TAXA_LEDGER,
                              "reason": "transfer_gas"}, address=carteira.address, prova=prova, tx=tx, ts=ts)
    return [t, g]


# ---------------------------------------------------------------------------

def test_genesis_e_parametros_iguais_aos_da_api():
    est = genesis()
    assert saldo(est, "CAPS_POOL_SALE") == 2_000_000 and saldo(est, "CAPS_POOL_AIRDROP") == 500_000
    from capsula.services.pricing_engine import LEDGER_FEE, MARKETPLACE_FEE_PCT
    assert (R.TAXA_LEDGER, R.TAXA_MERCADO_PCT) == (LEDGER_FEE, MARKETPLACE_FEE_PCT)
    src = (RAIZ / "capsula" / "api" / "main.py").read_text(encoding="utf-8")
    assert f"_SOCIAL_GAS = {R.GAS_SOCIAL}" in src
    print("  OK genesis aplica as pools; taxas do consenso = padrões da API")


def test_golpe_cunhar_moeda():
    est = genesis()
    ev = evento("TOKEN_MINT", {"token": "CEDUCOIN", "to": MALLORY.address, "amount": 1_000_000}, operador=True)
    recusa(est, [ev], "moeda criada fora do genesis")
    print("  OK moeda criada fora do genesis: recusado (nem o operador cunha)")


def test_golpe_tirar_da_pool_sem_operador():
    est = genesis()
    ev = evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": "CAPS_POOL_SALE", "to": MALLORY.address, "amount": 500})
    recusa(est, [ev], "sem assinatura do operador")
    ev_falso = evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": "CAPS_POOL_SALE", "to": MALLORY.address, "amount": 500},
                      operador=True)
    ev_falso["meta"]["to"] = MALLORY.address + "x"          # mexe depois de assinado
    recusa(est, [ev_falso], "sem assinatura do operador")
    est = airdrop(est, ALICE.address)
    assert saldo(est, ALICE.address) == 100
    print("  OK saída de pool só com assinatura do operador, e sem mexer depois")


def test_transferencia_assinada_no_navegador():
    est = airdrop(genesis(), ALICE.address)
    est = aplica(est, transferencia(ALICE, BOB.address, 10))
    assert saldo(est, BOB.address) == 10 and abs(saldo(est, ALICE.address) - 89.98) < 1e-9
    print("  OK transferência com prova e transação assinadas: aceita; saldos certos (gas incluso)")


def test_golpe_no_de_entrada_muda_valor_ou_destino():
    est = airdrop(genesis(), ALICE.address)
    prova, tx = pedido(ALICE, "/token/transfer", tx=(BOB.address, 1))
    maior = transferencia(ALICE, BOB.address, 50, prova=prova, tx=tx)
    recusa(est, maior, "diferente do que o dono assinou")
    desviado = transferencia(ALICE, MALLORY.address, 1, prova=prova, tx=tx)
    recusa(est, desviado, "destino diferente")
    sem_tx = transferencia(ALICE, MALLORY.address, 1, prova=prova, tx=None)
    recusa(est, sem_tx, "sem justificativa")
    print("  OK nó de entrada não aumenta o valor, não desvia o destino e não debita sem transação assinada")


def test_golpe_gastar_o_saldo_de_outro():
    est = airdrop(genesis(), ALICE.address)
    prova, tx = pedido(MALLORY, "/token/transfer", tx=(MALLORY.address, 50))
    ev = evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": ALICE.address, "to": MALLORY.address, "amount": 50},
                address=ALICE.address, prova=prova, tx=tx)
    recusa(est, [ev], "assinado por outro")
    ev2 = evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": ALICE.address, "to": MALLORY.address, "amount": 50},
                 address=ALICE.address)
    recusa(est, [ev2], "sem autorização do dono")
    print("  OK débito de um endereço com prova de outro, ou sem prova: recusado")


def test_golpe_repetir_operacao():
    est = airdrop(genesis(), ALICE.address)
    prova, tx = pedido(ALICE, "/token/transfer", tx=(BOB.address, 5))
    est2 = aplica(est, transferencia(ALICE, BOB.address, 5, prova=prova, tx=tx))
    # o mesmo pedido, reescrito com outro horário (outro evento) num bloco seguinte
    recusa(est2, transferencia(ALICE, BOB.address, 5, prova=prova, tx=tx, ts=time.time() + 1), "prova já usada")
    # o mesmo evento exato de novo
    t = transferencia(ALICE, BOB.address, 5)
    est3 = aplica(est2, t)
    recusa(est3, t, "repetido")
    print("  OK repetir a operação (mesma prova) ou o mesmo evento em outro bloco: recusado")


def test_golpe_gastar_mais_do_que_tem():
    est = airdrop(genesis(), ALICE.address, 10)
    recusa(est, transferencia(ALICE, BOB.address, 10), "ficaria negativo")    # 10 + gas
    print("  OK saldo que ficaria negativo (valor + gas): recusado")


def test_taxas_so_no_valor_da_tabela_e_uma_por_pedido():
    est = airdrop(genesis(), ALICE.address)
    prova, _ = pedido(ALICE, "/social/react")
    certa = evento("TOKEN_BURN", {"token": "CEDUCOIN", "from": ALICE.address, "amount": R.GAS_SOCIAL},
                   address=ALICE.address, prova=prova)
    est2 = aplica(est, [certa])
    prova2, _ = pedido(ALICE, "/social/react")
    inflada = evento("TOKEN_BURN", {"token": "CEDUCOIN", "from": ALICE.address, "amount": 5},
                     address=ALICE.address, prova=prova2)
    recusa(est2, [inflada], "sem justificativa")
    duas = [evento("TOKEN_BURN", {"token": "CEDUCOIN", "from": ALICE.address, "amount": R.GAS_SOCIAL, "n": i},
                   address=ALICE.address, prova=prova2) for i in range(2)]
    recusa(est2, duas, "sem justificativa")
    print("  OK taxa só no valor exato da rota e uma por pedido")


def test_golpe_acao_em_nome_de_outro():
    est = genesis()
    sem_prova = evento("POST_CREATED", {"type": "POST_CREATED", "post_id": "p1", "autor": ALICE.address, "texto": "oi"},
                       address=ALICE.address)
    recusa(est, [sem_prova], "sem a prova dele")
    prova, _ = pedido(MALLORY, "/posts/publicar")
    outro = evento("POST_CREATED", {"type": "POST_CREATED", "post_id": "p2", "autor": ALICE.address, "texto": "oi"},
                   address=ALICE.address, prova=prova)
    recusa(est, [outro], "sem a prova dele")
    escondido = evento("POST_CREATED", {"type": "POST_CREATED", "post_id": "p3", "autor": ALICE.address, "texto": "oi"},
                       address="", prova=prova)
    recusa(est, [escondido], "diferente do dono")
    prova_a, _ = pedido(ALICE, "/posts/publicar")
    aplica(est, [evento("POST_CREATED", {"type": "POST_CREATED", "post_id": "p4", "autor": ALICE.address, "texto": "oi"},
                        address=ALICE.address, prova=prova_a)])
    print("  OK post em nome de outro (sem prova, prova alheia ou autor escondido no meta): recusado")


def _compra(est, comprador, vendedor, valor, ts):
    ev_c, chave = E.evento_criar(comprador=comprador.address, vendedor=vendedor.address, valor=valor, ts=ts)
    oid = ev_c["meta"]["order_id"]
    prova, tx = pedido(comprador, "/escrow/criar", tx=(vendedor.address, valor))
    criado = evento(ev_c["type"], ev_c["meta"], address=comprador.address, prova=prova, tx=tx, ts=ts)
    trava = evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": comprador.address, "to": ev_c["meta"]["escrow_address"],
                                      "amount": float(valor), "order_id": oid}, address=comprador.address, prova=prova, tx=tx, ts=ts)
    return aplica(est, [criado, trava], ts=ts + 1), oid, chave


def test_escrow_ponta_a_ponta():
    t0 = time.time()
    est = airdrop(genesis(), ALICE.address)
    est, oid, chave = _compra(est, ALICE, BOB, 30, t0)
    esc = E.escrow_address_for(oid)
    assert saldo(est, esc) == 30

    st = R._estado_escrow(est, oid)
    p_env, _ = pedido(BOB, "/escrow/enviar")
    env = E.evento_enviar(order_id=oid, vendedor=BOB.address, ts=t0 + 2)
    est = aplica(est, [evento(env["type"], env["meta"], address=BOB.address, prova=p_env, ts=t0 + 2)], ts=t0 + 3)

    st = R._estado_escrow(est, oid)
    lib = E.evento_liberar(order_id=oid, chave=chave, state=st, ts=t0 + 4)
    p_lib, _ = pedido(BOB, "/escrow/liberar")
    liberado = evento(lib["type"], lib["meta"], address=BOB.address, prova=p_lib, ts=t0 + 4)
    pago = evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": esc, "to": BOB.address, "amount": 30.0, "order_id": oid},
                  address=BOB.address, prova=p_lib, ts=t0 + 4)
    est2 = aplica(est, [liberado, pago], ts=t0 + 5)
    assert saldo(est2, BOB.address) == 30 and saldo(est2, esc) == 0

    # golpes sobre o mesmo escrow
    desvio = evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": esc, "to": MALLORY.address, "amount": 30.0, "order_id": oid},
                    address=BOB.address, prova=p_lib, ts=t0 + 4)
    recusa(est, [liberado, desvio], "diferente do que o estado", ts=t0 + 5)
    sem_chave = json.loads(json.dumps(lib))
    sem_chave["meta"]["chave"] = "ERRADA"
    p2, _ = pedido(MALLORY, "/escrow/liberar")
    recusa(est, [evento(sem_chave["type"], sem_chave["meta"], address=MALLORY.address, prova=p2, ts=t0 + 4)],
           "sem a chave", ts=t0 + 5)
    p3, _ = pedido(BOB, "/escrow/liberar")
    de_novo = evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": esc, "to": BOB.address, "amount": 30.0, "order_id": oid},
                     address=BOB.address, prova=p3, ts=t0 + 6)
    recusa(est2, [de_novo], "já pago", ts=t0 + 7)
    print("  OK escrow: trava, envio, liberação com a chave e pagamento; desvio, chave errada e pagar duas vezes recusados")


def test_golpe_compra_com_vendedor_trocado():
    t0 = time.time()
    est = airdrop(genesis(), ALICE.address)
    ev_c, _ = E.evento_criar(comprador=ALICE.address, vendedor=MALLORY.address, valor=30, ts=t0)   # nó troca o vendedor
    prova, tx = pedido(ALICE, "/escrow/criar", tx=(BOB.address, 30))                               # Alice assinou Bob
    criado = evento(ev_c["type"], ev_c["meta"], address=ALICE.address, prova=prova, tx=tx, ts=t0)
    trava = evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": ALICE.address, "to": ev_c["meta"]["escrow_address"],
                                      "amount": 30.0, "order_id": ev_c["meta"]["order_id"]}, address=ALICE.address,
                   prova=prova, tx=tx, ts=t0)
    recusa(est, [criado, trava], "destino diferente", ts=t0 + 1)
    print("  OK escrow criado com outro vendedor que o assinado pelo comprador: recusado")


def test_golpe_reembolso_antes_do_prazo():
    t0 = time.time()
    est = airdrop(genesis(), ALICE.address)
    est, oid, _ = _compra(est, ALICE, BOB, 20, t0)
    st = R._estado_escrow(est, oid)
    ev = {"type": E.EV_EXPIRADA, "meta": {"type": E.EV_EXPIRADA, "order_id": oid, "favorecido": ALICE.address, "valor": 20}}
    p, _ = pedido(ALICE, "/escrow/reembolsar")
    recusa(est, [evento(ev["type"], ev["meta"], address=ALICE.address, prova=p, ts=t0 + 10)], "antes do prazo", ts=t0 + 11)
    print("  OK reembolso por prazo antes do prazo (pelo relógio do bloco): recusado")


def test_propositor_so_inclui_o_que_vale_e_mantem_pedidos_inteiros():
    est = airdrop(genesis(), ALICE.address, 10)
    boa = transferencia(ALICE, BOB.address, 1)
    ruim = transferencia(ALICE, MALLORY.address, 50)                    # sem saldo
    prova, tx = pedido(ALICE, "/token/transfer", tx=(BOB.address, 2))
    meio = transferencia(ALICE, BOB.address, 2, prova=prova, tx=tx)
    meio[1]["meta"]["amount"] = 999                                      # taxa adulterada: o pedido inteiro sai
    aceitos, recusados = R.filtrar_pendentes(est, ruim + boa + meio, CFG, time.time())
    assert aceitos == boa, [e["meta"].get("amount") for e in aceitos]
    assert len(recusados) == 4
    aplica(est, aceitos)
    print("  OK propositor: descarta pedidos inválidos inteiros e o bloco resultante é aceito")


def test_mesmo_pedido_chegando_duas_vezes_na_fila():
    """O grupo repassado por um peer volta igual: entra uma vez, e não se perde.

    Antes, o arquivo repetido fazia o propositor recusar o grupo inteiro por
    "evento repetido" — a operação ficava presa na fila para sempre.
    """
    est = airdrop(genesis(), ALICE.address, 10)
    pedido_completo = transferencia(ALICE, BOB.address, 1)
    aceitos, recusados = R.filtrar_pendentes(est, pedido_completo + pedido_completo, CFG, time.time())
    assert aceitos == pedido_completo, [e["type"] for e in aceitos]
    assert not recusados, recusados
    novo = aplica(est, aceitos)
    assert novo.saldos[BOB.address] == A.para_micro(1)
    print("  OK mesmo pedido duplicado na fila: entra uma vez e continua válido")


def test_seed_local_assina_em_nome_do_dono():
    est = airdrop(genesis(), ALICE.address)
    import contextvars

    def no_proprio_no():
        A.definir_carteira_local(ALICE)
        evs = []
        for meta in ({"token": "CEDUCOIN", "from": ALICE.address, "to": BOB.address, "amount": 3, "route": "/token/transfer"},
                     {"token": "CEDUCOIN", "from": ALICE.address, "amount": 0.37, "reason": "upload_fee"}):
            tipo = "TOKEN_TRANSFER" if "to" in meta else "TOKEN_BURN"
            ev = CapsulaEvent(type=tipo, fingerprint="", address=ALICE.address, bid=0, file_hash="", timestamp=time.time(), meta=meta)
            A.anexar(ev, operador_publico=OP_PUB)
            evs.append(json.loads(ev.to_canonical_json_bytes()))
        return evs

    evs = contextvars.copy_context().run(no_proprio_no)
    est2 = aplica(est, evs)
    assert saldo(est2, BOB.address) == 3
    print("  OK no próprio nó (seed local) as provas são assinadas pela chave do dono e o bloco é aceito")


def test_sem_contador_a_mesma_carteira_assina_em_dois_lugares():
    """Assinatura sem contador: duas cópias da mesma carteira assinam sem combinar nada, e a chain aceita as duas."""
    from capsula.crypto import capsula_assinatura as S
    est = airdrop(genesis(), ALICE.address)

    # "outro aparelho": a mesma semente aberta do zero, sem nada guardado da primeira
    S._CHAVES.clear()
    um = transferencia(ALICE, BOB.address, 1.0)
    S._CHAVES.clear()
    dois = transferencia(ALICE, BOB.address, 2.0)
    est = aplica(est, um + dois)                       # no mesmo bloco
    S._CHAVES.clear()
    est = aplica(est, transferencia(ALICE, BOB.address, 3.0))   # e em outro bloco
    assert saldo(est, BOB.address) == 6

    # repetir a mesma operação continua recusado (evento e nonce do pedido só entram uma vez)
    recusa(est, um, "repetid")

    # a mesma mensagem dá sempre a mesma assinatura: não existe estado para sair do lugar
    sk = ALICE._auth_signing_key()
    a = sk.sign(b"mesma mensagem").signature
    S._CHAVES.clear()
    assert ALICE._auth_signing_key().sign(b"mesma mensagem").signature == a
    assert len(a) == S.PADRAO.tamanho and S.conferir(sk.verify_key.encode(), b"mesma mensagem", a)

    # assinatura de outro nível não vale para a chave: a chave pública amarra o nível
    fraca = S.SigningKey(ALICE._auth_seed, nivel=S.RAPIDA)
    assert fraca.verify_key.encode() != sk.verify_key.encode()
    assert not S.conferir(sk.verify_key.encode(), b"x", fraca.sign(b"x").signature)
    print("  OK sem contador: a mesma carteira assina em dois lugares e a chain aceita; repetição recusada; nível amarrado à chave")


def _prova_com_horario(carteira, ts, caminho="/token/transfer", para=None, valor=None):
    nonce, corpo = secrets.token_hex(16), hashlib.sha256(b"{}").hexdigest()
    ts = str(int(ts))
    prova = {"tipo": "req-v1", "chave": carteira.auth_public_key, "ts": ts, "nonce": nonce,
             "metodo": "POST", "caminho": caminho, "corpo_sha256": corpo,
             "assinatura": carteira._auth_signing_key().sign(A.mensagem_requisicao("POST", caminho, ts, nonce, corpo)).signature.hex()}
    micro = A.para_micro(valor)
    tx = {"de": carteira.address, "para": para, "valor": micro, "token": "CEDUCOIN", "nonce": nonce,
          "chave": carteira.auth_public_key,
          "assinatura": carteira._auth_signing_key().sign(A.mensagem_tx(carteira.address, nonce, para, micro, "CEDUCOIN")).signature.hex()}
    return prova, tx


def test_golpe_guardar_pedido_assinado_e_escrever_muito_depois():
    est = airdrop(genesis(), ALICE.address)
    agora = time.time()
    velha, tx = _prova_com_horario(ALICE, agora - R.PROVA_IDADE_MAXIMA - 60, para=BOB.address, valor=1)
    recusa(est, transferencia(ALICE, BOB.address, 1, prova=velha, tx=tx), "velha demais")
    futura, tx = _prova_com_horario(ALICE, agora + R.PROVA_ADIANTADA_MAXIMA + 60, para=BOB.address, valor=1)
    recusa(est, transferencia(ALICE, BOB.address, 1, prova=futura, tx=tx), "à frente do bloco")
    # dentro da folga (fila, rodada sem quórum, relógio do usuário um pouco adiantado): entra
    ok, tx = _prova_com_horario(ALICE, agora - 600, para=BOB.address, valor=1)
    aplica(est, transferencia(ALICE, BOB.address, 1, prova=ok, tx=tx))
    print("  OK pedido assinado guardado por mais de 1 hora (ou com horário à frente): recusado")


def test_valor_em_micro_unidades_sem_float():
    casos = {0.1: 10_000_000, "0.1": 10_000_000, 0.3: 30_000_000, 1.15: 115_000_000,
             "0.00000001": 1, 2.675: 267_500_000, 1e-8: 1, 9_999_999.99999999: 999_999_999_999_999,
             "12345678.12345678": 1_234_567_812_345_678, 10_000_000: 1_000_000_000_000_000,
             "0.000000015": 2, "0.000000014": 1}
    for valor, esperado in casos.items():
        assert A.para_micro(valor) == esperado, (valor, A.para_micro(valor), esperado)
    # o float antigo errava aqui: 0.29 * 1e8 = 28999999.999999996
    assert A.para_micro(0.29) == 29_000_000
    for ruim in (None, "", "abc", "nan", "inf", float("nan"), True):
        try:
            A.para_micro(ruim)
        except ValueError:
            continue
        raise AssertionError(f"aceitou {ruim!r}")
    print("  OK conversão para micro-unidades exata (Decimal), sem NaN, infinito ou booleano")


def test_reinicio_reconstroi_nonces_e_eventos_da_chain():
    """Depois de reiniciar, o nó recalcula o estado da chain: a repetição continua recusada."""
    prova, tx = pedido(ALICE, "/token/transfer", tx=(BOB.address, 2))
    t = transferencia(ALICE, BOB.address, 2, prova=prova, tx=tx)
    pasta = Path(tempfile.mkdtemp(prefix="capsula_reinicio_"))
    estados = [R.Estado()]
    blocos = [construir_genesis(CFG)]
    est1 = R.aplicar_bloco(estados[0], blocos[0], CFG)
    ev_air = evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": "CAPS_POOL_SALE", "to": ALICE.address, "amount": 100.0},
                    operador=True)
    blocos.append(bloco(est1, [ev_air]))
    est2 = R.aplicar_bloco(est1, blocos[1], CFG)
    blocos.append(bloco(est2, t))
    est3 = R.aplicar_bloco(est2, blocos[2], CFG)
    for i, b in enumerate(blocos, start=1):
        (pasta / f"block_{i:08d}.block").write_text(json.dumps(b), encoding="utf-8")
    refeito = R.estado_da_chain(pasta, CFG)
    assert (refeito.altura, refeito.hash, refeito.saldos) == (est3.altura, est3.hash, est3.saldos)
    assert refeito.nonces == est3.nonces and (prova["chave"], prova["nonce"]) in refeito.nonces
    assert refeito.eventos == est3.eventos
    recusa(refeito, transferencia(ALICE, BOB.address, 2, prova=prova, tx=tx, ts=time.time() + 1), "prova já usada")
    recusa(refeito, t, "repetido")
    print("  OK depois de reiniciar, nonces e eventos voltam da chain e a repetição segue recusada")


def boas_vindas(para, valor=5.0, motivo="airdrop_welcome", operador=False, registro=True):
    """Exatamente os eventos que /token/airdrop grava: saída da pool + registro."""
    t = evento("TOKEN_TRANSFER", {"token": "CEDUCOIN", "from": "CAPS_POOL_AIRDROP", "to": para, "amount": valor,
                                  "reason": motivo}, operador=operador)
    g = evento("AIRDROP_GRANTED", {"token": "CEDUCOIN", "to": para, "amount": valor, "lock_days": 14}, address=para)
    return [t, g] if registro else [t]


def test_airdrop_tem_regra_propria_que_todo_no_confere():
    from capsula.services import token_economics as TE
    assert (R.AIRDROP_VALOR, R.AIRDROP_POOL) == (TE.AIRDROP_AMOUNT, TE.POOL_ADDRESSES["AIRDROP"])
    est = genesis()
    est = aplica(est, boas_vindas(ALICE.address))              # sem operador: a regra basta
    assert saldo(est, ALICE.address) == 5 and saldo(est, "CAPS_POOL_AIRDROP") == 500_000 - 5
    recusa(est, boas_vindas(ALICE.address), "airdrop repetido")
    recusa(est, boas_vindas(ALICE.address, operador=True), "airdrop repetido")   # nem o operador repete
    recusa(est, boas_vindas(BOB.address, valor=500), "valor diferente")
    recusa(est, boas_vindas(BOB.address, valor=500, operador=True), "valor diferente")
    recusa(est, boas_vindas(BOB.address, motivo="premio"), "não é airdrop")
    recusa(est, boas_vindas("CAPS_POOL_SALE"), "não é de usuário")
    queima = evento("TOKEN_BURN", {"token": "CEDUCOIN", "from": "CAPS_POOL_AIRDROP", "amount": 5.0,
                                   "reason": "airdrop_welcome"}, operador=True)
    recusa(est, [queima], "não é airdrop")
    recusa(est, boas_vindas(BOB.address)[1:], "sem o airdrop antes")          # registro sozinho
    recusa(est, boas_vindas(BOB.address)[::-1], "sem o airdrop antes")        # registro antes da saída
    est = aplica(est, boas_vindas(BOB.address, registro=False))
    est = aplica(est, boas_vindas(BOB.address)[1:])                          # registro no bloco seguinte
    recusa(est, boas_vindas(BOB.address)[1:], "registro de airdrop repetido")
    print("  OK airdrop: 5 CEDU, só para usuário, uma vez por endereço, conferido por todo nó")


if __name__ == "__main__":
    print("=== regras do consenso ===")
    for nome, fn in list(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn()
    print("\nTODOS OS TESTES PASSARAM")
