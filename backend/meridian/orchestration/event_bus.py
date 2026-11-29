"""In-process pub/sub for live execution frames (WebSocket and SSE share it).

Frames follow the contract: ``{"type", "payload", "timestamp"}``; payload
always carries ``execution_id``. Each subscriber has a bounded queue; when a
slow client's queue is full the oldest frame is dropped and the client can
backfill from ``GET /executions/{id}/logs?after_seq=``, since every log frame
carries its persisted ``seq``.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any

from meridian.schemas.enums import StreamEventType
from meridian.schemas.events import StreamEventFrame

QUEUE_SIZE = 1000


class EventBus:
    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)

    def subscribe(self, execution_id: str) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=QUEUE_SIZE)
        self._subscribers[execution_id].add(queue)
        return queue

    def unsubscribe(self, execution_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        subscribers = self._subscribers.get(execution_id)
        if subscribers is None:
            return
        subscribers.discard(queue)
        if not subscribers:
            self._subscribers.pop(execution_id, None)

    def subscriber_count(self, execution_id: str) -> int:
        return len(self._subscribers.get(execution_id, ()))

    def publish(self, execution_id: str, event_type: StreamEventType, payload: dict[str, Any]) -> dict[str, Any]:
        frame = StreamEventFrame(
            type=event_type, payload={"execution_id": execution_id, **payload}
        ).model_dump(mode="json")
        for queue in list(self._subscribers.get(execution_id, ())):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(frame)
        return frame
