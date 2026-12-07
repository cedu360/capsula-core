from __future__ import annotations

"""capsula.services.token_service

Token ledger (filesystem-first) baseado em eventos do FsEventLedger.

Princípios:
- Sem DB.
- Saldo = soma determinística dos eventos confirmados em blocks/*.block.
- Evento financeiro é a única fonte de verdade (auditável).

Tipos suportados (MVP):
- TOKEN_MINT (to, amount)
- TOKEN_BURN (from, amount)
- TOKEN_TRANSFER (from, to, amount)

Token padrão do sistema (config): CEDUCOIN
"""

from pathlib import Path
from typing import Any
import json


def _iter_blocks(blocks_dir: Path):
    for p in sorted(Path(blocks_dir).glob("block_*.block")):
        try:
            b = json.loads(p.read_text(encoding="utf-8"))
            yield b
        except Exception:
            continue


def _token_of(ev: dict, default_token: str) -> str:
    meta = ev.get("meta") or {}
    t = meta.get("token") or ev.get("token") or default_token
    return str(t).strip().upper()


def get_balances(*, blocks_dir: Path, default_token: str = "CEDUCOIN") -> dict[str, dict[str, float]]:
    """Retorna mapa address -> token -> balance (confirmado)."""

    bal: dict[str, dict[str, float]] = {}

    def add(addr: str, token: str, delta: float):
        if not addr:
            return
        bal.setdefault(addr, {})
        bal[addr][token] = float(bal[addr].get(token, 0.0)) + float(delta)

    for b in _iter_blocks(blocks_dir):
        for ev in (b.get("events") or []):
            if not isinstance(ev, dict):
                continue
            et = ev.get("type") or ev.get("event")
            if et not in ("TOKEN_MINT", "TOKEN_BURN", "TOKEN_TRANSFER"):
                continue

            token = _token_of(ev, default_token)
            meta: dict[str, Any] = ev.get("meta") or {}
            amt = float(meta.get("amount") or ev.get("amount") or 0.0)
            if amt <= 0:
                continue

            if et == "TOKEN_MINT":
                to = str(meta.get("to") or ev.get("to") or "")
                add(to, token, amt)
            elif et == "TOKEN_BURN":
                frm = str(meta.get("from") or ev.get("from") or "")
                add(frm, token, -amt)
            else:
                frm = str(meta.get("from") or ev.get("from") or "")
                to = str(meta.get("to") or ev.get("to") or "")
                add(frm, token, -amt)
                add(to, token, amt)

    return bal


def get_balance(*, blocks_dir: Path, address: str, token: str = "CEDUCOIN") -> float:
    address = str(address or "").strip()
    token = str(token or "CEDUCOIN").strip().upper()
    allb = get_balances(blocks_dir=blocks_dir, default_token=token)
    return float(allb.get(address, {}).get(token, 0.0))
