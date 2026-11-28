"""Short-lived, single-use WebSocket tickets (SEC-01).

Browsers cannot set an Authorization header on a WebSocket, and the long-lived
API token must never reach the browser. So an authenticated REST call
(``POST /api/v1/executions/{id}/ws-ticket``, normally made by the dashboard's
server side) issues a ticket that:
- is 256 bits of randomness,
- is bound to exactly one execution,
- expires after ``ws_ticket_ttl_sec`` (default 60 s),
- is consumed on first presentation, valid or not,
- is stored only as a SHA-256 hash.
The client presents it in the ``Sec-WebSocket-Protocol`` header (not the URL),
so it does not appear in access logs or browser history.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass

PROTOCOL = "meridian.v1"
TICKET_PREFIX = "meridian.ticket."


@dataclass
class _Ticket:
    execution_id: str
    expires_at: float


class TicketStore:
    def __init__(self, ttl_sec: float = 60.0, max_outstanding: int = 1000) -> None:
        self.ttl_sec = ttl_sec
        self.max_outstanding = max_outstanding
        self._tickets: dict[str, _Ticket] = {}

    @staticmethod
    def _key(ticket: str) -> str:
        return hashlib.sha256(ticket.encode()).hexdigest()

    def _purge(self, now: float) -> None:
        for key in [k for k, t in self._tickets.items() if t.expires_at <= now]:
            del self._tickets[key]
        while len(self._tickets) >= self.max_outstanding:
            del self._tickets[next(iter(self._tickets))]  # oldest first (insertion order)

    def issue(self, execution_id: str) -> str:
        now = time.monotonic()
        self._purge(now)
        ticket = secrets.token_urlsafe(32)
        self._tickets[self._key(ticket)] = _Ticket(execution_id, now + self.ttl_sec)
        return ticket

    def consume(self, ticket: str | None, execution_id: str) -> bool:
        if not ticket:
            return False
        entry = self._tickets.pop(self._key(ticket), None)  # single use, even on mismatch
        if entry is None or entry.expires_at <= time.monotonic():
            return False
        return hmac.compare_digest(entry.execution_id.encode(), execution_id.encode())

    def outstanding(self) -> int:
        return len(self._tickets)


def ticket_from_subprotocols(subprotocols: list[str]) -> str | None:
    """Return the ticket if the client offered ``meridian.v1`` plus exactly one ticket."""
    if PROTOCOL not in subprotocols:
        return None
    tickets = [p[len(TICKET_PREFIX):] for p in subprotocols if p.startswith(TICKET_PREFIX)]
    return tickets[0] if len(tickets) == 1 and tickets[0] else None
