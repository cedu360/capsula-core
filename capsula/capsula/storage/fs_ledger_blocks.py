from __future__ import annotations

import json
from pathlib import Path


def list_block_files(blocks_dir: Path, limit: int = 20, offset: int = 0) -> list[Path]:
    """Lista arquivos de bloco (.block e legados .json), do mais recente ao mais antigo."""
    d = Path(blocks_dir)
    all_files = sorted(
        list(d.glob("block_*.block")) + list(d.glob("block_*.json")),
        reverse=True,
    )
    return all_files[offset : offset + max(1, limit)]


def count_block_files(blocks_dir: Path) -> int:
    """Conta todos os arquivos de bloco (incluindo legados .json)."""
    d = Path(blocks_dir)
    return len(list(d.glob("block_*.block"))) + len(list(d.glob("block_*.json")))


def load_block(path: str) -> dict:
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise FileNotFoundError("Bloco não encontrado")
    return json.loads(p.read_text(encoding="utf-8"))


def summarize_block(b: dict, *, path: str) -> dict:
    return {
        "index": b.get("index"),
        "hash": b.get("hash"),
        "prev_hash": b.get("prev_hash"),
        "timestamp": b.get("timestamp"),
        "events_count": len(b.get("events") or []),
        "merkle_root": b.get("merkle_root"),
        "path": path,
        "quorum": b.get("quorum"),
    }
