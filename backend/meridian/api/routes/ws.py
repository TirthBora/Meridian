"""WS /ws/executions/{execution_id} - same frames as the SSE stream.

Security (SEC-01), all checked BEFORE the connection is accepted:
1. Origin must be present, well-formed and in the explicit allow-list
   (FastAPI's CORSMiddleware does not apply to WebSockets). Missing origins are
   rejected: non-browser clients should use the authenticated REST/SSE
   endpoints instead.
2. The client must offer the ``meridian.v1`` subprotocol and a single-use
   ticket as ``meridian.ticket.<ticket>`` (issued by the authenticated
   ``POST /api/v1/executions/{id}/ws-ticket``), bound to this execution.
Rejections close the handshake (HTTP 403) with an application close code:
4403 forbidden origin, 4401 missing/invalid ticket, 4404 unknown execution.
"""

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect

from meridian.api.routes.executions import execution_frames
from meridian.api.state import AppState, get_ws_state
from meridian.api.tickets import PROTOCOL, ticket_from_subprotocols
from meridian.db.models import ExecutionRunModel
from meridian.security.origin import origin_allowed

router = APIRouter(tags=["streaming"])

FORBIDDEN_ORIGIN = 4403
UNAUTHORIZED = 4401
NOT_FOUND = 4404


@router.websocket("/ws/executions/{execution_id}")
async def execution_ws(websocket: WebSocket, execution_id: str, after_seq: int = 0,
                       state: AppState = Depends(get_ws_state)) -> None:
    if not origin_allowed(websocket.headers.get("origin"), state.origin_allowlist):
        await websocket.close(code=FORBIDDEN_ORIGIN, reason="origin not allowed")
        return
    ticket = ticket_from_subprotocols(list(websocket.scope.get("subprotocols") or []))
    if not state.tickets.consume(ticket, execution_id):
        await websocket.close(code=UNAUTHORIZED, reason="missing or invalid ticket")
        return
    async with state.db.session() as s:
        exists = await s.get(ExecutionRunModel, execution_id) is not None
    if not exists:
        await websocket.close(code=NOT_FOUND, reason="execution not found")
        return
    await websocket.accept(subprotocol=PROTOCOL)
    try:
        async for frame in execution_frames(state, execution_id, max(after_seq, 0)):
            await websocket.send_json(frame)
        await websocket.close(code=1000)
    except (WebSocketDisconnect, HTTPException):
        return
