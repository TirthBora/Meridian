"""Cross-reviews (API_CONTRACTS.md §4). reviewer != author is enforced at three
levels: request schema (422), here against the authored step, and a DB CHECK."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from meridian.api.serializers import review_record
from meridian.api.state import AppState, get_state
from meridian.db.models import ExecutionRunModel, ExecutionStepModel, ReviewModel
from meridian.schemas import (
    AgentId,
    ReviewCreateRequest,
    ReviewDecision,
    ReviewListResponse,
    ReviewRecord,
    ReviewUpdateRequest,
)

router = APIRouter(prefix="/api/v1/reviews", tags=["reviews"])


@router.get("", response_model=ReviewListResponse)
async def list_reviews(
    decision: ReviewDecision | None = None,
    reviewer_agent: AgentId | None = None,
    execution_id: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    state: AppState = Depends(get_state),
) -> ReviewListResponse:
    query, count = select(ReviewModel), select(func.count()).select_from(ReviewModel)
    for column, value in ((ReviewModel.decision, decision and decision.value),
                          (ReviewModel.reviewer_agent, reviewer_agent and reviewer_agent.value),
                          (ReviewModel.execution_id, execution_id)):
        if value:
            query, count = query.where(column == value), count.where(column == value)
    async with state.db.session() as s:
        total = await s.scalar(count)
        rows = (await s.scalars(query.order_by(ReviewModel.created_at.desc()).limit(limit).offset(offset))).all()
        return ReviewListResponse(reviews=[review_record(r) for r in rows], total=total or 0)


@router.post("", response_model=ReviewRecord, status_code=201)
async def create_review(req: ReviewCreateRequest, state: AppState = Depends(get_state)) -> ReviewRecord:
    async with state.db.session() as s:
        if await s.get(ExecutionRunModel, req.execution_id) is None:
            raise HTTPException(404, "execution not found")
        if req.step_id is not None:
            step = await s.get(ExecutionStepModel, req.step_id)
            if step is None or step.execution_id != req.execution_id:
                raise HTTPException(422, "step_id does not belong to execution_id")
            if step.agent_id != req.author_agent.value:
                raise HTTPException(422, f"step was authored by {step.agent_id}, not {req.author_agent.value}")
        row = ReviewModel(execution_id=req.execution_id, step_id=req.step_id,
                          author_agent=req.author_agent.value, reviewer_agent=req.reviewer_agent.value,
                          decision=req.decision.value, summary=req.summary)
        row.findings = [f.model_dump() for f in req.findings]
        s.add(row)
        await s.commit()
        return review_record(row)


@router.patch("/{review_id}", response_model=ReviewRecord)
async def update_review(review_id: str, req: ReviewUpdateRequest, state: AppState = Depends(get_state)) -> ReviewRecord:
    async with state.db.session() as s:
        row = await s.get(ReviewModel, review_id)
        if row is None:
            raise HTTPException(404, "review not found")
        if req.decision is not None:
            row.decision = req.decision.value
        if req.summary is not None:
            row.summary = req.summary
        if req.findings is not None:
            row.findings = [f.model_dump() for f in req.findings]
        await s.commit()
        await s.refresh(row)
        return review_record(row)
