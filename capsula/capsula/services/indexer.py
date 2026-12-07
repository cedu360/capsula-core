"""capsula.services.indexer

Indexer — cache rebuildável sobre o ledger imutável.

Princípio: ledger = verdade / index = cache.
Nunca consultar o index como fonte primária de dados jurídicos.

Arquivos mantidos em ~/.capsula/index/:
  ownership.json  — {file_hash → {current_owner, original_owner, history}}
  social.json     — {file_hash → {likes, stars, comments_count, comments, reactions_by_wallet}}
  profiles.json   — {address → {name, bio, updated_at}}
  stats.json      — {address → {total_uploads, total_likes_received, total_stars_received, total_sales}}
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Helpers de I/O — atômicos o suficiente para uso local (MVP)
# ---------------------------------------------------------------------------

def _index_dir(ledger_root: Path) -> Path:
    d = Path(ledger_root).parent / "index"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _read_json(path: Path) -> dict:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_ownership(ledger_root: Path) -> dict:
    return _read_json(_index_dir(ledger_root) / "ownership.json")


def _save_ownership(ledger_root: Path, data: dict) -> None:
    _write_json(_index_dir(ledger_root) / "ownership.json", data)


def _load_social(ledger_root: Path) -> dict:
    return _read_json(_index_dir(ledger_root) / "social.json")


def _save_social(ledger_root: Path, data: dict) -> None:
    _write_json(_index_dir(ledger_root) / "social.json", data)


def _load_profiles(ledger_root: Path) -> dict:
    return _read_json(_index_dir(ledger_root) / "profiles.json")


def _save_profiles(ledger_root: Path, data: dict) -> None:
    _write_json(_index_dir(ledger_root) / "profiles.json", data)


def _load_stats(ledger_root: Path) -> dict:
    return _read_json(_index_dir(ledger_root) / "stats.json")


def _save_stats(ledger_root: Path, data: dict) -> None:
    _write_json(_index_dir(ledger_root) / "stats.json", data)


# ---------------------------------------------------------------------------
# Processamento de evento individual — chamado pelo rebuild e pelo update
# ---------------------------------------------------------------------------

def _apply_event(ev: dict, ownership: dict, social: dict, profiles: dict, stats: dict) -> None:
    """Aplica um único evento nos 4 dicts de índice (in-place)."""

    t = str(ev.get("type") or ev.get("event") or "").upper()
    meta = ev.get("meta") or {}
    address = str(ev.get("address") or meta.get("address") or "").strip()
    file_hash = str(ev.get("file_hash") or meta.get("file_hash") or "").strip()
    ts = float(ev.get("timestamp") or 0)

    # -----------------------------------------------------------------------
    if t == "DOCUMENT_REGISTERED":
        if not file_hash:
            return
        owner = str(meta.get("owner") or address).strip()
        if file_hash not in ownership:
            ownership[file_hash] = {
                "current_owner": owner,
                "original_owner": owner,
                "history": [],
            }
        # Stats — total_uploads
        _stats_inc(stats, owner, "total_uploads")

    # -----------------------------------------------------------------------
    elif t == "OWNERSHIP_TRANSFERRED":
        if not file_hash:
            return
        from_addr = str(meta.get("from") or "").strip()
        to_addr = str(meta.get("to") or "").strip()
        if not to_addr:
            return
        entry = ownership.setdefault(file_hash, {
            "current_owner": from_addr,
            "original_owner": from_addr,
            "history": [],
        })
        entry["history"].append({
            "from": from_addr,
            "to": to_addr,
            "via": str(meta.get("via") or ""),
            "tx_id": str(meta.get("tx_id") or ""),
            "timestamp": ts,
        })
        entry["current_owner"] = to_addr

    # -----------------------------------------------------------------------
    elif t in ("MARKET_PURCHASED", "LICENSE_GRANTED"):
        # Conta venda para o seller
        seller = str(meta.get("seller") or meta.get("from") or "").strip()
        if seller:
            _stats_inc(stats, seller, "total_sales")

    # -----------------------------------------------------------------------
    elif t == "REACTION_ADDED":
        if not file_hash:
            return
        reaction_type = str(meta.get("reaction_type") or "like").lower()
        reactor = str(meta.get("reactor") or address).strip()

        s = social.setdefault(file_hash, _empty_social())

        # Idempotência garantida no rebuild via reactions_by_wallet
        rby = s.setdefault("reactions_by_wallet", {})
        already = rby.get(reactor, [])
        if reaction_type in already:
            return  # ignora duplicata

        already.append(reaction_type)
        rby[reactor] = already

        if reaction_type == "like":
            s["likes"] = int(s.get("likes") or 0) + 1
        elif reaction_type == "star":
            s["stars"] = int(s.get("stars") or 0) + 1

        # Stats: total recebidos pelo owner atual
        owner_of = (ownership.get(file_hash) or {}).get("current_owner", "")
        if owner_of:
            if reaction_type == "like":
                _stats_inc(stats, owner_of, "total_likes_received")
            elif reaction_type == "star":
                _stats_inc(stats, owner_of, "total_stars_received")

    # -----------------------------------------------------------------------
    elif t == "COMMENT_ADDED":
        if not file_hash:
            return
        text = str(meta.get("text") or "").strip()
        comment_id = str(meta.get("comment_id") or uuid.uuid4().hex)
        commenter = str(meta.get("commenter") or address).strip()

        s = social.setdefault(file_hash, _empty_social())
        s["comments"].append({
            "comment_id": comment_id,
            "author": commenter,
            "text": text,
            "timestamp": ts,
        })
        s["comments_count"] = len(s["comments"])

    # -----------------------------------------------------------------------
    elif t == "PROFILE_UPDATED":
        name = str(meta.get("name") or "").strip()
        bio = str(meta.get("bio") or "").strip()
        if address:
            profiles[address] = {
                "name": name,
                "bio": bio,
                "updated_at": ts,
            }


def _empty_social() -> dict:
    return {
        "likes": 0,
        "stars": 0,
        "comments_count": 0,
        "comments": [],
        "reactions_by_wallet": {},
    }


def _stats_inc(stats: dict, address: str, field: str, delta: int = 1) -> None:
    if not address:
        return
    s = stats.setdefault(address, {
        "total_uploads": 0,
        "total_likes_received": 0,
        "total_stars_received": 0,
        "total_sales": 0,
    })
    s[field] = int(s.get(field) or 0) + delta


# ---------------------------------------------------------------------------
# Itera blocos + pending
# ---------------------------------------------------------------------------

def _iter_all_events(ledger_root: Path):
    """Yields dicts de eventos: primeiro blocos confirmados, depois pending."""
    blocks_dir = Path(ledger_root) / "blocks"
    if blocks_dir.exists():
        for p in sorted(blocks_dir.glob("block_*.block")) + sorted(blocks_dir.glob("block_*.json")):
            try:
                b = json.loads(p.read_text(encoding="utf-8"))
                for ev in b.get("events") or []:
                    if isinstance(ev, dict):
                        yield ev
            except Exception:
                continue

    pending_dir = Path(ledger_root) / "pending"
    if pending_dir.exists():
        for p in sorted(pending_dir.glob("ev_*.json")):
            try:
                ev = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(ev, dict):
                    yield ev
            except Exception:
                continue


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------

def rebuild_all_indexes(ledger_root: Path) -> dict:
    """Varre todos os blocos + pending e reconstrói os 4 índices do zero."""
    ledger_root = Path(ledger_root)
    ownership: dict = {}
    social: dict = {}
    profiles: dict = {}
    stats: dict = {}

    count = 0
    for ev in _iter_all_events(ledger_root):
        _apply_event(ev, ownership, social, profiles, stats)
        count += 1

    _save_ownership(ledger_root, ownership)
    _save_social(ledger_root, social)
    _save_profiles(ledger_root, profiles)
    _save_stats(ledger_root, stats)

    return {
        "ok": True,
        "events_processed": count,
        "ownership_entries": len(ownership),
        "social_entries": len(social),
        "profile_entries": len(profiles),
        "stats_entries": len(stats),
    }


def update_index_from_event(ledger_root: Path, ev: dict) -> None:
    """Atualiza incrementalmente os índices ao registrar um novo evento."""
    ledger_root = Path(ledger_root)
    try:
        ownership = _load_ownership(ledger_root)
        social = _load_social(ledger_root)
        profiles = _load_profiles(ledger_root)
        stats = _load_stats(ledger_root)

        _apply_event(ev, ownership, social, profiles, stats)

        _save_ownership(ledger_root, ownership)
        _save_social(ledger_root, social)
        _save_profiles(ledger_root, profiles)
        _save_stats(ledger_root, stats)
    except Exception:
        pass  # index é cache — nunca deixa travar a API


def get_current_owner(ledger_root: Path, file_hash: str) -> str | None:
    """Lê ownership.json e retorna current_owner (fast path)."""
    ownership = _load_ownership(ledger_root)
    entry = ownership.get(str(file_hash) or "")
    if entry:
        return entry.get("current_owner")
    return None


def get_ownership_entry(ledger_root: Path, file_hash: str) -> dict | None:
    """Retorna a entry completa de ownership para o file_hash."""
    ownership = _load_ownership(ledger_root)
    return ownership.get(str(file_hash) or "")


def get_social(ledger_root: Path, file_hash: str) -> dict:
    """Retorna social.json para o file_hash."""
    social = _load_social(ledger_root)
    return social.get(str(file_hash) or "") or _empty_social()


def get_profile(ledger_root: Path, address: str) -> dict:
    """Retorna profiles.json para o endereço."""
    profiles = _load_profiles(ledger_root)
    return profiles.get(str(address) or "") or {"name": "", "bio": "", "updated_at": None}


def get_stats(ledger_root: Path, address: str) -> dict:
    """Retorna stats.json para o endereço."""
    stats = _load_stats(ledger_root)
    return stats.get(str(address) or "") or {
        "total_uploads": 0,
        "total_likes_received": 0,
        "total_stars_received": 0,
        "total_sales": 0,
    }


def get_owned_files(ledger_root: Path, address: str) -> list[str]:
    """Retorna lista de file_hashes onde current_owner == address."""
    ownership = _load_ownership(ledger_root)
    return [fh for fh, entry in ownership.items()
            if (entry or {}).get("current_owner") == address]


def check_already_reacted(ledger_root: Path, file_hash: str, address: str, reaction_type: str) -> bool:
    """Verifica se o endereço já reagiu com este tipo neste file_hash."""
    social = _load_social(ledger_root)
    s = social.get(str(file_hash) or "")
    if not s:
        return False
    rby = s.get("reactions_by_wallet") or {}
    already = rby.get(address) or []
    return reaction_type in already
