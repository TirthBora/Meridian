"""Executions, lifecycle controls, logs and SSE streaming (API_CONTRACTS.md §3)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from meridian.api.serializers import execution_detail, execution_summaries, log_entry
from meridian.api.state import AppState, get_state
from meridian.db.models import ExecutionLogModel, ExecutionRunModel, ExecutionStepModel, TaskModel
from meridian.orchestration.approvals import ApprovalError
from meridian.orchestration.scheduler import CapacityError, LifecycleError, PlanError
from meridian.schemas.messages import ApprovalRequest, FollowUpRequest, FollowUpResponse
from meridian.schemas import (
    ExecutionDetail,
    ExecutionListResponse,
    ExecutionLogListResponse,
    ExecutionMode,
    ExecutionStatus,
    StreamEventType,
)
from meridian.schemas.events import StreamEventFrame

router = APIRouter(prefix="/api/v1/executions", tags=["executions"])
HEARTBEAT_SEC = 15.0


async def _detail(state: AppState, execution_id: str) -> ExecutionDetail:
    async with state.db.session() as s:
        run = await s.get(ExecutionRunModel, execution_id)
        if run is None:
            raise HTTPException(404, "execution not found")
        return await execution_detail(s, run)


@router.get("", response_model=ExecutionListResponse)
async def list_executions(
    status: ExecutionStatus | None = None,
    mode: ExecutionMode | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    state: AppState = Depends(get_state),
) -> ExecutionListResponse:
    query = select(ExecutionRunModel)
    count = select(func.count()).select_from(ExecutionRunModel)
    if status is not None:
        query = query.where(ExecutionRunModel.status == status.value)
        count = count.where(ExecutionRunModel.status == status.value)
    if mode is not None:
        query = query.where(ExecutionRunModel.mode == mode.value)
        count = count.where(ExecutionRunModel.mode == mode.value)
    async with state.db.session() as s:
        total = await s.scalar(count)
        runs = (await s.scalars(query.order_by(ExecutionRunModel.created_at.desc()).limit(limit).offset(offset))).all()
        return ExecutionListResponse(executions=await execution_summaries(s, list(runs)), total=total or 0)


@router.get("/{execution_id}", response_model=ExecutionDetail)
async def get_execution(execution_id: str, state: AppState = Depends(get_state)) -> ExecutionDetail:
    return await _detail(state, execution_id)


async def _lifecycle(state: AppState, execution_id: str, op) -> ExecutionDetail:
    try:
        new_id = await op(execution_id)
    except KeyError as exc:
        raise HTTPException(404, "execution not found") from exc
    except CapacityError as exc:
        raise HTTPException(429, str(exc)) from exc
    except LifecycleError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ApprovalError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return await _detail(state, new_id or execution_id)


@router.post("/{execution_id}/start", response_model=ExecutionDetail)
async def start(execution_id: str, state: AppState = Depends(get_state)) -> ExecutionDetail:
    return await _lifecycle(state, execution_id, state.scheduler.start)


@router.post("/{execution_id}/pause", response_model=ExecutionDetail)
async def pause(execution_id: str, state: AppState = Depends(get_state)) -> ExecutionDetail:
    return await _lifecycle(state, execution_id, state.scheduler.pause)


@router.post("/{execution_id}/resume", response_model=ExecutionDetail)
async def resume(execution_id: str, state: AppState = Depends(get_state)) -> ExecutionDetail:
    return await _lifecycle(state, execution_id, state.scheduler.resume)


@router.post("/{execution_id}/cancel", response_model=ExecutionDetail)
async def cancel(execution_id: str, state: AppState = Depends(get_state)) -> ExecutionDetail:
    return await _lifecycle(state, execution_id, state.scheduler.cancel)


@router.post("/{execution_id}/retry", response_model=ExecutionDetail)
async def retry(execution_id: str, state: AppState = Depends(get_state)) -> ExecutionDetail:
    """Creates and starts a NEW execution of the same task; returns that execution."""
    return await _lifecycle(state, execution_id, state.scheduler.retry)


@router.post("/{execution_id}/approve", response_model=ExecutionDetail)
async def approve(execution_id: str, req: ApprovalRequest | None = None, auto_start: bool = True,
                  state: AppState = Depends(get_state)) -> ExecutionDetail:
    """Human approval of a sensitive execution (waiting_for_approval -> pending, then start)."""
    async def op(eid: str) -> None:
        await state.scheduler.approve(eid, req.note if req else None)
        if auto_start:
            await state.scheduler.start(eid)
    return await _lifecycle(state, execution_id, op)


@router.post("/{execution_id}/reject", response_model=ExecutionDetail)
async def reject(execution_id: str, req: ApprovalRequest | None = None,
                 state: AppState = Depends(get_state)) -> ExecutionDetail:
    async def op(eid: str) -> None:
        await state.scheduler.reject(eid, req.note if req else None)
    return await _lifecycle(state, execution_id, op)


@router.post("/{execution_id}/follow-up", response_model=FollowUpResponse, status_code=201)
async def follow_up(execution_id: str, req: FollowUpRequest, state: AppState = Depends(get_state)) -> FollowUpResponse:
    """Further instruction to one agent of a finished execution; resumes its CLI session when possible."""
    try:
        task_id, new_id = await state.scheduler.follow_up(execution_id, req.agent_id, req.instruction,
                                                          req.permission_profile, req.require_approval)
    except KeyError as exc:
        raise HTTPException(404, "execution not found") from exc
    except LifecycleError as exc:
        raise HTTPException(409, str(exc)) from exc
    except PlanError as exc:
        raise HTTPException(422, str(exc)) from exc
    async with state.db.session() as s:
        task = await s.get(TaskModel, task_id)
        resumed = bool(task.metadata_dict.get("_meridian", {}).get("resume_session_id"))
    return FollowUpResponse(task_id=task_id, execution_id=new_id, resumed_session=resumed)


@router.post("/{execution_id}/ws-ticket")
async def issue_ws_ticket(execution_id: str, state: AppState = Depends(get_state)) -> dict:
    """Issue a single-use, short-lived WebSocket ticket for one execution (SEC-01).

    Requires the bearer token (router dependency). Intended to be called by the
    dashboard's server side, which hands only the ticket to the browser.
    """
    from meridian.api.tickets import PROTOCOL, TICKET_PREFIX

    async with state.db.session() as s:
        if await s.get(ExecutionRunModel, execution_id) is None:
            raise HTTPException(404, "execution not found")
    return {
        "ticket": state.tickets.issue(execution_id),
        "expires_in": state.settings.ws_ticket_ttl_sec,
        "subprotocols": [PROTOCOL, TICKET_PREFIX + "<ticket>"],
        "url": f"/ws/executions/{execution_id}",
    }


async def _logs_after(state: AppState, execution_id: str, after_seq: int, limit: int):
    async with state.db.session() as s:
        if await s.get(ExecutionRunModel, execution_id) is None:
            raise HTTPException(404, "execution not found")
        rows = (await s.scalars(select(ExecutionLogModel).where(
            ExecutionLogModel.execution_id == execution_id, ExecutionLogModel.seq > after_seq
        ).order_by(ExecutionLogModel.seq).limit(limit))).all()
        agents = dict((await s.execute(select(ExecutionStepModel.id, ExecutionStepModel.agent_id)
                                       .where(ExecutionStepModel.execution_id == execution_id))).all())
        return [log_entry(r, agents) for r in rows]


@router.get("/{execution_id}/logs", response_model=ExecutionLogListResponse)
async def get_logs(
    execution_id: str,
    after_seq: int = Query(0, ge=0),
    limit: int = Query(500, ge=1, le=2000),
    state: AppState = Depends(get_state),
) -> ExecutionLogListResponse:
    return ExecutionLogListResponse(logs=await _logs_after(state, execution_id, after_seq, limit))


async def execution_frames(state: AppState, execution_id: str, after_seq: int) -> AsyncIterator[dict]:
    """Backlog of persisted log frames after ``after_seq``, then live frames.

    Subscribes *before* reading the backlog so nothing is lost in between, and
    skips live log frames already sent from the backlog. Stops after a terminal
    execution_status frame. Shared by SSE and WebSocket.
    """
    queue = state.bus.subscribe(execution_id)
    try:
        last = after_seq
        for entry in await _logs_after(state, execution_id, after_seq, 5000):
            last = entry.seq
            yield StreamEventFrame(type=StreamEventType.LOG, payload={
                "execution_id": execution_id, **entry.model_dump(mode="json")}).model_dump(mode="json")
        detail = await _detail(state, execution_id)
        yield StreamEventFrame(type=StreamEventType.EXECUTION_STATUS, payload={
            "execution_id": execution_id, "status": detail.status.value,
            "error_message": detail.error_message}).model_dump(mode="json")
        if detail.status.is_terminal and not state.scheduler.is_active(execution_id):
            return
        while True:
            try:
                frame = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_SEC)
            except asyncio.TimeoutError:
                yield StreamEventFrame(type=StreamEventType.HEARTBEAT,
                                       payload={"execution_id": execution_id}).model_dump(mode="json")
                continue
            if frame["type"] == StreamEventType.LOG.value:
                if frame["payload"].get("seq", 0) <= last:
                    continue
                last = frame["payload"]["seq"]
            yield frame
            if frame["type"] == StreamEventType.EXECUTION_STATUS.value and \
                    ExecutionStatus(frame["payload"]["status"]).is_terminal:
                return
    finally:
        state.bus.unsubscribe(execution_id, queue)


@router.get("/{execution_id}/stream")
async def stream(
    execution_id: str,
    request: Request,
    after_seq: int = Query(0, ge=0),
    state: AppState = Depends(get_state),
) -> StreamingResponse:
    last_event_id = request.headers.get("last-event-id")
    if last_event_id and last_event_id.isdigit():
        after_seq = max(after_seq, int(last_event_id))
    await _detail(state, execution_id)  # 404 before the stream starts

    async def body() -> AsyncIterator[str]:
        async for frame in execution_frames(state, execution_id, after_seq):
            if await request.is_disconnected():
                return
            seq = frame["payload"].get("seq") if frame["type"] == "log" else None
            prefix = f"id: {seq}\n" if seq is not None else ""
            yield f"{prefix}event: {frame['type']}\ndata: {json.dumps(frame)}\n\n"

    return StreamingResponse(body(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
