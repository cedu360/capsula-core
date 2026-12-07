from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass
from typing import Dict, Optional


class AuthError(Exception):
    pass


@dataclass
class SessionData:
    token: str
    fingerprint: str
    created_at: float
    expires_at: float
    # Sessão NÃO-CUSTODIAL (challenge-response): mnemonic/passphrase ficam None
    # e o servidor guarda apenas a chave pública de autenticação.
    auth_public_key: Optional[str] = None
    mnemonic: Optional[str] = None
    passphrase: Optional[str] = None

    @property
    def is_custodial(self) -> bool:
        """True se o servidor detém a seed desta sessão (login legado)."""
        return self.mnemonic is not None


class InMemorySessionStore:
    """Armazenamento de sessão em RAM.

    Requisitos atendidos:
    - sem persistência em disco
    - TTL
    - limpeza automática (lazy + thread opcional)
    - não faz logs

    Dois modos de sessão:
    - NÃO-CUSTODIAL (preferido, `create_auth_session`): criada por
      challenge-response Ed25519. A seed nunca chega ao servidor; guardamos
      apenas fingerprint + auth_public_key.
    - CUSTODIAL (legado, `create_session`): mantém mnemonic/passphrase em RAM
      durante a sessão. Necessário só para endpoints que ainda derivam a
      wallet no servidor. Reiniciar o processo apaga tudo.
    """

    def __init__(self, ttl_seconds: int = 15 * 60, cleanup_interval_seconds: int = 60):
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be > 0")
        self.ttl_seconds = int(ttl_seconds)
        self._sessions: Dict[str, SessionData] = {}
        self._lock = threading.RLock()
        self._cleanup_interval_seconds = int(max(1, cleanup_interval_seconds))
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start_background_cleanup(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._cleanup_loop, daemon=True)
            self._thread.start()

    def stop_background_cleanup(self) -> None:
        self._stop.set()

    def _cleanup_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.purge_expired()
            except Exception:
                # nunca derrubar o app por falha no cleanup
                pass
            self._stop.wait(self._cleanup_interval_seconds)

    def _now(self) -> float:
        return time.time()

    def _new_token(self) -> str:
        # 32 bytes => 64 hex chars (simples, URL-safe, sem base64)
        return secrets.token_hex(32)

    def create_auth_session(self, *, fingerprint: str, auth_public_key: str) -> SessionData:
        """Sessão NÃO-CUSTODIAL: criada após challenge-response Ed25519.

        O servidor não recebe nem guarda a seed — apenas a chave pública.
        """
        if not fingerprint:
            raise AuthError("fingerprint required")
        if not auth_public_key:
            raise AuthError("auth_public_key required")

        now = self._now()
        sess = SessionData(
            token=self._new_token(),
            fingerprint=fingerprint,
            created_at=now,
            expires_at=now + self.ttl_seconds,
            auth_public_key=auth_public_key.lower(),
        )
        with self._lock:
            self._sessions[sess.token] = sess
            self._purge_expired_locked(now)
        return sess

    def create_session(self, *, fingerprint: str, mnemonic: str, passphrase: str) -> SessionData:
        """Sessão CUSTODIAL (legado): mantém a seed em RAM durante a sessão.

        Preferir `create_auth_session`. Mantido para compatibilidade com os
        endpoints que ainda derivam a wallet no servidor.
        """
        if not fingerprint:
            raise AuthError("fingerprint required")
        if not mnemonic:
            raise AuthError("mnemonic required")

        now = self._now()
        token = self._new_token()
        sess = SessionData(
            token=token,
            fingerprint=fingerprint,
            mnemonic=mnemonic,
            passphrase=passphrase or "",
            created_at=now,
            expires_at=now + self.ttl_seconds,
        )

        with self._lock:
            self._sessions[token] = sess
            # lazy purge pra manter memória sob controle
            self._purge_expired_locked(now)
        return sess

    def get(self, token: str) -> Optional[SessionData]:
        if not token:
            return None
        now = self._now()
        with self._lock:
            sess = self._sessions.get(token)
            if not sess:
                return None
            if sess.expires_at <= now:
                # expirada: remove e tenta "limpar" referência
                self._sessions.pop(token, None)
                return None
            return sess

    def delete(self, token: str) -> None:
        if not token:
            return
        with self._lock:
            self._sessions.pop(token, None)

    def purge_expired(self) -> int:
        now = self._now()
        with self._lock:
            return self._purge_expired_locked(now)

    def _purge_expired_locked(self, now: float) -> int:
        dead = [t for t, s in self._sessions.items() if s.expires_at <= now]
        for t in dead:
            self._sessions.pop(t, None)
        return len(dead)
