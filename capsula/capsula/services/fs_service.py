from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


INDEX_FILENAME = "_index.json"


def _now() -> float:
    return time.time()


def normalize_path(p: str) -> str:
    p = (p or "/").strip()
    if not p.startswith("/"):
        p = "/" + p
    # remove // e trailing / (exceto raiz)
    while "//" in p:
        p = p.replace("//", "/")
    if p != "/" and p.endswith("/"):
        p = p[:-1]
    return p or "/"


def join_path(folder: str, name: str) -> str:
    folder = normalize_path(folder)
    name = (name or "").strip().strip("/")
    if folder == "/":
        return "/" + name
    return folder + "/" + name


def parent_paths(file_path: str) -> list[str]:
    """Retorna todos os pais (inclui /) para um path de arquivo."""
    file_path = normalize_path(file_path)
    parts = [x for x in file_path.split("/") if x]
    out = ["/"]
    cur = ""
    for part in parts[:-1]:
        cur = cur + "/" + part
        out.append(cur)
    # dedup preservando ordem
    seen = set()
    res = []
    for x in out:
        if x not in seen:
            seen.add(x)
            res.append(x)
    return res


def wallet_dir(shards_base: Path, fingerprint: str) -> Path:
    return Path(shards_base) / f"wallet_{fingerprint}"


def index_path(shards_base: Path, fingerprint: str) -> Path:
    return wallet_dir(shards_base, fingerprint) / INDEX_FILENAME


def _load_index(path: Path) -> dict:
    if not path.exists():
        return {"version": 1, "files": [], "folders": ["/"]}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        # se corromper, não derruba: recria mínimo
        return {"version": 1, "files": [], "folders": ["/"]}


def _save_index(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _ensure_folder(idx: dict, folder: str) -> None:
    folder = normalize_path(folder)
    idx.setdefault("folders", [])
    if folder not in idx["folders"]:
        idx["folders"].append(folder)


def list_path(*, shards_base: Path, fingerprint: str, path: str = "/") -> dict:
    path = normalize_path(path)
    idxp = index_path(shards_base, fingerprint)
    idx = _load_index(idxp)

    folders: set[str] = set()
    files: list[dict[str, Any]] = []

    # Pastas explícitas
    for f in idx.get("folders", []) or []:
        f = normalize_path(str(f))
        if f == path:
            continue
        if not f.startswith(path.rstrip("/") + ("" if path == "/" else "/") ) and path != "/":
            continue
        if path == "/":
            rel = f[1:]
        else:
            rel = f[len(path):].lstrip("/")
        if not rel:
            continue
        head = rel.split("/")[0]
        folders.add(head)

    # Arquivos
    for it in idx.get("files", []) or []:
        try:
            p = normalize_path(str(it.get("path", "")))
            if path == "/":
                rel = p[1:]
            else:
                if not p.startswith(path.rstrip("/") + "/"):
                    continue
                rel = p[len(path):].lstrip("/")
            if not rel:
                continue
            if "/" in rel:
                folders.add(rel.split("/")[0])
            else:
                files.append(it)
        except Exception:
            continue

    # Ordena: pastas A-Z, arquivos por updated_at desc (fallback created_at)
    files.sort(key=lambda x: float(x.get("updated_at") or x.get("created_at") or 0), reverse=True)

    return {
        "path": path,
        "folders": sorted(list(folders)),
        "files": files,
    }


def mkdir(*, shards_base: Path, fingerprint: str, path: str) -> dict:
    path = normalize_path(path)
    idxp = index_path(shards_base, fingerprint)
    idx = _load_index(idxp)
    for p in parent_paths(path + "/x")[:-1]:
        _ensure_folder(idx, p)
    _ensure_folder(idx, path)
    _save_index(idxp, idx)
    return {"ok": True, "path": path}


def register_upload(
    *,
    shards_base: Path,
    fingerprint: str,
    path: str,
    bid: int,
    file_hash: str,
    size: int,
) -> dict:
    path = normalize_path(path)
    idxp = index_path(shards_base, fingerprint)
    idx = _load_index(idxp)

    # garante pais
    for p in parent_paths(path):
        _ensure_folder(idx, p)

    now = _now()
    item = {
        "path": path,
        "bid": int(bid),
        "file_hash": str(file_hash),
        "size": int(size),
        "created_at": now,
        "updated_at": now,
        "tags": [],
    }

    # se já existe, atualiza
    files = idx.setdefault("files", [])
    for f in files:
        if normalize_path(str(f.get("path", ""))) == path:
            f.update(item)
            _save_index(idxp, idx)
            return {"ok": True, "path": path, "updated": True}

    files.append(item)
    _save_index(idxp, idx)
    return {"ok": True, "path": path, "updated": False}


def rename(*, shards_base: Path, fingerprint: str, old_path: str, new_path: str) -> dict:
    old_path = normalize_path(old_path)
    new_path = normalize_path(new_path)

    idxp = index_path(shards_base, fingerprint)
    idx = _load_index(idxp)
    files = idx.get("files", []) or []

    for f in files:
        if normalize_path(str(f.get("path", ""))) == old_path:
            f["path"] = new_path
            f["updated_at"] = _now()
            for p in parent_paths(new_path):
                _ensure_folder(idx, p)
            _save_index(idxp, idx)
            return {"ok": True, "old_path": old_path, "new_path": new_path}

    raise ValueError("arquivo não encontrado")


def move(*, shards_base: Path, fingerprint: str, src_path: str, dst_folder: str) -> dict:
    src_path = normalize_path(src_path)
    dst_folder = normalize_path(dst_folder)
    name = src_path.split("/")[-1]
    new_path = join_path(dst_folder, name)
    return rename(shards_base=shards_base, fingerprint=fingerprint, old_path=src_path, new_path=new_path)
