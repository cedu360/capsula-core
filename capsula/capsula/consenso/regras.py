"""O que um bloco pode conter. Todo nó confere; validador só assina o que passou.

Antes, um bloco era aceito se o hash e o encadeamento fechassem. Um bloco
coerente que cunhasse moeda para o atacante, ou transferisse o saldo de outra
pessoa, passava. Agora cada evento é julgado contra o estado da chain:

DINHEIRO (TOKEN_MINT, TOKEN_TRANSFER, TOKEN_BURN)
  - moeda só é criada no bloco genesis;
  - nenhum saldo fica negativo (contas em micro-unidades inteiras);
  - saída do endereço de um USUÁRIO precisa da prova assinada por ele e de uma
    justificativa: a taxa exata da rota pedida (uma por pedido) ou a transação
    assinada no navegador com o mesmo destino e valor;
  - saída de ESCROW de loja segue a máquina de estados do escrow, recalculada da
    chain: só paga a quem o estado manda, o valor da ordem, uma vez;
  - saída da pool de AIRDROP tem regra própria, que todo nó confere sem
    depender do operador: 5 CEDU, para um endereço de usuário, uma vez por
    endereço (AIRDROP_GRANTED só depois dessa saída, uma vez);
  - saída de qualquer outro endereço do protocolo (outras pools, escrow de
    contratos) precisa da assinatura do operador.

AÇÕES
  - evento que aponta um usuário como autor precisa da prova assinada por ele;
  - transições do escrow só por quem pode fazê-las (comprador, vendedor,
    árbitro, quem tem a chave de entrega, ou prazo vencido pelo relógio do bloco);
  - uma prova (chave, nonce) só vale num bloco: repetir a operação, no mesmo nó
    ou em outro, é recusado;
  - o mesmo evento não entra duas vezes.

Não julgado aqui (fica a cargo de mais de 2/3 dos validadores honestos): eventos
sem autor, como registro de acesso público a documento.
"""

from __future__ import annotations

import copy
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from capsula.consensus.block_validator import validate_block_core
from capsula.consenso import autorizacao as A
from capsula.consenso.config import RedeConfig

# Parâmetros da rede. Fixos aqui de propósito: se cada nó lesse do próprio
# ambiente (CAPSULA_LEDGER_FEE...), nós com valores diferentes discordariam do
# mesmo bloco. tests/test_consenso.py confere que batem com os padrões da API.
TAXA_LEDGER = 0.02
GAS_SOCIAL = 0.005
TAXA_MERCADO_PCT = 0.03

TARIFAS_FIXAS = {
    "/token/transfer": TAXA_LEDGER,
    "/market/list": TAXA_LEDGER,
    "/ownership/transfer": TAXA_LEDGER,
    "/contract/create": TAXA_LEDGER,
    "/contract/sign": TAXA_LEDGER,
    "/legal_contract/deploy": TAXA_LEDGER,
    "/execution/deploy": TAXA_LEDGER,
    "/execution/call": TAXA_LEDGER,
    "/social/comment": GAS_SOCIAL,
    "/social/react": GAS_SOCIAL,
}

TIPOS_DINHEIRO = ("TOKEN_MINT", "TOKEN_TRANSFER", "TOKEN_BURN")
ESCROW_TIPOS = ("escrow_created", "escrow_shipped", "escrow_released", "escrow_refunded",
                "escrow_auto_released", "escrow_disputed", "escrow_arbitrated", "escrow_cancelled")
# módulos que guardam o autor num campo próprio do meta: tem de ser o dono do evento
CAMPO_AUTOR = {"POST_CREATED": "autor", "POST_DELETED": "autor", "POST_COMMENTED": "autor",
               "POST_LIKED": "quem", "LISTING_CREATED": "vendedor", "LISTING_UPDATED": "vendedor",
               "LISTING_PAUSED": "vendedor", "LISTING_CLOSED": "vendedor"}
FUTURO_TOLERADO = 30.0
# Airdrop de boas-vindas. Fixo aqui pelo mesmo motivo das taxas: é regra da rede.
# tests/test_consenso_regras.py confere que bate com o padrão da API.
AIRDROP_POOL = "CAPS_POOL_AIRDROP"
AIRDROP_VALOR = 5.0
AIRDROP_MOTIVO = "airdrop_welcome"
# Idade da prova (ts da requisição assinada) em relação ao horário do bloco.
# O nó recusa pedido com mais de 5 minutos (auth/requisicao_assinada.JANELA_SEGUNDOS),
# mas isso vale só nele. Aqui vale para a rede: um nó que guardasse um pedido
# assinado não pode escrevê-lo na chain muito depois. Uma hora dá folga para fila
# e rodadas sem quórum; o relógio do usuário pode estar até 5 min adiantado.
PROVA_IDADE_MAXIMA = 3600.0
PROVA_ADIANTADA_MAXIMA = 300.0 + FUTURO_TOLERADO


class BlocoInvalido(Exception):
    pass


@dataclass
class Estado:
    altura: int = 0
    hash: str = ""
    ts: float = 0.0
    saldos: dict = field(default_factory=dict)
    nonces: set = field(default_factory=set)
    eventos: set = field(default_factory=set)
    escrow: dict = field(default_factory=dict)       # order_id -> [eventos]
    escrow_pago: set = field(default_factory=set)
    airdrop: set = field(default_factory=set)          # endereços que já receberam
    airdrop_registrado: set = field(default_factory=set)  # AIRDROP_GRANTED já na chain

    def copia(self) -> "Estado":
        return Estado(self.altura, self.hash, self.ts, dict(self.saldos), set(self.nonces),
                      set(self.eventos), {k: list(v) for k, v in self.escrow.items()}, set(self.escrow_pago),
                      set(self.airdrop), set(self.airdrop_registrado))


def _rota(prova: dict) -> str:
    return str(prova.get("caminho") or "").split("?", 1)[0]


def _tipo(ev: dict) -> str:
    return str(ev.get("type") or (ev.get("meta") or {}).get("type") or "")


class _Bloco:
    """Contexto de um bloco em julgamento: o que já foi usado DENTRO dele."""

    def __init__(self, ts: float):
        self.ts = ts
        self.provas: dict = {}           # (chave, nonce) -> endereço
        self.taxa_usada: set = set()     # (chave, nonce)
        self.tx_usadas: set = set()      # assinaturas de tx
        self.nonces: set = set()


def _autoridade(est: Estado, blc: _Bloco, ev: dict, config: RedeConfig) -> bool:
    """O operador assinou este evento?"""
    return A.conferir_autoridade(ev, config.operador)


def _conferir_prova(est: Estado, blc: _Bloco, prova) -> tuple[Optional[str], str]:
    if not isinstance(prova, dict):
        return None, "evento sem prova de quem pediu"
    chave_nonce = (str(prova.get("chave") or ""), str(prova.get("nonce") or ""))
    if chave_nonce in est.nonces:
        return None, "prova já usada em outro bloco (operação repetida)"
    if chave_nonce in blc.provas:
        return blc.provas[chave_nonce], "ok"
    try:
        idade = float(blc.ts) - float(str(prova.get("ts") or ""))
    except ValueError:
        return None, "prova sem horário"
    if idade > PROVA_IDADE_MAXIMA:
        return None, "prova velha demais para este bloco"
    if -idade > PROVA_ADIANTADA_MAXIMA:
        return None, "prova com horário à frente do bloco"
    endereco, motivo = A.conferir_prova(prova)
    if endereco is None:
        return None, motivo
    blc.provas[chave_nonce] = endereco
    blc.nonces.add(chave_nonce)
    return endereco, "ok"


def _estado_escrow(est: Estado, order_id: str):
    from capsula.marketplace import escrow as E
    return E.compute_state(ledger_root=Path("."), order_id=order_id, eventos=list(est.escrow.get(order_id, [])))


def _justificar_debito(est: Estado, blc: _Bloco, ev: dict, eventos_do_bloco: list, frm: str, micro: int) -> None:
    meta = ev.get("meta") or {}
    tipo = _tipo(ev)
    prova = meta.get("_prova")
    endereco, motivo = _conferir_prova(est, blc, prova)
    if endereco is None:
        raise BlocoInvalido("débito sem autorização do dono: " + motivo)
    if endereco != frm:
        raise BlocoInvalido("débito de um endereço assinado por outro")
    chave_nonce = (prova["chave"], prova["nonce"])

    # 1) taxa exata da rota pedida, uma por pedido
    if tipo == "TOKEN_BURN" and chave_nonce not in blc.taxa_usada:
        fixa = TARIFAS_FIXAS.get(_rota(prova))
        if fixa is not None and micro == A.para_micro(fixa):
            blc.taxa_usada.add(chave_nonce)
            return
        tx = meta.get("_tx")
        if _rota(prova) == "/market/buy" and isinstance(tx, dict):
            preco = int(tx.get("valor") or 0) / A.MICRO
            taxa = round(round(preco * TAXA_MERCADO_PCT, 8) + TAXA_LEDGER, 8)
            if micro == A.para_micro(taxa) and A.conferir_tx(tx, prova)[0]:
                blc.taxa_usada.add(chave_nonce)
                return

    # 2) transação assinada no navegador, com destino e valor iguais
    tx = meta.get("_tx")
    ok, motivo = A.conferir_tx(tx, prova)
    if not ok:
        raise BlocoInvalido("débito sem justificativa (" + motivo + ")")
    if str(tx["de"]) != frm or int(tx["valor"]) != micro:
        raise BlocoInvalido("débito diferente do que o dono assinou")
    if tx["assinatura"] in blc.tx_usadas:
        raise BlocoInvalido("a mesma transação assinada justificando dois débitos")
    if tipo == "TOKEN_BURN":
        if tx["para"] != "-":
            raise BlocoInvalido("queima que o dono não assinou")
    else:
        destino = str(meta.get("to") or "")
        if destino != tx["para"] and not _escrow_da_compra(eventos_do_bloco, destino, frm, tx):
            raise BlocoInvalido("débito para destino diferente do que o dono assinou")
    blc.tx_usadas.add(tx["assinatura"])


def _escrow_da_compra(eventos: list, destino: str, comprador: str, tx: dict) -> bool:
    """Transferência para o escrow de uma compra: o dono assinou o VENDEDOR e o valor."""
    if not destino.startswith("ESCROW_"):
        return False
    for ev in eventos:
        m = ev.get("meta") or {}
        if (_tipo(ev) == "escrow_created" and str(m.get("escrow_address") or "") == destino
                and m.get("comprador") == comprador and m.get("vendedor") == tx["para"]
                and int(m.get("valor") or 0) * A.MICRO == int(tx["valor"])):
            return True
    return False


def _saida_de_escrow(est: Estado, blc: _Bloco, ev: dict, frm: str, micro: int, config: RedeConfig) -> None:
    meta = ev.get("meta") or {}
    if _autoridade(est, blc, ev, config):
        return
    order_id = str(meta.get("order_id") or "")
    from capsula.marketplace import escrow as E
    if not order_id or E.escrow_address_for(order_id) != frm:
        raise BlocoInvalido("saída de escrow sem regra que a autorize")
    st = _estado_escrow(est, order_id)
    if order_id in est.escrow_pago:
        raise BlocoInvalido("escrow já pago")
    if not st.liberado_para or str(meta.get("to") or "") != st.liberado_para or micro != st.valor * A.MICRO:
        raise BlocoInvalido("pagamento do escrow diferente do que o estado da ordem manda")
    est.escrow_pago.add(order_id)


def _saida_de_airdrop(est: Estado, tipo: str, meta: dict, micro: int) -> None:
    """Regra própria da pool de airdrop: vale mesmo com a assinatura do operador."""
    para = str(meta.get("to") or "")
    if tipo != "TOKEN_TRANSFER" or str(meta.get("reason") or "") != AIRDROP_MOTIVO:
        raise BlocoInvalido("saída da pool de airdrop que não é airdrop")
    if micro != A.para_micro(AIRDROP_VALOR):
        raise BlocoInvalido("airdrop com valor diferente de %s CEDU" % AIRDROP_VALOR)
    if not A.eh_endereco_usuario(para):
        raise BlocoInvalido("airdrop para endereço que não é de usuário")
    if para in est.airdrop:
        raise BlocoInvalido("airdrop repetido para o mesmo endereço")
    est.airdrop.add(para)


def _registro_de_airdrop(est: Estado, ev: dict, meta: dict) -> None:
    """AIRDROP_GRANTED só depois da saída da pool para o mesmo endereço (no mesmo bloco ou antes), uma vez."""
    quem = str(ev.get("address") or "")
    if str(meta.get("to") or "") != quem or quem in est.airdrop_registrado:
        raise BlocoInvalido("registro de airdrop repetido ou para outro endereço")
    try:
        valor = A.para_micro(meta.get("amount"))
    except (TypeError, ValueError):
        raise BlocoInvalido("valor inválido")
    if quem not in est.airdrop or valor != A.para_micro(AIRDROP_VALOR):
        raise BlocoInvalido("registro de airdrop sem o airdrop antes dele")
    est.airdrop_registrado.add(quem)


def _acao_de_escrow(est: Estado, blc: _Bloco, ev: dict, config: RedeConfig) -> None:
    from capsula.marketplace import escrow as E
    meta = ev.get("meta") or {}
    tipo = _tipo(ev)
    order_id = str(meta.get("order_id") or "")
    if not order_id:
        raise BlocoInvalido("evento de escrow sem ordem")
    if _autoridade(est, blc, ev, config):
        est.escrow.setdefault(order_id, []).append(ev)
        return
    quem, motivo = _conferir_prova(est, blc, meta.get("_prova"))
    if quem is None:
        raise BlocoInvalido("ação de escrow sem prova: " + motivo)
    st = _estado_escrow(est, order_id)
    ts = float(ev.get("timestamp") or 0)
    if abs(ts - blc.ts) > 3600:
        raise BlocoInvalido("horário do evento de escrow longe do horário do bloco")

    if tipo == "escrow_created":
        if st.existe or quem != meta.get("comprador"):
            raise BlocoInvalido("escrow criado por quem não é o comprador, ou repetido")
    elif tipo == "escrow_shipped":
        if quem != st.vendedor:
            raise BlocoInvalido("envio registrado por quem não é o vendedor")
    elif tipo == "escrow_released":
        if st.estado not in (E.EM_TRANSITO, E.EM_DISPUTA) or not E.conferir_chave(
                str(meta.get("chave") or ""), order_id, st.chave_hash):
            raise BlocoInvalido("liberação sem a chave de entrega correta")
    elif tipo == "escrow_auto_released":
        if not st.pode_liberar_por_prazo(blc.ts):
            raise BlocoInvalido("liberação por prazo antes do prazo")
    elif tipo == "escrow_refunded":
        if not st.pode_reembolsar_por_prazo(blc.ts):
            raise BlocoInvalido("reembolso por prazo antes do prazo")
    elif tipo == "escrow_cancelled":
        if quem not in (st.comprador, st.vendedor) or st.estado != E.AGUARDANDO_ENVIO:
            raise BlocoInvalido("cancelamento por quem não pode cancelar")
    elif tipo == "escrow_disputed":
        if quem not in (st.comprador, st.vendedor):
            raise BlocoInvalido("disputa aberta por quem não é parte")
    elif tipo == "escrow_arbitrated":
        if not st.arbitro or quem != st.arbitro:
            raise BlocoInvalido("arbitragem por quem não é o árbitro")
    est.escrow.setdefault(order_id, []).append(ev)


def aplicar_evento(est: Estado, blc: _Bloco, ev: dict, eventos_do_bloco: list, config: RedeConfig) -> None:
    """Julga e aplica UM evento. Levanta BlocoInvalido com o motivo."""
    if not isinstance(ev, dict):
        raise BlocoInvalido("evento mal formado")
    eid = A.id_evento(ev)
    if eid in est.eventos:
        raise BlocoInvalido("evento repetido")
    meta = ev.get("meta") if isinstance(ev.get("meta"), dict) else {}
    tipo = _tipo(ev)

    if "event_type" in ev and "owner_bid" in ev:          # envelope do filesystem
        dono = str(ev.get("owner_bid") or "")
        if A.eh_endereco_usuario(dono):
            quem, motivo = _conferir_prova(est, blc, ev.get("_prova"))
            if quem != dono:
                raise BlocoInvalido("evento de arquivo sem prova do dono: " + motivo)
        est.eventos.add(eid)
        return

    if tipo == "CONSENSO_CONFIG":
        raise BlocoInvalido("configuração do consenso só no genesis")

    if tipo == "TOKEN_MINT":
        raise BlocoInvalido("moeda criada fora do genesis")

    if tipo in ("TOKEN_TRANSFER", "TOKEN_BURN"):
        try:
            micro = A.para_micro(meta.get("amount"))
        except (TypeError, ValueError):
            raise BlocoInvalido("valor inválido")
        if micro <= 0:
            raise BlocoInvalido("valor precisa ser positivo")
        frm = str(meta.get("from") or "")
        if not frm:
            raise BlocoInvalido("movimentação sem origem")
        if A.eh_endereco_usuario(frm):
            _justificar_debito(est, blc, ev, eventos_do_bloco, frm, micro)
        elif frm.startswith("ESCROW_"):
            _saida_de_escrow(est, blc, ev, frm, micro, config)
        elif frm == AIRDROP_POOL:
            _saida_de_airdrop(est, tipo, meta, micro)
        elif not _autoridade(est, blc, ev, config):
            raise BlocoInvalido(f"saída de {frm} sem assinatura do operador")
        if est.saldos.get(frm, 0) < micro:
            raise BlocoInvalido(f"saldo de {frm} ficaria negativo")
        est.saldos[frm] = est.saldos.get(frm, 0) - micro
        if tipo == "TOKEN_TRANSFER":
            para = str(meta.get("to") or "")
            if not para:
                raise BlocoInvalido("transferência sem destino")
            est.saldos[para] = est.saldos.get(para, 0) + micro
        _acao_do_autor(est, blc, ev, config)
        est.eventos.add(eid)
        return

    if tipo in ESCROW_TIPOS:
        _acao_de_escrow(est, blc, ev, config)
        est.eventos.add(eid)
        return

    if tipo == "AIRDROP_GRANTED":
        _registro_de_airdrop(est, ev, meta)
        est.eventos.add(eid)
        return

    _acao_do_autor(est, blc, ev, config)
    est.eventos.add(eid)


def _acao_do_autor(est: Estado, blc: _Bloco, ev: dict, config: RedeConfig) -> None:
    """Evento com um usuário como autor: precisa da prova dele (ou do operador)."""
    meta = ev.get("meta") if isinstance(ev.get("meta"), dict) else {}
    autor = str(ev.get("address") or "")
    campo = CAMPO_AUTOR.get(_tipo(ev))
    if campo and str(meta.get(campo) or "") != autor:
        raise BlocoInvalido(f"autor do evento ({campo}) diferente do dono")
    if not A.eh_endereco_usuario(autor):
        return
    if _autoridade(est, blc, ev, config):
        return
    quem, motivo = _conferir_prova(est, blc, meta.get("_prova"))
    if quem != autor:
        raise BlocoInvalido("ação em nome de um usuário sem a prova dele: " + motivo)


def aplicar_bloco(est: Estado, bloco: dict, config: RedeConfig, *, agora: Optional[float] = None,
                  conferir_relogio: bool = False) -> Estado:
    """Novo estado depois do bloco. Não altera `est`. Levanta BlocoInvalido."""
    ok, detalhe = validate_block_core(bloco)
    if not ok:
        raise BlocoInvalido("estrutura: " + detalhe)
    if int(bloco["index"]) != est.altura + 1:
        raise BlocoInvalido("altura fora de ordem")
    if str(bloco["prev_hash"]) != (est.hash or "0" * 64):
        raise BlocoInvalido("não encadeia no último bloco")

    novo = est.copia()
    ts = float(bloco["timestamp"])

    if int(bloco["index"]) == 1:
        from capsula.node.genesis import construir_genesis
        if bloco["hash"] != construir_genesis(config)["hash"]:
            raise BlocoInvalido("bloco 1 não é o genesis desta rede")
        for ev in bloco["events"]:
            m = ev.get("meta") or {}
            if _tipo(ev) == "TOKEN_MINT":
                novo.saldos[m["to"]] = novo.saldos.get(m["to"], 0) + A.para_micro(m["amount"])
            novo.eventos.add(A.id_evento(ev))
    else:
        if ts <= est.ts:
            raise BlocoInvalido("horário do bloco não avança")
        if conferir_relogio and ts > (time.time() if agora is None else agora) + FUTURO_TOLERADO:
            raise BlocoInvalido("horário do bloco no futuro")
        blc = _Bloco(ts)
        eventos = list(bloco["events"])
        for i, ev in enumerate(eventos):
            try:
                aplicar_evento(novo, blc, ev, eventos, config)
            except BlocoInvalido as e:
                raise BlocoInvalido(f"evento {i} ({_tipo(ev) or '?'}): {e}")
        novo.nonces |= blc.nonces

    novo.altura, novo.hash, novo.ts = int(bloco["index"]), str(bloco["hash"]), ts
    return novo


def filtrar_pendentes(est: Estado, eventos: list, config: RedeConfig, ts: float) -> tuple[list, list]:
    """Para o propositor: quais eventos pendentes cabem num bloco (em ordem).

    Eventos do mesmo pedido (mesma prova) entram juntos ou não entram: não pode
    sobrar uma transferência sem a taxa, nem uma taxa sem a transferência.
    """
    grupos: dict = {}
    ordem: list = []
    for ev in eventos:
        meta = ev.get("meta") if isinstance(ev.get("meta"), dict) else {}
        p = meta.get("_prova") or ev.get("_prova") or {}
        chave = (p.get("chave"), p.get("nonce")) if p else ("evento", A.id_evento(ev))
        if chave not in grupos:
            grupos[chave] = []
            ordem.append(chave)
        grupos[chave].append(ev)

    aceitos, recusados = [], []
    trabalho = est.copia()
    blc = _Bloco(ts)
    vistos: set = set()
    for chave in ordem:
        # o mesmo grupo pode chegar duas vezes (o meu arquivo e o que um peer
        # repassou de volta): o evento repetido é pulado, não derruba o grupo
        grupo = []
        for ev in grupos[chave]:
            eid = A.id_evento(ev)
            if eid in vistos or eid in trabalho.eventos:
                continue
            vistos.add(eid)
            grupo.append(ev)
        if not grupo:
            continue
        tentativa = trabalho.copia()
        tentativa_blc = copy.deepcopy(blc)
        try:
            for ev in grupo:
                aplicar_evento(tentativa, tentativa_blc, ev, aceitos + grupo, config)
        except BlocoInvalido as e:
            recusados.extend((ev, str(e)) for ev in grupo)
            continue
        trabalho, blc = tentativa, tentativa_blc
        aceitos.extend(grupo)
    return aceitos, recusados


def estado_da_chain(blocks_dir: Path, config: RedeConfig) -> Estado:
    """Recalcula o estado a partir dos blocos já aceitos (confere de novo cada um)."""
    est = Estado()
    i = 1
    while True:
        p = Path(blocks_dir) / f"block_{i:08d}.block"
        if not p.exists():
            break
        bloco = json.loads(p.read_text(encoding="utf-8"))
        est = aplicar_bloco(est, bloco, config)
        i += 1
    return est
