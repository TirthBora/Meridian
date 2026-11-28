"""WS /ws/executions/{execution_id} - same frames as the SSE stream."""

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect

from meridian.api.routes.executions import execution_frames
from meridian.api.state import AppState, get_ws_state
from meridian.db.models import ExecutionRunModel

router = APIRouter(tags=["streaming"])


@router.websocket("/ws/executions/{execution_id}")
async def execution_ws(websocket: WebSocket, execution_id: str, after_seq: int = 0,
                       state: AppState = Depends(get_ws_state)) -> None:
    async with state.db.session() as s:
        exists = await s.get(ExecutionRunModel, execution_id) is not None
    if not exists:
        await websocket.close(code=4404, reason="execution not found")
        return
    await websocket.accept()
    try:
        async for frame in execution_frames(state, execution_id, max(after_seq, 0)):
            await websocket.send_json(frame)
        await websocket.close(code=1000)
    except (WebSocketDisconnect, HTTPException):
        return
