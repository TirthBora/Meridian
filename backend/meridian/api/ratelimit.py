"""Per-client rate limit for mutating API requests (POST/PATCH/PUT/DELETE).

Defence in depth against a runaway or compromised local client: every
mutation can spawn CLI processes or write data. Reads and the WebSocket
stream are not limited. A sliding one-minute window per client address;
over the limit -> 429 with Retry-After. Resource use itself is bounded
separately (max_concurrent_executions, max_active_executions).
"""

from __future__ import annotations

import time
from collections import defaultdict, deque

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

MUTATING = frozenset({"POST", "PATCH", "PUT", "DELETE"})


class RateLimitMiddleware:
    def __init__(self, app: ASGIApp, per_minute: int = 240) -> None:
        self.app = app
        self.per_minute = per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("method") in MUTATING and self.per_minute > 0:
            client = (scope.get("client") or ("unknown", 0))[0]
            now = time.monotonic()
            hits = self._hits[client]
            while hits and now - hits[0] > 60.0:
                hits.popleft()
            if len(hits) >= self.per_minute:
                retry = max(1, int(60 - (now - hits[0])) + 1)
                await JSONResponse({"detail": "rate limit exceeded"}, status_code=429,
                                   headers={"Retry-After": str(retry)})(scope, receive, send)
                return
            hits.append(now)
        await self.app(scope, receive, send)
