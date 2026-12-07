"""capsula.services.contract_engine
State machine enterprise para Smart Contracts.

Estados possíveis:
  draft                → criado mas não submetido
  awaiting_signatures  → aguardando assinaturas das partes
  awaiting_funds       → aguardando depósito no escrow
  awaiting_access_grant→ fundos OK, aguarda vendedor conceder acesso (data_sale/license)
  awaiting_confirmation→ acesso concedido, aguarda comprador confirmar
  active               → todas assinaturas OK (NDA, SLA, royalty)
  milestone_pending    → milestone enviado, aguarda aprovação
  executing            → entrega aceita, pagamento em processamento
  disputed             → disputa aberta, aguardando resolução
  completed            → contrato concluído com sucesso
  cancelled            → cancelado (mútuo ou por condição)
  expired              → prazo vencido sem conclusão
  refunded             → arbitrador decidiu reembolso
  failed               → falha terminal (deadline, SLA não cumprida etc.)
  unknown / missing    → dados insuficientes

Templates suportados:
  nda          → NDA (confidencialidade entre partes)
  service      → Prestação de serviço com escrow + milestones
  data_sale    → Venda de acesso a dado (BID) com escrow
  data_license → Licença de dado com prazo de expiração
  sla          → Contrato com SLA e penalidade automática
  royalty      → Distribuição de royalties por revenda
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional


# ---------------------------------------------------------------------------
# Helpers canônicos
# ---------------------------------------------------------------------------

def _canonical_json_bytes(obj: Any) -> bytes:
    s = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return s.encode("utf-8")


def compute_contract_id(payload: dict) -> str:
    """ID determinístico para o payload do contrato."""
    return hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()


def escrow_address_for(contract_id: str) -> str:
    h = hashlib.sha256(str(contract_id).encode()).hexdigest()
    return "ESCROW_" + h[:16]


def now_ts() -> float:
    return float(time.time())


# ---------------------------------------------------------------------------
# Iteradores de ledger
# ---------------------------------------------------------------------------

def _iter_blocks(blocks_dir: Path) -> Iterable[dict]:
    for p in sorted(Path(blocks_dir).glob("block_*.block")):
        try:
            yield json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue


def _iter_pending(pending_dir: Path) -> Iterable[dict]:
    for p in sorted(Path(pending_dir).glob("ev_*.json")):
        try:
            ev = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(ev, dict):
                yield ev
        except Exception:
            continue


def iter_contract_events(*, ledger_root: Path, contract_id: str) -> list[dict]:
    """Carrega todos os eventos de um contrato (blocos + pending), ordenados por timestamp."""
    blocks_dir = Path(ledger_root) / "blocks"
    pending_dir = Path(ledger_root) / "pending"
    out: list[dict] = []

    for b in _iter_blocks(blocks_dir):
        for ev in (b.get("events") or []):
            if not isinstance(ev, dict):
                continue
            meta = ev.get("meta") or {}
            if str(meta.get("contract_id") or "") != str(contract_id):
                continue
            out.append({**ev,
                        "_confirmed": True,
                        "_block": {"index": b.get("index"),
                                   "timestamp": b.get("timestamp"),
                                   "hash": b.get("hash")}})

    for ev in _iter_pending(pending_dir):
        meta = ev.get("meta") or {}
        if str(meta.get("contract_id") or "") != str(contract_id):
            continue
        out.append({**ev, "_confirmed": False})

    out.sort(key=lambda e: float(e.get("timestamp") or 0))
    return out


# ---------------------------------------------------------------------------
# Helpers de extração de estado a partir dos eventos
# ---------------------------------------------------------------------------

def _ev_type(ev: dict) -> str:
    return str(ev.get("type") or ev.get("event") or "")


def _has_event(evts: list[dict], ev_type: str) -> bool:
    return any(_ev_type(e) == ev_type for e in evts)


def _last_event(evts: list[dict], ev_type: str) -> Optional[dict]:
    for e in reversed(evts):
        if _ev_type(e) == ev_type:
            return e
    return None


def _extract_created(evts: list[dict]) -> tuple[str, dict[str, str], dict[str, Any]]:
    for ev in evts:
        if _ev_type(ev) == "CONTRACT_CREATED":
            meta = ev.get("meta") or {}
            template_id = str(meta.get("template_id") or "")
            parties = meta.get("parties") or {}
            params = meta.get("params") or {}
            if not isinstance(parties, dict):
                parties = {}
            if not isinstance(params, dict):
                params = {}
            return template_id, {str(k): str(v) for k, v in parties.items()}, params
    return "", {}, {}


def _signed_roles(evts: list[dict]) -> set[str]:
    roles: set[str] = set()
    for ev in evts:
        if _ev_type(ev) == "CONTRACT_SIGNED":
            r = (ev.get("meta") or {}).get("role")
            if r:
                roles.add(str(r))
    return roles


def _sum_funds_locked(evts: list[dict], escrow_address: str) -> int:
    total = 0
    for ev in evts:
        if _ev_type(ev) != "TOKEN_TRANSFER":
            continue
        meta = ev.get("meta") or {}
        if str(meta.get("token") or "") != "CEDUCOIN":
            continue
        if str(meta.get("to") or "") == str(escrow_address):
            try:
                total += int(meta.get("amount") or 0)
            except Exception:
                pass
    return total


def _sum_royalties_distributed(evts: list[dict]) -> int:
    total = 0
    for ev in evts:
        if _ev_type(ev) != "ROYALTY_DISTRIBUTED":
            continue
        meta = ev.get("meta") or {}
        try:
            total += int(meta.get("amount") or 0)
        except Exception:
            pass
    return total


def _milestones(evts: list[dict]) -> list[dict]:
    """Retorna lista de milestones com status (submitted/approved/rejected)."""
    ms: dict[str, dict] = {}
    for ev in evts:
        t = _ev_type(ev)
        meta = ev.get("meta") or {}
        mid = str(meta.get("milestone_id") or "")
        if not mid:
            continue
        if t == "MILESTONE_SUBMITTED":
            ms[mid] = {
                "milestone_id": mid,
                "description": meta.get("description", ""),
                "amount": meta.get("amount", 0),
                "submitted_at": ev.get("timestamp"),
                "status": "pending",
            }
        elif t == "MILESTONE_APPROVED" and mid in ms:
            ms[mid]["status"] = "approved"
            ms[mid]["approved_at"] = ev.get("timestamp")
            ms[mid]["approved_amount"] = meta.get("amount", 0)
        elif t == "MILESTONE_REJECTED" and mid in ms:
            ms[mid]["status"] = "rejected"
            ms[mid]["rejected_at"] = ev.get("timestamp")
    return list(ms.values())


def _dispute_info(evts: list[dict]) -> Optional[dict]:
    ev = _last_event(evts, "CONTRACT_DISPUTE_FILED")
    if not ev:
        return None
    meta = ev.get("meta") or {}
    info = {
        "filed_by": meta.get("filed_by"),
        "reason": meta.get("reason", ""),
        "arbitrator": meta.get("arbitrator"),
        "filed_at": ev.get("timestamp"),
        "resolved": False,
        "decision": None,
    }
    arb = _last_event(evts, "CONTRACT_ARBITRATED")
    if arb:
        info["resolved"] = True
        info["decision"] = (arb.get("meta") or {}).get("decision")
        info["resolved_at"] = arb.get("timestamp")
    return info


def _cancellation_info(evts: list[dict]) -> Optional[dict]:
    ev = _last_event(evts, "CONTRACT_CANCELLED")
    if not ev:
        return None
    meta = ev.get("meta") or {}
    return {
        "cancelled_by": meta.get("cancelled_by"),
        "reason": meta.get("reason", ""),
        "cancelled_at": ev.get("timestamp"),
    }


def _is_expired(params: dict) -> bool:
    """Verifica se um contrato baseado em prazo está vencido."""
    expiry = params.get("expiry_ts") or params.get("deadline_ts")
    if not expiry:
        return False
    try:
        return float(expiry) < time.time()
    except Exception:
        return False


# ---------------------------------------------------------------------------
# ContractState — estrutura de estado completo
# ---------------------------------------------------------------------------

@dataclass
class ContractState:
    contract_id: str
    template_id: str
    status: str
    parties: dict[str, str]
    params: dict[str, Any]
    escrow_address: Optional[str]
    signed_roles: set[str]
    funds_locked: int
    events: list[dict]
    # novos campos enterprise
    milestones: list[dict] = field(default_factory=list)
    dispute: Optional[dict] = field(default=None)
    cancellation: Optional[dict] = field(default=None)
    royalties_distributed: int = 0
    is_expired: bool = False


# ---------------------------------------------------------------------------
# State machine principal
# ---------------------------------------------------------------------------

def compute_state(*, ledger_root: Path, contract_id: str) -> ContractState:
    evts = iter_contract_events(ledger_root=ledger_root, contract_id=contract_id)
    template_id, parties, params = _extract_created(evts)

    signed       = _signed_roles(evts)
    escrow       = escrow_address_for(contract_id) if template_id in ("service", "data_sale", "data_license", "sla") else None
    funds_locked = _sum_funds_locked(evts, escrow) if escrow else 0
    ms_list      = _milestones(evts)
    dispute      = _dispute_info(evts)
    cancellation = _cancellation_info(evts)
    royalties    = _sum_royalties_distributed(evts)
    expired      = _is_expired(params)

    # ---------------------------------------------------------
    # Estados globais (têm prioridade sobre estados do template)
    # ---------------------------------------------------------
    status = "unknown"

    if not template_id:
        status = "missing"

    elif _has_event(evts, "CONTRACT_COMPLETED"):
        status = "completed"

    elif _has_event(evts, "REFUND_ISSUED") or (
            dispute and dispute.get("resolved") and dispute.get("decision") == "refund"):
        status = "refunded"

    elif _has_event(evts, "CONTRACT_CANCELLED"):
        status = "cancelled"

    elif _has_event(evts, "CONTRACT_FAILED"):
        status = "failed"

    elif dispute and not dispute.get("resolved"):
        status = "disputed"

    elif expired and not _has_event(evts, "CONTRACT_COMPLETED"):
        status = "expired"

    # ---------------------------------------------------------
    # Estados específicos por template
    # ---------------------------------------------------------
    else:
        status = _status_for_template(template_id, evts, params, parties, signed, funds_locked, ms_list)

    return ContractState(
        contract_id=str(contract_id),
        template_id=template_id,
        status=status,
        parties=parties,
        params=params,
        escrow_address=escrow,
        signed_roles=signed,
        funds_locked=funds_locked,
        events=evts,
        milestones=ms_list,
        dispute=dispute,
        cancellation=cancellation,
        royalties_distributed=royalties,
        is_expired=expired,
    )


def _status_for_template(
    template_id: str,
    evts: list[dict],
    params: dict,
    parties: dict,
    signed: set[str],
    funds_locked: int,
    ms_list: list[dict],
) -> str:

    # NDA — requer assinatura de todos
    if template_id == "nda":
        required = {"party_a", "party_b"}
        if required.issubset(signed):
            return "active"
        return "awaiting_signatures"

    # SERVICE — escrow + milestones opcionais
    if template_id == "service":
        required = {"client", "provider"}
        if funds_locked <= 0:
            return "awaiting_funds"
        if not required.issubset(signed):
            return "awaiting_signatures"
        # verifica milestone pendente
        pending_ms = [m for m in ms_list if m["status"] == "pending"]
        if pending_ms:
            return "milestone_pending"
        if _has_event(evts, "DELIVERABLE_ACCEPTED"):
            return "executing"
        return "awaiting_acceptance"

    # DATA_SALE — venda de acesso a dado
    if template_id == "data_sale":
        required = {"seller", "buyer"}
        if not required.issubset(signed):
            return "awaiting_signatures"
        if funds_locked <= 0:
            return "awaiting_funds"
        if not _has_event(evts, "ACCESS_GRANTED"):
            return "awaiting_access_grant"
        if not _has_event(evts, "DELIVERY_CONFIRMED"):
            return "awaiting_confirmation"
        return "executing"  # será promovido a completed pelo endpoint

    # DATA_LICENSE — licença com prazo
    if template_id == "data_license":
        required = {"licensor", "licensee"}
        if not required.issubset(signed):
            return "awaiting_signatures"
        if funds_locked <= 0:
            return "awaiting_funds"
        if not _has_event(evts, "LICENSE_GRANTED"):
            return "awaiting_access_grant"
        # licença ativa — verificar expiração é feito no nível global
        return "active"

    # SLA — serviço com acordo de nível de serviço
    if template_id == "sla":
        required = {"client", "provider"}
        if not required.issubset(signed):
            return "awaiting_signatures"
        if funds_locked <= 0:
            return "awaiting_funds"
        if _has_event(evts, "SLA_BREACH_RECORDED"):
            return "failed"
        if _has_event(evts, "DELIVERABLE_ACCEPTED"):
            return "executing"
        return "active"

    # ROYALTY — distribuição perpétua de royalties
    if template_id == "royalty":
        required = {"creator", "distributor"}
        if not required.issubset(signed):
            return "awaiting_signatures"
        return "active"  # perpetuo — royalties fluem indefinidamente

    return "draft"


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------

def load_templates(templates_dir: Path) -> list[dict]:
    out = []
    for p in sorted(Path(templates_dir).glob("*.json")):
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(j, dict):
                j["_path"] = str(p)
                out.append(j)
        except Exception:
            continue
    return out
