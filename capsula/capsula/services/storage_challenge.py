"""capsula.services.storage_challenge

Challenge byte-range para Proof-of-Storage.
A API desafia o node a provar que possui o shard lendo um trecho aleatório dele.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import threading
import time
import uuid
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional

from capsula.node.config import capsula_root


BASE_DIR = capsula_root()
CHALLENGES_FILE = BASE_DIR / "challenges.json"
CHALLENGE_TTL_S = 300  # 5 minutos para responder ao challenge


@dataclass
class StorageChallenge:
    challenge_id: str       # uuid4
    node_id: str
    shard_hash: str         # qual shard deve ser provado
    offset: int             # posição aleatória dentro do shard
    length: int             # bytes a provar (padrão 64)
    expected_hash: str      # sha256(shard[offset:offset+length]) calculado pela API
    issued_at: float
    expires_at: float       # issued_at + CHALLENGE_TTL_S
    status: str             # "pending" | "passed" | "failed" | "expired"
    responded_at: Optional[float] = None


def _to_dict(c: StorageChallenge) -> dict:
    return asdict(c)


def _from_dict(d: dict) -> StorageChallenge:
    return StorageChallenge(**d)


class StorageChallengeStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        BASE_DIR.mkdir(parents=True, exist_ok=True)
        self._challenges: dict[str, StorageChallenge] = {}
        self._load()

    def _load(self) -> None:
        if not CHALLENGES_FILE.exists():
            return
        try:
            raw = json.loads(CHALLENGES_FILE.read_text(encoding="utf-8"))
            for d in raw:
                c = _from_dict(d)
                self._challenges[c.challenge_id] = c
        except Exception:
            pass

    def _save(self) -> None:
        tmp = CHALLENGES_FILE.with_suffix(".tmp")
        data = [_to_dict(c) for c in self._challenges.values()]
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(CHALLENGES_FILE)

    def issue(self, node_id: str, shard_bytes: bytes, shard_hash: str) -> StorageChallenge:
        """Emite um novo challenge para o node provar que possui o shard."""
        length = 64
        max_offset = max(0, len(shard_bytes) - length)
        offset = random.randint(0, max_offset)
        chunk = shard_bytes[offset: offset + length]
        expected_hash = hashlib.sha256(chunk).hexdigest()

        now = time.time()
        challenge = StorageChallenge(
            challenge_id=str(uuid.uuid4()),
            node_id=node_id,
            shard_hash=shard_hash,
            offset=offset,
            length=length,
            expected_hash=expected_hash,
            issued_at=now,
            expires_at=now + CHALLENGE_TTL_S,
            status="pending",
        )
        with self._lock:
            self._challenges[challenge.challenge_id] = challenge
            self._save()
        return challenge

    def respond(self, challenge_id: str, response_hash: str) -> tuple[bool, str]:
        """Processa a resposta do node. Retorna (passed, msg)."""
        with self._lock:
            c = self._challenges.get(challenge_id)
            if c is None:
                return False, "challenge não encontrado"
            if c.status != "pending":
                return False, f"challenge já processado: {c.status}"
            if time.time() > c.expires_at:
                c.status = "expired"
                self._save()
                return False, "challenge expirado"
            if response_hash.strip().lower() == c.expected_hash:
                c.status = "passed"
                c.responded_at = time.time()
                self._save()
                return True, "ok"
            else:
                c.status = "failed"
                c.responded_at = time.time()
                self._save()
                return False, "hash incorreto"

    def get_pending(self, node_id: str) -> list[StorageChallenge]:
        """Retorna challenges pendentes para um node."""
        with self._lock:
            return [
                c for c in self._challenges.values()
                if c.node_id == node_id and c.status == "pending"
            ]

    def expire_old(self) -> int:
        """Marca como expirados os challenges que passaram do prazo. Retorna quantidade."""
        now = time.time()
        count = 0
        with self._lock:
            for c in self._challenges.values():
                if c.status == "pending" and now > c.expires_at:
                    c.status = "expired"
                    count += 1
            if count:
                self._save()
        return count


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_store: StorageChallengeStore | None = None
_store_lock = threading.Lock()


def get_challenge_store() -> StorageChallengeStore:
    global _store
    if _store is None:
        with _store_lock:
            if _store is None:
                _store = StorageChallengeStore()
    return _store
