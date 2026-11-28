"""Async in-memory event bus for live WebSocket and SSE streaming."""

import asyncio
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class StreamEvent:
    """Envelope matching API_CONTRACTS.md WebSocket & SSE frame format."""

    type: str  # "log" | "step_update" | "execution_status" | "heartbeat"
    payload: dict[str, Any]
    timestamp: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dictionary."""
        return {
            "type": self.type,
            "payload": self.payload,
            "timestamp": self.timestamp,
        }


class EventBus:
    """Pub/sub fan-out bus keyed by execution_id."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[StreamEvent]]] = defaultdict(set)

    def subscribe(self, execution_id: str) -> asyncio.Queue[StreamEvent]:
        """Register a subscriber queue for an execution_id."""
        queue: asyncio.Queue[StreamEvent] = asyncio.Queue(maxsize=500)
        self._subscribers[execution_id].add(queue)
        return queue

    def unsubscribe(
        self, execution_id: str, queue: asyncio.Queue[StreamEvent]
    ) -> None:
        """Remove a subscriber queue."""
        subs = self._subscribers.get(execution_id)
        if subs is None:
            return
        subs.discard(queue)
        if not subs:
            self._subscribers.pop(execution_id, None)

    async def publish(
        self,
        execution_id: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> StreamEvent:
        """Publish an event to all active subscribers of execution_id."""
        event = StreamEvent(
            type=event_type,
            payload=payload,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
        for queue in list(self._subscribers.get(execution_id, ())):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass
        return event
