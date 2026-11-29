"""Tasks (API_CONTRACTS.md §3)."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from meridian.api.serializers import execution_detail, task_summary
from meridian.api.state import AppState, get_state
from meridian.db.models import ExecutionRunModel, TaskModel
from meridian.orchestration.decomposer import PlanError
from meridian.schemas import TaskCreateRequest, TaskCreateResponse, TaskListResponse

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])


@router.post("", response_model=TaskCreateResponse, status_code=201)
async def create_task(req: TaskCreateRequest, state: AppState = Depends(get_state)) -> TaskCreateResponse:
    try:
        task_id, execution_id = await state.scheduler.create(req)
    except (PlanError, LookupError) as exc:
        raise HTTPException(422, str(exc)) from exc
    if req.auto_start:
        await state.scheduler.start(execution_id)
    async with state.db.session() as s:
        task = await s.get(TaskModel, task_id)
        run = await s.get(ExecutionRunModel, execution_id)
        return TaskCreateResponse(task=task_summary(task), execution=await execution_detail(s, run))


@router.get("", response_model=TaskListResponse)
async def list_tasks(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    state: AppState = Depends(get_state),
) -> TaskListResponse:
    async with state.db.session() as s:
        total = await s.scalar(select(func.count()).select_from(TaskModel))
        rows = (await s.scalars(select(TaskModel).order_by(TaskModel.created_at.desc())
                                .limit(limit).offset(offset))).all()
        return TaskListResponse(tasks=[task_summary(r) for r in rows], total=total or 0)
