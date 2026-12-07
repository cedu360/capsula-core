from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def hash_block_core(block_core: dict) -> str:
    return hashlib.sha256(canonical_json_bytes(block_core)).hexdigest()


def merkle_root(event_lines: list[bytes]) -> str | None:
    if not event_lines:
        return None

    layer = [hashlib.sha256(line).hexdigest() for line in event_lines]
    while len(layer) > 1:
        if len(layer) % 2 == 1:
            layer.append(layer[-1])
        layer = [
            hashlib.sha256((layer[i] + layer[i + 1]).encode("utf-8")).hexdigest()
            for i in range(0, len(layer), 2)
        ]
    return layer[0]


def validate_block_core(block: dict) -> tuple[bool, str]:
    required = ["index", "prev_hash", "timestamp", "events", "merkle_root", "hash"]
    for k in required:
        if k not in block:
            return False, f"missing field: {k}"

    if not isinstance(block.get("events"), list):
        return False, "events must be a list"

    # Recalcula merkle_root e hash
    try:
        # canonical de cada evento (JSON) como bytes
        lines = [canonical_json_bytes(ev) for ev in (block.get("events") or [])]
        mr = merkle_root(lines)
        if mr != block.get("merkle_root"):
            return False, "invalid merkle_root"

        core = {
            "index": int(block["index"]),
            "prev_hash": str(block["prev_hash"]),
            "timestamp": float(block["timestamp"]),
            "events": block["events"],
            "merkle_root": block["merkle_root"],
        }
        h = hash_block_core(core)
        if h != block.get("hash"):
            return False, "invalid block hash"
    except Exception as e:
        return False, f"exception validating core: {e}"

    return True, "ok"
