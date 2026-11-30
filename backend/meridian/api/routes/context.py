"""Shared context bus (API_CONTRACTS.md §6). Entries for an execution are fed
into that execution's later step prompts (see orchestration/prompts.py)."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from meridian.api.serializers import context_entry
from meridian.api.state import AppState, get_state
from meridian.db.models import ExecutionRunModel, SharedContextEntryModel
from meridian.schemas import AgentId, SharedContextCreateRequest, SharedContextEntry, SharedContextListResponse

router = APIRouter(prefix="/api/v1/context", tags=["context"])


@router.get("", response_model=SharedContextListResponse)
async def list_context(
    execution_id: str | None = None,
    author_agent: AgentId | None = None,
    topic: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    state: AppState = Depends(get_state),
) -> SharedContextListResponse:
    query, count = select(SharedContextEntryModel), select(func.count()).select_from(SharedContextEntryModel)
    for column, value in ((SharedContextEntryModel.execution_id, execution_id),
                          (SharedContextEntryModel.author_agent, author_agent and author_agent.value),
                          (SharedContextEntryModel.topic, topic)):
        if value:
            query, count = query.where(column == value), count.where(column == value)
    async with state.db.session() as s:
        total = await s.scalar(count)
        rows = (await s.scalars(query.order_by(SharedContextEntryModel.created_at.desc()).limit(limit))).all()
        return SharedContextListResponse(entries=[context_entry(r) for r in rows], total=total or 0)


@router.post("", response_model=SharedContextEntry, status_code=201)
async def post_context(req: SharedContextCreateRequest, state: AppState = Depends(get_state)) -> SharedContextEntry:
    import json

    async with state.db.session() as s:
        if req.execution_id is not None and await s.get(ExecutionRunModel, req.execution_id) is None:
            raise HTTPException(404, "execution not found")
        redacted_content = state.scheduler.redactor.redact(req.content)

        if (
            req.task_id
            or req.recipient_agent
            or req.message_type
            or req.related_files
            or req.status
        ):
            payload = {
                "__msg__": True,
                "content": redacted_content,
                "task_id": req.task_id,
                "recipient_agent": req.recipient_agent.value if req.recipient_agent else None,
                "message_type": req.message_type,
                "related_files": req.related_files,
                "status": req.status,
            }
            stored_content = json.dumps(payload)
        else:
            stored_content = redacted_content

        row = SharedContextEntryModel(
            execution_id=req.execution_id,
            author_agent=req.author_agent.value,
            topic=req.topic,
            content=stored_content,
        )
        s.add(row)
        await s.commit()
        return context_entry(row)
