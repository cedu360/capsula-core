from __future__ import annotations

"""capsula.services.registry

Registry oficial por Ledger (fonte de verdade):
- Define "original" como o PRIMEIRO evento DOCUMENT_REGISTERED confirmado em bloco.
- cube_index vira apenas cache reconstruível (performance), nunca autoridade.

Este módulo faz scan do ledger (blocks/*.block) e constrói uma visão por file_hash.
"""

import hashlib
import json
from pathlib import Path
from typing import Any, Optional


def _canonical_json_bytes(obj: Any) -> bytes:
    s = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return s.encode("utf-8")


def event_hash(ev: dict) -> str:
    return hashlib.sha256(_canonical_json_bytes(ev)).hexdigest()


def iter_blocks(blocks_dir: Path):
    for p in sorted(Path(blocks_dir).glob("block_*.block")):
        try:
            b = json.loads(p.read_text(encoding="utf-8"))
            yield p, b
        except Exception:
            continue


def get_file_registry(*, blocks_dir: Path, file_hash: str, limit_copies: int = 5000) -> dict:
    """Retorna visão oficial do registry para um file_hash, derivada do ledger."""

    fh = (file_hash or "").strip().lower()
    if not fh:
        raise ValueError("file_hash obrigatório")

    original: Optional[dict] = None
    copies: list[dict] = []
    registered_events: list[dict] = []

    for _, b in iter_blocks(blocks_dir):
        idx = b.get("index")
        bh = b.get("hash")
        ts = b.get("timestamp")
        for ev in (b.get("events") or []):
            if not isinstance(ev, dict):
                continue
            if str(ev.get("file_hash") or "").lower() != fh:
                continue

            t = ev.get("type") or ev.get("event")
            if t not in ("DOCUMENT_REGISTERED", "DOCUMENT_COPY_CREATED"):
                continue

            eh = event_hash(ev)
            meta = {
                "block_index": idx,
                "block_hash": bh,
                "block_timestamp": ts,
                "event_hash": eh,
            }

            entry = {
                "type": t,
                "fingerprint": ev.get("fingerprint"),
                "address": ev.get("address"),
                "bid": ev.get("bid"),
                "timestamp": ev.get("timestamp"),
                "meta": {**(ev.get("meta") or {}), **meta},
            }
            registered_events.append(entry)

            if t == "DOCUMENT_REGISTERED" and original is None:
                original = entry
            elif t == "DOCUMENT_COPY_CREATED":
                if len(copies) < int(limit_copies):
                    copies.append(entry)

    return {
        "file_hash": fh,
        "original": original,
        "copies": copies,
        "events": registered_events,
        "counts": {
            "registered": len([e for e in registered_events if e["type"] == "DOCUMENT_REGISTERED"]),
            "copies": len(copies),
        },
        "note": "Fonte de verdade: ledger blocks/*.block. cube_index é cache reconstruível.",
    }


def rebuild_cube_cache(*, blocks_dir: Path, cube_index_mod) -> dict:
    """Reconstrói o cube_index (cache) a partir do ledger.

    cube_index_mod deve expor register_original/register_copy.
    """

    # Primeiro passe: originais (primeiro DOCUMENT_REGISTERED por hash)
    seen_original: set[str] = set()
    total_reg = 0
    total_copies = 0

    for _, b in iter_blocks(blocks_dir):
        for ev in (b.get("events") or []):
            if not isinstance(ev, dict):
                continue
            t = ev.get("type") or ev.get("event")
            if t not in ("DOCUMENT_REGISTERED", "DOCUMENT_COPY_CREATED"):
                continue
            fh = str(ev.get("file_hash") or "").strip().lower()
            if not fh:
                continue

            fp = str(ev.get("fingerprint") or "")
            addr = str(ev.get("address") or "")
            bid = int(ev.get("bid") or 0)
            ts = float(ev.get("timestamp") or b.get("timestamp") or 0)

            if t == "DOCUMENT_REGISTERED":
                if fh in seen_original:
                    continue
                cube_index_mod.register_original(file_hash=fh, fingerprint=fp, address=addr, bid=bid, timestamp=ts)
                seen_original.add(fh)
                total_reg += 1
            else:
                cube_index_mod.register_copy(file_hash=fh, fingerprint=fp, address=addr, bid=bid, timestamp=ts)
                total_copies += 1

    return {"ok": True, "registered": total_reg, "copies": total_copies}


def lookup_file_hash(*, ledger_root: Path, file_hash: str) -> dict:
    """Lookup rápido: verifica se file_hash já existe no ledger (blocks) ou no pending (mempool).

    Retorna {exists: bool, source: 'blocks'|'pending'|None, original: dict|None}.
    """
    fh = (file_hash or '').strip().lower()
    if not fh:
        raise ValueError('file_hash obrigatório')

    blocks_dir = Path(ledger_root) / 'blocks'
    pending_dir = Path(ledger_root) / 'pending'

    # 1) Fonte de verdade: blocks
    try:
        r = get_file_registry(blocks_dir=blocks_dir, file_hash=fh, limit_copies=1)
        if r.get('original'):
            return {'exists': True, 'source': 'blocks', 'original': r.get('original')}
    except Exception:
        pass

    # 2) Proteção anti-duplo-original no mesmo lote: pending (mempool)
    try:
        for p in sorted(pending_dir.glob('ev_*.json')):
            try:
                ev = json.loads(p.read_text(encoding='utf-8'))
            except Exception:
                continue
            if not isinstance(ev, dict):
                continue
            if str(ev.get('type') or ev.get('event') or '') != 'DOCUMENT_REGISTERED':
                continue
            if str(ev.get('file_hash') or '').strip().lower() != fh:
                continue
            # Pending pode (ou não) conter fingerprint/bid/address/timestamp dependendo da versão.
            return {
                'exists': True,
                'source': 'pending',
                'original': {
                    'type': 'DOCUMENT_REGISTERED',
                    'file_hash': fh,
                    'fingerprint': ev.get('fingerprint'),
                    'address': ev.get('address'),
                    'bid': ev.get('bid'),
                    'timestamp': ev.get('timestamp'),
                    '_pending_file': p.name,
                }
            }
    except Exception:
        pass

    return {'exists': False, 'source': None, 'original': None}
