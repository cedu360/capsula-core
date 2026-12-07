from __future__ import annotations

"""capsula.services.shard_net

Helpers de rede para shards (modelo 1: nodes voluntários).

- peers: lista de bases http(s)://host:port
- endpoints esperados no peer:
    POST /shard/store
    GET  /shard/has/{hash}
    GET  /shard/fetch/{hash}

Este módulo é best-effort: falhas de rede não derrubam upload/materialize por padrão.
"""

import base64
import hashlib
from typing import Any

import httpx


def sha256_hex(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def store_shard(*, peer: str, shard_hash: str, payload: bytes, meta: dict[str, Any]) -> bool:
    try:
        # sanity: hash precisa bater
        if sha256_hex(payload) != shard_hash:
            return False

        body = {
            'shard_hash': shard_hash,
            'data_b64': base64.b64encode(payload).decode('ascii'),
            'meta': meta,
        }
        r = httpx.post(peer.rstrip('/') + '/shard/store', json=body, timeout=10.0)
        return r.status_code == 200
    except Exception:
        return False


def fetch_shard(*, peer: str, shard_hash: str) -> bytes | None:
    try:
        r = httpx.get(peer.rstrip('/') + f'/shard/fetch/{shard_hash}', timeout=10.0)
        if r.status_code != 200:
            return None
        data = r.content
        if sha256_hex(data) != shard_hash:
            return None
        return data
    except Exception:
        return None
