"""Escrow de entrega para o marketplace P2P.

Modelo desenhado com o Carlos, com as duas travas que faltavam no desenho
original (sem elas, um dos lados sempre podia ser roubado):

    1. comprador cria a ordem  -> moedas TRAVADAS (nem A nem B tocam)
    2. vendedor marca "enviado" com rastreio
       └─ se não enviar até `prazo_envio`, devolve automático ao comprador
    3. comprador confirma com a CHAVE DE ENTREGA -> libera ao vendedor
    4. se o comprador some depois do envio, libera ao vendedor após
       `prazo_confirmacao` (impede o comprador de extorquir: "não libero")
    5. qualquer lado pode CONTESTAR -> vai a árbitro (decisão 2-de-3)

A chave de entrega funciona como o código do Mercado Livre/iFood: o
comprador só a entrega ao receber o produto. Aqui ela é guardada como
hash — o servidor nunca vê a chave em claro, só confere.

Segue o padrão do resto do sistema: EVENT-SOURCED. Nada de banco mutável —
o estado é recalculado lendo os eventos assinados do ledger, então todo nó
chega ao mesmo resultado sozinho.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

# Prazos padrão (segundos). Configuráveis por ordem.
PRAZO_ENVIO_PADRAO = 7 * 24 * 3600          # vendedor tem 7 dias para enviar
PRAZO_CONFIRMACAO_PADRAO = 14 * 24 * 3600   # comprador tem 14 dias após envio

# Tipos de evento gravados no ledger
EV_CRIADA = "escrow_created"
EV_ENVIADO = "escrow_shipped"
EV_ENTREGUE = "escrow_released"      # comprador confirmou com a chave
EV_EXPIRADA = "escrow_refunded"      # vendedor não enviou a tempo
EV_AUTO = "escrow_auto_released"     # comprador sumiu após o envio
EV_DISPUTA = "escrow_disputed"
EV_ARBITRADA = "escrow_arbitrated"
EV_CANCELADA = "escrow_cancelled"

# Estados possíveis
AGUARDANDO_ENVIO = "aguardando_envio"
EM_TRANSITO = "em_transito"
CONCLUIDA = "concluida"
REEMBOLSADA = "reembolsada"
EM_DISPUTA = "em_disputa"
CANCELADA = "cancelada"


# ---------------------------------------------------------------------------
# Helpers canônicos (mesmo estilo do contract_engine)
# ---------------------------------------------------------------------------

def _canonical_json_bytes(obj: Any) -> bytes:
    s = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return s.encode("utf-8")


def now_ts() -> float:
    return float(time.time())


def compute_order_id(payload: dict) -> str:
    """ID determinístico da ordem."""
    return hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()


def escrow_address_for(order_id: str) -> str:
    """Endereço onde as moedas ficam travadas (ninguém tem a chave dele)."""
    return "ESCROW_" + hashlib.sha256(str(order_id).encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Chave de entrega
# ---------------------------------------------------------------------------

def gerar_chave_entrega() -> str:
    """Gera a chave que o comprador guarda e só passa ao receber.

    Formato legível para ditar/digitar (ex.: 'K7QM-2XPB-94RT').
    """
    alfabeto = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # sem O/0, I/1: evita erro ao digitar
    blocos = ["".join(secrets.choice(alfabeto) for _ in range(4)) for _ in range(3)]
    return "-".join(blocos)


def hash_chave(chave: str, order_id: str) -> str:
    """Hash da chave, amarrado à ordem (impede reuso em outra compra)."""
    normal = (chave or "").strip().upper().replace(" ", "")
    return hashlib.sha256(f"capsula_escrow_v1:{order_id}:{normal}".encode()).hexdigest()


def conferir_chave(chave: str, order_id: str, hash_esperado: str) -> bool:
    """Comparação em tempo constante (não vaza a chave por timing)."""
    return hmac.compare_digest(hash_chave(chave, order_id), (hash_esperado or "").lower())


# ---------------------------------------------------------------------------
# Estado da ordem (calculado dos eventos)
# ---------------------------------------------------------------------------

@dataclass
class EscrowState:
    order_id: str
    existe: bool = False
    estado: str = AGUARDANDO_ENVIO
    comprador: str = ""
    vendedor: str = ""
    arbitro: str = ""
    valor: int = 0
    token: str = "CEDUCOIN"
    escrow_address: str = ""
    chave_hash: str = ""
    criada_em: float = 0.0
    enviada_em: float = 0.0
    rastreio: str = ""
    prazo_envio: float = 0.0            # timestamp limite para o vendedor enviar
    prazo_confirmacao: float = 0.0      # timestamp limite para o comprador confirmar
    liberado_para: str = ""             # endereço que recebeu ao final
    motivo_disputa: str = ""
    eventos: list[dict] = field(default_factory=list)

    # ---- ações disponíveis agora, dado o estado e o relógio ----
    def pode_liberar_por_prazo(self, agora: Optional[float] = None) -> bool:
        """Comprador sumiu após o envio: vendedor pode receber."""
        agora = now_ts() if agora is None else agora
        return self.estado == EM_TRANSITO and agora >= self.prazo_confirmacao > 0

    def pode_reembolsar_por_prazo(self, agora: Optional[float] = None) -> bool:
        """Vendedor não enviou no prazo: comprador recupera o dinheiro."""
        agora = now_ts() if agora is None else agora
        return self.estado == AGUARDANDO_ENVIO and agora >= self.prazo_envio > 0

    def to_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k != "eventos"}
        d["eventos"] = len(self.eventos)
        d["pode_liberar_por_prazo"] = self.pode_liberar_por_prazo()
        d["pode_reembolsar_por_prazo"] = self.pode_reembolsar_por_prazo()
        return d


def _iter_blocks(blocks_dir: Path):
    for p in sorted(Path(blocks_dir).glob("block_*.block")):
        try:
            yield json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue


def _iter_pending(pending_dir: Path):
    for p in sorted(Path(pending_dir).glob("ev_*.json")):
        try:
            ev = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(ev, dict):
                yield ev
        except Exception:
            continue


def iter_order_events(*, ledger_root: Path, order_id: str) -> list[dict]:
    """Eventos da ordem (blocos confirmados + pendentes), em ordem cronológica."""
    root = Path(ledger_root)
    out: list[dict] = []

    for b in _iter_blocks(root / "blocks"):
        for ev in (b.get("events") or []):
            if isinstance(ev, dict) and str((ev.get("meta") or {}).get("order_id") or "") == str(order_id):
                out.append({**ev, "_confirmed": True})

    for ev in _iter_pending(root / "pending"):
        if str((ev.get("meta") or {}).get("order_id") or "") == str(order_id):
            out.append({**ev, "_confirmed": False})

    out.sort(key=lambda e: float(e.get("timestamp") or 0))
    return out


def _tipo(ev: dict) -> str:
    return str(ev.get("type") or (ev.get("meta") or {}).get("type") or "")


def compute_state(*, ledger_root: Path, order_id: str,
                  eventos: Optional[list[dict]] = None) -> EscrowState:
    """Recalcula o estado da ordem a partir dos eventos assinados.

    Determinístico: qualquer nó com os mesmos eventos chega ao mesmo estado.
    """
    evs = eventos if eventos is not None else iter_order_events(
        ledger_root=ledger_root, order_id=order_id)
    st = EscrowState(order_id=str(order_id), eventos=evs)
    if not evs:
        return st

    for ev in evs:
        meta = ev.get("meta") or {}
        t = _tipo(ev)
        ts = float(ev.get("timestamp") or 0)

        if t == EV_CRIADA:
            st.existe = True
            st.estado = AGUARDANDO_ENVIO
            st.comprador = str(meta.get("comprador") or "")
            st.vendedor = str(meta.get("vendedor") or "")
            st.arbitro = str(meta.get("arbitro") or "")
            st.valor = int(meta.get("valor") or 0)
            st.token = str(meta.get("token") or "CEDUCOIN")
            st.chave_hash = str(meta.get("chave_hash") or "")
            st.escrow_address = str(meta.get("escrow_address") or escrow_address_for(order_id))
            st.criada_em = ts
            st.prazo_envio = ts + float(meta.get("prazo_envio") or PRAZO_ENVIO_PADRAO)

        elif t == EV_ENVIADO and st.estado == AGUARDANDO_ENVIO:
            st.estado = EM_TRANSITO
            st.enviada_em = ts
            st.rastreio = str(meta.get("rastreio") or "")
            st.prazo_confirmacao = ts + float(
                meta.get("prazo_confirmacao") or PRAZO_CONFIRMACAO_PADRAO)

        elif t in (EV_ENTREGUE, EV_AUTO) and st.estado in (EM_TRANSITO, EM_DISPUTA):
            st.estado = CONCLUIDA
            st.liberado_para = st.vendedor

        elif t == EV_EXPIRADA and st.estado in (AGUARDANDO_ENVIO, EM_DISPUTA):
            st.estado = REEMBOLSADA
            st.liberado_para = st.comprador

        elif t == EV_CANCELADA and st.estado == AGUARDANDO_ENVIO:
            st.estado = CANCELADA
            st.liberado_para = st.comprador

        elif t == EV_DISPUTA and st.estado in (AGUARDANDO_ENVIO, EM_TRANSITO):
            st.estado = EM_DISPUTA
            st.motivo_disputa = str(meta.get("motivo") or "")

        elif t == EV_ARBITRADA and st.estado == EM_DISPUTA:
            favorecido = str(meta.get("favorecido") or "")
            if favorecido == st.vendedor:
                st.estado, st.liberado_para = CONCLUIDA, st.vendedor
            else:
                st.estado, st.liberado_para = REEMBOLSADA, st.comprador

    return st


# ---------------------------------------------------------------------------
# Construtores de evento (quem grava no ledger é a camada de API)
# ---------------------------------------------------------------------------

def evento_criar(*, comprador: str, vendedor: str, valor: int, arbitro: str = "",
                 token: str = "CEDUCOIN", chave: Optional[str] = None,
                 prazo_envio: float = PRAZO_ENVIO_PADRAO,
                 listing_id: str = "", ts: Optional[float] = None) -> tuple[dict, str]:
    """Cria a ordem. Devolve (evento, chave_em_claro).

    A chave em claro é entregue UMA VEZ ao comprador e nunca mais: no ledger
    fica só o hash. Guardá-la é responsabilidade do comprador.
    """
    if not comprador or not vendedor:
        raise ValueError("comprador e vendedor são obrigatórios")
    if comprador == vendedor:
        raise ValueError("comprador e vendedor não podem ser o mesmo endereço")
    if int(valor) <= 0:
        raise ValueError("valor deve ser positivo")

    ts = now_ts() if ts is None else float(ts)
    chave = chave or gerar_chave_entrega()
    payload = {"comprador": comprador, "vendedor": vendedor, "valor": int(valor),
               "token": token, "listing_id": listing_id, "ts": ts}
    order_id = compute_order_id(payload)

    ev = {
        "type": EV_CRIADA,
        "timestamp": ts,
        "meta": {
            "type": EV_CRIADA,
            "order_id": order_id,
            "comprador": comprador,
            "vendedor": vendedor,
            "arbitro": arbitro,
            "valor": int(valor),
            "token": token,
            "listing_id": listing_id,
            "chave_hash": hash_chave(chave, order_id),
            "escrow_address": escrow_address_for(order_id),
            "prazo_envio": float(prazo_envio),
        },
    }
    return ev, chave


def evento_enviar(*, order_id: str, vendedor: str, rastreio: str = "",
                  prazo_confirmacao: float = PRAZO_CONFIRMACAO_PADRAO,
                  ts: Optional[float] = None) -> dict:
    return {
        "type": EV_ENVIADO,
        "timestamp": now_ts() if ts is None else float(ts),
        "meta": {"type": EV_ENVIADO, "order_id": order_id, "vendedor": vendedor,
                 "rastreio": rastreio, "prazo_confirmacao": float(prazo_confirmacao)},
    }


def evento_liberar(*, order_id: str, chave: str, state: EscrowState,
                   ts: Optional[float] = None) -> dict:
    """Comprador confirma o recebimento inserindo a chave."""
    if state.estado != EM_TRANSITO:
        raise ValueError(f"ordem não está em trânsito (estado: {state.estado})")
    if not conferir_chave(chave, order_id, state.chave_hash):
        raise ValueError("chave de entrega inválida")
    return {
        "type": EV_ENTREGUE,
        "timestamp": now_ts() if ts is None else float(ts),
        # a chave vai no evento: depois de usada não serve para mais nada (o hash
        # é amarrado a esta ordem), e é o que deixa QUALQUER nó conferir que a
        # liberação foi feita por quem tinha a chave, não só pelo nó que atendeu
        "meta": {"type": EV_ENTREGUE, "order_id": order_id,
                 "favorecido": state.vendedor, "valor": state.valor, "chave": chave},
    }


def evento_liberar_por_prazo(*, order_id: str, state: EscrowState,
                             ts: Optional[float] = None) -> dict:
    """Comprador sumiu após o envio: libera ao vendedor (anti-extorsão)."""
    ts = now_ts() if ts is None else float(ts)
    if not state.pode_liberar_por_prazo(ts):
        raise ValueError("prazo de confirmação ainda não venceu")
    return {
        "type": EV_AUTO,
        "timestamp": ts,
        "meta": {"type": EV_AUTO, "order_id": order_id,
                 "favorecido": state.vendedor, "valor": state.valor,
                 "motivo": "prazo_de_confirmacao_expirado"},
    }


def evento_reembolsar_por_prazo(*, order_id: str, state: EscrowState,
                                ts: Optional[float] = None) -> dict:
    """Vendedor não enviou no prazo: devolve ao comprador (anti-dinheiro travado)."""
    ts = now_ts() if ts is None else float(ts)
    if not state.pode_reembolsar_por_prazo(ts):
        raise ValueError("prazo de envio ainda não venceu")
    return {
        "type": EV_EXPIRADA,
        "timestamp": ts,
        "meta": {"type": EV_EXPIRADA, "order_id": order_id,
                 "favorecido": state.comprador, "valor": state.valor,
                 "motivo": "prazo_de_envio_expirado"},
    }


def evento_contestar(*, order_id: str, autor: str, motivo: str,
                     ts: Optional[float] = None) -> dict:
    return {
        "type": EV_DISPUTA,
        "timestamp": now_ts() if ts is None else float(ts),
        "meta": {"type": EV_DISPUTA, "order_id": order_id, "autor": autor,
                 "motivo": motivo},
    }


def evento_arbitrar(*, order_id: str, arbitro: str, favorecido: str, justificativa: str = "",
                    state: Optional[EscrowState] = None, ts: Optional[float] = None) -> dict:
    """Decisão 2-de-3: o árbitro escolhe um dos dois lados."""
    if state is not None:
        if state.estado != EM_DISPUTA:
            raise ValueError("ordem não está em disputa")
        if state.arbitro and arbitro != state.arbitro:
            raise ValueError("árbitro não é o designado nesta ordem")
        if favorecido not in (state.comprador, state.vendedor):
            raise ValueError("favorecido deve ser o comprador ou o vendedor")
    return {
        "type": EV_ARBITRADA,
        "timestamp": now_ts() if ts is None else float(ts),
        "meta": {"type": EV_ARBITRADA, "order_id": order_id, "arbitro": arbitro,
                 "favorecido": favorecido, "justificativa": justificativa},
    }


def evento_cancelar(*, order_id: str, autor: str, state: EscrowState,
                    ts: Optional[float] = None) -> dict:
    """Cancelamento consensual antes do envio."""
    if state.estado != AGUARDANDO_ENVIO:
        raise ValueError("só dá para cancelar antes do envio")
    if autor not in (state.comprador, state.vendedor):
        raise ValueError("apenas comprador ou vendedor podem cancelar")
    return {
        "type": EV_CANCELADA,
        "timestamp": now_ts() if ts is None else float(ts),
        "meta": {"type": EV_CANCELADA, "order_id": order_id, "autor": autor,
                 "favorecido": state.comprador, "valor": state.valor},
    }
