"""Approval Center API (API_CONTRACTS.md §Approvals).

Decisions on execution-linked requests go through the scheduler, the same
single path as ``POST /executions/{id}/approve|reject``.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from meridian.api.serializers import approval_record
from meridian.api.state import AppState, get_state
from meridian.db.models import ExecutionRunModel
from meridian.orchestration.approvals import ApprovalError
from meridian.orchestration.scheduler import LifecycleError
from meridian.schemas.approvals import (
    ApprovalDecision,
    ApprovalListResponse,
    ApprovalRecord,
    ApprovalRequestCreate,
)
from meridian.schemas.enums import ApprovalStatus

router = APIRouter(prefix="/api/v1/approvals", tags=["approvals"])


def actor_of(request: Request) -> str:
    """The human identity behind an authenticated request.

    The bearer token is held only by the operator's own processes (the
    dashboard server and CLI tools), never by agents, so an authenticated
    caller is the operator. The client label is informational.
    """
    client = (request.headers.get("x-meridian-client") or "api").strip().lower()
    label = "dashboard" if client == "dashboard" else "api"
    return f"user:{label}"


@router.get("", response_model=ApprovalListResponse)
async def list_approvals(
    status: Optional[ApprovalStatus] = Query(None),
    execution_id: Optional[str] = Query(None, max_length=36),
    task_id: Optional[str] = Query(None, max_length=36),
    state: AppState = Depends(get_state),
) -> ApprovalListResponse:
    await state.scheduler.expire_approvals()
    rows = await state.approval_manager.list(status.value if status else None, execution_id, task_id)
    return ApprovalListResponse(approvals=[approval_record(r) for r in rows], total=len(rows),
                                pending_count=await state.approval_manager.pending_count())


@router.post("", response_model=ApprovalRecord, status_code=201)
async def create_approval_request(req: ApprovalRequestCreate, state: AppState = Depends(get_state)) -> ApprovalRecord:
    """Records a request for a human decision. It grants nothing by itself."""
    if req.execution_id:
        async with state.db.session() as s:
            run = await s.get(ExecutionRunModel, req.execution_id)
            if run is None:
                raise HTTPException(404, "execution not found")
            task_id = run.task_id
    else:
        task_id = req.task_id
    async with state.db.session() as s:
        row = state.approval_manager.new_request(
            s, operation_type=req.operation_type, description=req.description,
            requested_by=req.requested_by_agent, reasons=req.reasons or [req.operation_type],
            task_id=task_id, execution_id=req.execution_id, target_resource=req.target_resource,
        )
        await s.commit()
        return approval_record(row)


@router.get("/{approval_id}", response_model=ApprovalRecord)
async def get_approval(approval_id: str, state: AppState = Depends(get_state)) -> ApprovalRecord:
    await state.scheduler.expire_approvals()
    row = await state.approval_manager.get(approval_id)
    if row is None:
        raise HTTPException(404, "approval request not found")
    return approval_record(row)


@router.post("/{approval_id}/decision", response_model=ApprovalRecord)
async def submit_approval_decision(approval_id: str, decision: ApprovalDecision, request: Request,
                                   state: AppState = Depends(get_state)) -> ApprovalRecord:
    await state.scheduler.expire_approvals()
    actor = actor_of(request)
    try:
        row = await state.scheduler.decide(approval_id, decision.decision, actor, decision.note)
    except KeyError as exc:
        raise HTTPException(404, "approval request not found") from exc
    except ApprovalError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except LifecycleError as exc:
        raise HTTPException(409, str(exc)) from exc
    return approval_record(row)
