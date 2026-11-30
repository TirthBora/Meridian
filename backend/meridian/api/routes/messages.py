"""Structured agent-to-agent messages for a task (Meridian's communication bus)."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from meridian.api.state import AppState, get_state
from meridian.db.models import AgentMessageModel, ExecutionRunModel, TaskModel
from meridian.schemas.enums import MessageType, StreamEventType
from meridian.schemas.messages import (
    AgentMessage,
    AgentMessageCreateRequest,
    AgentMessageListResponse,
    AgentMessageUpdateRequest,
)

router = APIRouter(prefix="/api/v1/messages", tags=["messages"])


def message_out(row: AgentMessageModel) -> AgentMessage:
    return AgentMessage(id=row.id, task_id=row.task_id, execution_id=row.execution_id, step_id=row.step_id,
                        sender=row.sender, recipient=row.recipient, message_type=row.message_type,
                        content=row.content, related_files=row.related_files, status=row.status,
                        parent_message_id=row.parent_message_id, created_at=row.created_at)


@router.get("", response_model=AgentMessageListResponse)
async def list_messages(
    task_id: str | None = None,
    execution_id: str | None = None,
    agent: str | None = Query(None, description="sender or recipient"),
    message_type: MessageType | None = None,
    limit: int = Query(200, ge=1, le=1000),
    state: AppState = Depends(get_state),
) -> AgentMessageListResponse:
    query, count = select(AgentMessageModel), select(func.count()).select_from(AgentMessageModel)
    conditions = []
    if task_id:
        conditions.append(AgentMessageModel.task_id == task_id)
    if execution_id:
        conditions.append(AgentMessageModel.execution_id == execution_id)
    if agent:
        conditions.append((AgentMessageModel.sender == agent) | (AgentMessageModel.recipient == agent))
    if message_type:
        conditions.append(AgentMessageModel.message_type == message_type.value)
    for c in conditions:
        query, count = query.where(c), count.where(c)
    async with state.db.session() as s:
        total = await s.scalar(count)
        rows = (await s.scalars(query.order_by(AgentMessageModel.created_at).limit(limit))).all()
        return AgentMessageListResponse(messages=[message_out(r) for r in rows], total=total or 0)


@router.post("", response_model=AgentMessage, status_code=201)
async def post_message(req: AgentMessageCreateRequest, state: AppState = Depends(get_state)) -> AgentMessage:
    """Post into a task's thread (e.g. answer an agent's QUESTION). Open messages
    addressed to an agent are included in that agent's next step prompt."""
    async with state.db.session() as s:
        if await s.get(TaskModel, req.task_id) is None:
            raise HTTPException(404, "task not found")
        if req.execution_id is not None:
            run = await s.get(ExecutionRunModel, req.execution_id)
            if run is None or run.task_id != req.task_id:
                raise HTTPException(404, "execution not found for this task")
        if req.parent_message_id is not None:
            parent = await s.get(AgentMessageModel, req.parent_message_id)
            if parent is None or parent.task_id != req.task_id:
                raise HTTPException(404, "parent message not found in this task")
        row = state.scheduler.new_message(req.task_id, req.execution_id, None, req.sender, req.recipient,
                                          req.message_type, req.content, req.related_files)
        row.parent_message_id = req.parent_message_id
        if req.parent_message_id is not None and parent.status == "open":
            parent.status = "read"  # a reply marks the question it answers as read
        s.add(row)
        await s.commit()
        out = message_out(row)
    if req.execution_id:
        state.bus.publish(req.execution_id, StreamEventType.MESSAGE, out.model_dump(mode="json"))
    return out


@router.get("/{message_id}/thread", response_model=AgentMessageListResponse)
async def message_thread(message_id: str, state: AppState = Depends(get_state)) -> AgentMessageListResponse:
    """The message, its ancestors and all replies, in time order."""
    async with state.db.session() as s:
        row = await s.get(AgentMessageModel, message_id)
        if row is None:
            raise HTTPException(404, "message not found")
        root = row
        while root.parent_message_id and (parent := await s.get(AgentMessageModel, root.parent_message_id)):
            root = parent
        thread, frontier = [root], [root.id]
        while frontier and len(thread) < 500:
            children = (await s.scalars(select(AgentMessageModel).where(
                AgentMessageModel.parent_message_id.in_(frontier)))).all()
            thread += children
            frontier = [c.id for c in children]
        thread.sort(key=lambda m: m.created_at)
        return AgentMessageListResponse(messages=[message_out(m) for m in thread], total=len(thread))


@router.get("/context/{task_id}")
async def task_context(task_id: str, state: AppState = Depends(get_state)) -> dict:
    """Compact task context: open questions/escalations, decisions, findings, test and
    integration results, and every file mentioned, across all executions of the task."""
    async with state.db.session() as s:
        if await s.get(TaskModel, task_id) is None:
            raise HTTPException(404, "task not found")
        rows = (await s.scalars(select(AgentMessageModel).where(AgentMessageModel.task_id == task_id)
                                .order_by(AgentMessageModel.created_at))).all()
    groups: dict[str, list[AgentMessage]] = {}
    files: list[str] = []
    for r in rows:
        if r.message_type == "task_assignment":
            continue
        key = "open" if r.status == "open" and r.message_type in ("question", "escalation") else r.message_type
        groups.setdefault(key, []).append(message_out(r))
        files += [f for f in r.related_files if f not in files]
    return {"task_id": task_id, "groups": groups, "related_files": files[:200], "total": len(rows)}


@router.patch("/{message_id}", response_model=AgentMessage)
async def update_message(message_id: str, req: AgentMessageUpdateRequest,
                         state: AppState = Depends(get_state)) -> AgentMessage:
    async with state.db.session() as s:
        row = await s.get(AgentMessageModel, message_id)
        if row is None:
            raise HTTPException(404, "message not found")
        row.status = req.status.value
        await s.commit()
        return message_out(row)
