"""Schemas for real-time WebSocket and Server-Sent Events streaming."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field

from meridian.schemas.enums import StreamEventType



class StreamEventFrame(BaseModel):
    """Uniform event envelope dispatched to connected frontend clients."""
    type: StreamEventType
    execution_id: str
    step_id: Optional[str] = None
    agent_id: Optional[str] = None
    payload: Dict[str, Any] = Field(default_factory=dict)
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
