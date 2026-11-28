"""Local API authentication (SEC-02) and browser request guards.

Design (see docs/SECURITY.md §5):
- Every endpoint except ``GET /health`` requires ``Authorization: Bearer
  <token>``; the token lives in an owner-only file (security/token_store.py)
  and is compared in constant time. Tokens in query strings are not accepted.
- The browser never holds the long-lived token: the dashboard's server side
  (Next.js route handlers, same user, same machine) reads the token file and
  proxies REST calls; for live streams it requests a short-lived, single-use
  WebSocket ticket (api/tickets.py).
- ``RequestGuard`` rejects any HTTP request carrying an ``Origin`` that is not
  in the explicit allow-list, and any ``Sec-Fetch-Site: cross-site`` request,
  so browser CSRF / cross-origin calls fail before reaching a handler.
- ``TrustedHostMiddleware`` (configured in main.py) blocks DNS-rebinding hosts.
"""

from __future__ import annotations

import hmac
from pathlib import Path

from fastapi import HTTPException, Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from meridian.security.origin import origin_allowed
from meridian.security.token_store import load_or_create, read_token, token_path


class ApiTokenAuth:
    def __init__(self, home: Path) -> None:
        self.path = token_path(home)
        self.home = home
        self._token: str | None = None
        self._mtime: int | None = None

    def initialize(self) -> None:
        load_or_create(self.home)
        self._reload()

    def _reload(self) -> None:
        stat = self.path.stat()
        if stat.st_mtime_ns != self._mtime:
            self._token = read_token(self.path)
            self._mtime = stat.st_mtime_ns

    def verify(self, presented: str | None) -> bool:
        if not presented:
            return False
        try:
            self._reload()  # picks up rotation without a restart
        except (OSError, ValueError):
            return False
        expected = self._token or ""
        return bool(expected) and hmac.compare_digest(presented.encode(), expected.encode())


def bearer_from(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()


async def require_auth(request: Request) -> None:
    if not request.app.state.meridian.auth.verify(bearer_from(request)):
        raise HTTPException(status_code=401, detail="missing or invalid credentials",
                            headers={"WWW-Authenticate": "Bearer"})


class RequestGuard:
    """ASGI middleware rejecting cross-origin browser HTTP requests (CSRF defence)."""

    def __init__(self, app: ASGIApp, allowlist: frozenset[str]) -> None:
        self.app = app
        self.allowlist = allowlist

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
            origin = headers.get("origin")
            if origin is not None and not origin_allowed(origin, self.allowlist):
                await JSONResponse({"detail": "origin not allowed"}, status_code=403)(scope, receive, send)
                return
            if headers.get("sec-fetch-site", "").lower() == "cross-site":
                await JSONResponse({"detail": "cross-site request rejected"}, status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)
