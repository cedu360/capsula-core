from __future__ import annotations

"""capsula.services.cube_index

Registro global de conteúdo (filesystem-first, sem DB) com particionamento determinístico
("cubo / 9 reinos").

Objetivo:
- Deduplicação universal por file_hash (sha256 do arquivo original)
- Prova/cadeia de origem: original + cópias

Estrutura em disco (imutável por design — NÃO mudar algoritmo depois):
  ~/.capsula/cube/files/
    reino_1/aa/bb/<file_hash>.json
    ...
    reino_9/...

Onde:
- reino = (int(file_hash[:2],16) % 9) + 1
- aa = file_hash[0:2]
- bb = file_hash[2:4]

Arquivo JSON:
{
  "file_hash": "...",
  "created_at": 123.4,
  "original": {"fingerprint": "...", "address": "...", "bid": 1, "timestamp": 123.4},
  "copies": [ ... ]
}

Notas:
- Este registro é um *índice global* (cache forte). A prova jurídica final deve ser o Ledger.
- Writes são atômicos (tmp + replace) para evitar corrupção.
"""

import json
import time
from pathlib import Path
from typing import Any, Optional

from capsula.node.config import capsula_root


def _capsula_root() -> Path:
    return capsula_root()


def cube_root() -> Path:
    p = _capsula_root() / "cube" / "files"
    p.mkdir(parents=True, exist_ok=True)
    return p


def cube_path_from_hash(file_hash: str) -> Path:
    h = (file_hash or "").strip().lower()
    if len(h) < 4:
        raise ValueError("file_hash inválido")

    reino = (int(h[:2], 16) % 9) + 1
    aa = h[0:2]
    bb = h[2:4]
    return cube_root() / f"reino_{reino}" / aa / bb / f"{h}.json"


def _load(path: Path) -> Optional[dict[str, Any]]:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def get_record(file_hash: str) -> Optional[dict[str, Any]]:
    return _load(cube_path_from_hash(file_hash))


def register_original(*, file_hash: str, fingerprint: str, address: str, bid: int, timestamp: float | None = None) -> dict[str, Any]:
    path = cube_path_from_hash(file_hash)
    now = float(timestamp or time.time())

    cur = _load(path)
    if cur and cur.get("original"):
        # já existe original — não sobrescreve
        return cur

    rec = {
        "file_hash": str(file_hash),
        "created_at": now,
        "original": {
            "fingerprint": str(fingerprint),
            "address": str(address),
            "bid": int(bid),
            "timestamp": now,
        },
        "copies": [],
    }

    _save_atomic(path, rec)
    return rec


def register_copy(*, file_hash: str, fingerprint: str, address: str, bid: int, timestamp: float | None = None) -> dict[str, Any]:
    path = cube_path_from_hash(file_hash)
    now = float(timestamp or time.time())

    cur = _load(path)
    if not cur:
        # se não existe, cria como original (fallback) e adiciona cópia
        cur = register_original(file_hash=file_hash, fingerprint=fingerprint, address=address, bid=bid, timestamp=now)

    cur.setdefault("copies", [])
    cur["copies"].append({
        "fingerprint": str(fingerprint),
        "address": str(address),
        "bid": int(bid),
        "timestamp": now,
    })

    _save_atomic(path, cur)
    return cur
