from __future__ import annotations

"""capsula.services.marketplace

Marketplace MVP (somente PUBLIC):
- Estado derivado do Ledger (fonte de verdade)
- Eventos: MARKET_LISTED, MARKET_UNLISTED

Sem DB. Sem pagamentos. Apenas listagem e prova.

Observação:
- Listagens são derivadas do ledger (blocks/*.block). Não existe estado fora do ledger.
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


def get_active_listings(*, blocks_dir: Path, limit: int = 100) -> list[dict[str, Any]]:
    """Varre o ledger e retorna listings ativos (último estado por (fingerprint,bid))."""

    state: dict[str, dict[str, Any] | None] = {}

    for b in _iter_blocks(blocks_dir):
        bidx = b.get("index")
        bh = b.get("hash")
        for ev in (b.get("events") or []):
            if not isinstance(ev, dict):
                continue
            t = ev.get("type") or ev.get("event")
            if t not in ("MARKET_LISTED", "MARKET_UNLISTED"):
                continue

            fp = str(ev.get("fingerprint") or "").strip()
            bid = int(ev.get("bid") or 0)
            if not fp or bid <= 0:
                continue

            key = f"{fp}:{bid}"

            if t == "MARKET_UNLISTED":
                state[key] = None
                continue

            meta = ev.get("meta") or {}
            try:
                listing = {
                    "fingerprint": fp,
                    "bid": bid,
                    "file_hash": str(ev.get("file_hash") or meta.get("file_hash") or ""),
                    "filename": str(meta.get("filename") or ""),
                    "owner": str(meta.get("owner") or ""),
                    "price": float(meta.get("price") or 0),
                    "currency": str(meta.get("currency") or "CEDUCOIN"),
                    "license": str(meta.get("license") or "view"),
                    "listed_at": float(ev.get("timestamp") or 0),
                    "_block": {"index": bidx, "hash": bh},
                }
                state[key] = listing
            except Exception:
                continue

    listings = [v for v in state.values() if v]
    listings.sort(key=lambda x: float(x.get("listed_at") or 0), reverse=True)
    return listings[: int(limit)]


def get_listing_state(*, blocks_dir: Path, fingerprint: str, bid: int) -> dict[str, Any] | None:
    """Retorna o estado atual da listagem (ou None se não listado)."""

    fp = str(fingerprint or "").strip()
    bid = int(bid)
    if not fp or bid <= 0:
        return None

    key = f"{fp}:{bid}"
    state: dict[str, Any] | None = None

    for b in _iter_blocks(blocks_dir):
        bidx = b.get("index")
        bh = b.get("hash")
        for ev in (b.get("events") or []):
            if not isinstance(ev, dict):
                continue
            t = ev.get("type") or ev.get("event")
            if t not in ("MARKET_LISTED", "MARKET_UNLISTED"):
                continue
            if str(ev.get("fingerprint") or "").strip() != fp:
                continue
            if int(ev.get("bid") or 0) != bid:
                continue

            if t == "MARKET_UNLISTED":
                state = None
                continue

            meta = ev.get("meta") or {}
            state = {
                "fingerprint": fp,
                "bid": bid,
                "file_hash": str(ev.get("file_hash") or meta.get("file_hash") or ""),
                "filename": str(meta.get("filename") or ""),
                "owner": str(meta.get("owner") or ""),
                "price": float(meta.get("price") or 0),
                "currency": str(meta.get("currency") or "CEDUCOIN"),
                "license": str(meta.get("license") or "view"),
                "listed_at": float(ev.get("timestamp") or 0),
                "_block": {"index": bidx, "hash": bh},
            }

    return state
