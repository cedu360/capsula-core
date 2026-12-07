from __future__ import annotations

from typing import Callable, Iterable, Optional

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from .session_store import InMemorySessionStore


class SessionAuthMiddleware(BaseHTTPMiddleware):
    """Middleware que valida Authorization Bearer e injeta sessão em request.state.

    - Se `enabled` for False, não faz nada.
    - Se `enabled` for True, aplica apenas em caminhos protegidos.

    A API usa `request.state.session` (SessionData) quando presente.
    """

    def __init__(
        self,
        app,
        *,
        store: InMemorySessionStore,
        enabled: Callable[[], bool],
        protected_paths: Iterable[str],
    ):
        super().__init__(app)
        self.store = store
        self.enabled = enabled
        self.protected_paths = tuple(protected_paths)

    def _is_protected(self, path: str) -> bool:
        # match simples por prefixo
        for p in self.protected_paths:
            if path == p or path.startswith(p):
                return True
        return False

    def _extract_bearer(self, request: Request) -> Optional[str]:
        auth = request.headers.get("authorization") or request.headers.get("Authorization")
        if not auth:
            return None
        parts = auth.split(None, 1)
        if len(parts) != 2:
            return None
        scheme, token = parts[0].lower(), parts[1].strip()
        if scheme != "bearer" or not token:
            return None
        return token

    async def dispatch(self, request: Request, call_next):
        request.state.session = None

        if not self.enabled():
            return await call_next(request)

        if not self._is_protected(request.url.path):
            return await call_next(request)

        # requisição assinada já provou quem é (AssinaturaMiddleware)
        if getattr(request.state, "capsula_identidade", None) is not None:
            return await call_next(request)

        token = self._extract_bearer(request)
        if not token:
            return JSONResponse({"detail": "missing Authorization: Bearer <token>"}, status_code=401)

        sess = self.store.get(token)
        if not sess:
            return JSONResponse({"detail": "invalid or expired session"}, status_code=401)

        request.state.session = sess
        return await call_next(request)
