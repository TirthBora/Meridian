"""WebSocket / SSE frame schema (API_CONTRACTS.md §3 Live Streaming)."""

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from meridian.schemas.enums import StreamEventType


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class StreamEventFrame(BaseModel):
    """``{type, payload, timestamp}`` exactly as the contract specifies.

    ``payload`` always carries ``execution_id``; log frames also carry ``seq``.
    """

    type: StreamEventType
    payload: dict[str, Any] = Field(default_factory=dict)
    timestamp: str = Field(default_factory=_now_iso)


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    meridian_home: str
    database: str
