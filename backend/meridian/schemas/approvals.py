"""Schemas for the persistent human approval gate (API_CONTRACTS.md §Approvals)."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from meridian.schemas.enums import ApprovalStatus

REQUESTERS = r"^(claude|gemini|antigravity|meridian)$"


class ApprovalRequestCreate(BaseModel):
    """A sensitive operation an agent or the orchestrator wants a human to authorise."""

    operation_type: str = Field(..., pattern=r"^[a-z_]{1,32}$",
                                description="git | delete | destructive | migration | auth | security | config | dependency | outside_worktree")
    description: str = Field(..., min_length=1, max_length=2000)
    requested_by_agent: str = Field(..., pattern=REQUESTERS)
    task_id: Optional[str] = Field(None, max_length=36)
    execution_id: Optional[str] = Field(None, max_length=36)
    target_resource: str = Field("", max_length=1000)
    reasons: list[str] = Field(default_factory=list, max_length=20)


class ApprovalDecision(BaseModel):
    decision: ApprovalStatus = Field(..., description="approved | rejected")
    note: Optional[str] = Field(None, max_length=1000)


class ApprovalRecord(BaseModel):
    id: str
    task_id: Optional[str] = None
    execution_id: Optional[str] = None
    operation_type: str
    description: str
    target_resource: str = ""
    reasons: list[str] = Field(default_factory=list)
    risk: str = "high"
    requested_by: str
    # Kept for API compatibility with the Phase 3 dashboard.
    requested_by_agent: str
    status: ApprovalStatus
    decided_by: Optional[str] = None
    decision_note: Optional[str] = None
    created_at: datetime
    expires_at: Optional[datetime] = None
    decided_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None


class ApprovalListResponse(BaseModel):
    approvals: list[ApprovalRecord]
    total: int
    pending_count: int
