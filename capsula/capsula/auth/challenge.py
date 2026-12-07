"""Login challenge-response (não-custodial).

A seed/mnemonic NUNCA é enviada ao servidor. O fluxo é:

  1. cliente pede desafio:      POST /auth/challenge  {auth_public_key}
  2. servidor devolve nonce:    {challenge, expires_at}
  3. cliente assina localmente: sign_auth_challenge(challenge)  (Ed25519, chave da seed)
  4. cliente envia assinatura:  POST /auth/verify  {auth_public_key, challenge, signature}
  5. servidor verifica e cria sessão SEM seed.

Garantias:
- desafio de uso único (consumido na verificação) e com TTL curto -> sem replay
- servidor guarda apenas fingerprint + auth_public_key
- invasão do servidor não vaza nenhuma seed
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Dict, Optional


class ChallengeError(Exception):
    pass


@dataclass
class ChallengeData:
    challenge: str
    auth_public_key: str
    created_at: float
    expires_at: float


def fingerprint_from_auth_key(auth_public_key: str) -> str:
    """Fingerprint derivado da chave pública de autenticação.

    Estável e verificável por qualquer parte, sem conhecer a seed.
    """
    return hashlib.sha256(
        b"capsula_authfp_v1:" + bytes.fromhex(auth_public_key)
    ).hexdigest()[:16]


def verify_challenge_signature(challenge: str, signature_hex: str, auth_public_key: str) -> bool:
    """Verifica assinatura Ed25519 do desafio."""
    try:
        from capsula.crypto.capsula_assinatura import VerifyKey

        VerifyKey(bytes.fromhex(auth_public_key)).verify(
            challenge.encode("utf-8"), bytes.fromhex(signature_hex)
        )
        return True
    except Exception:
        return False


class ChallengeStore:
    """Desafios pendentes em RAM: uso único, TTL curto, sem persistência."""

    def __init__(self, ttl_seconds: int = 120, max_pending: int = 10_000):
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be > 0")
        self.ttl_seconds = int(ttl_seconds)
        self.max_pending = int(max_pending)
        self._challenges: Dict[str, ChallengeData] = {}
        self._lock = threading.RLock()

    def _now(self) -> float:
        return time.time()

    def issue(self, auth_public_key: str) -> ChallengeData:
        if not auth_public_key:
            raise ChallengeError("auth_public_key required")
        try:
            key_bytes = bytes.fromhex(auth_public_key)
        except ValueError:
            raise ChallengeError("auth_public_key must be hex")
        if len(key_bytes) != 32:
            raise ChallengeError("auth_public_key must be 32 bytes (Ed25519)")

        now = self._now()
        data = ChallengeData(
            challenge=secrets.token_hex(32),
            auth_public_key=auth_public_key.lower(),
            created_at=now,
            expires_at=now + self.ttl_seconds,
        )
        with self._lock:
            self._purge_expired_locked(now)
            if len(self._challenges) >= self.max_pending:
                raise ChallengeError("too many pending challenges")
            self._challenges[data.challenge] = data
        return data

    def consume(self, challenge: str, auth_public_key: str) -> bool:
        """Valida e REMOVE o desafio (uso único). True se era válido."""
        if not challenge:
            return False
        now = self._now()
        with self._lock:
            data = self._challenges.pop(challenge, None)
        if not data:
            return False
        if data.expires_at <= now:
            return False
        return secrets.compare_digest(
            data.auth_public_key, (auth_public_key or "").strip().lower()
        )

    def purge_expired(self) -> int:
        with self._lock:
            return self._purge_expired_locked(self._now())

    def _purge_expired_locked(self, now: float) -> int:
        dead = [c for c, d in self._challenges.items() if d.expires_at <= now]
        for c in dead:
            self._challenges.pop(c, None)
        return len(dead)

    def pending_count(self) -> int:
        with self._lock:
            return len(self._challenges)
