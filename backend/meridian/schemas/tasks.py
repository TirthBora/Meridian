"""Task schemas (API_CONTRACTS.md §3)."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator

from meridian.schemas.enums import AgentId, ExecutionMode, ExecutionStatus, PermissionProfile
from meridian.schemas.executions import ExecutionDetail


class TaskCreateRequest(BaseModel):
    """POST /api/v1/tasks."""

    title: str = Field(..., min_length=1, max_length=256)
    prompt: str = Field(..., min_length=1, max_length=100_000)
    mode: ExecutionMode = ExecutionMode.SINGLE
    primary_agent: AgentId | None = None
    reviewer_agent: AgentId | None = None
    target_agents: list[AgentId] = Field(default_factory=list)
    auto_start: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)
    # read_only (default): agents analyse and answer, the CLI refuses file edits.
    # workspace_edit: implementing steps may edit their own worktree and run tests.
    permission_profile: PermissionProfile = PermissionProfile.READ_ONLY
    # cross_review only: author evaluates the review, fixes valid findings, re-tests.
    revise_after_review: bool = False
    # Force the human approval gate even if no sensitive operation is detected.
    require_approval: bool = False
    # cross_review + revise: bounded revise/verify rounds (each: author revises, reviewer verifies).
    review_rounds: int = Field(1, ge=1, le=3)
    # After workspace-edit steps Meridian itself runs the affected tests (no tokens spent) and a
    # failing run makes the execution fail: success is never reported over failing tests.
    verify_tests: bool = False

    @model_validator(mode="after")
    def _bounded_metadata(self) -> "TaskCreateRequest":
        import json

        if len(json.dumps(self.metadata, default=str)) > 16_000:
            raise ValueError("metadata is limited to 16 KB")
        return self

    @model_validator(mode="after")
    def _validate_mode(self) -> "TaskCreateRequest":
        if (
            self.reviewer_agent is not None
            and self.primary_agent is not None
            and self.reviewer_agent == self.primary_agent
        ):
            raise ValueError("reviewer_agent must differ from primary_agent")
        if len(set(self.target_agents)) != len(self.target_agents):
            raise ValueError("target_agents must not contain duplicates")
        return self


class TaskSummary(BaseModel):
    id: str
    title: str
    prompt: str
    mode: ExecutionMode
    primary_agent: AgentId | None = None
    reviewer_agent: AgentId | None = None
    target_agents: list[AgentId] = Field(default_factory=list)
    status: ExecutionStatus
    created_at: datetime


class TaskCreateResponse(BaseModel):
    """201 response. ``execution`` is a full ExecutionDetail (dashboard expects reviews[])."""

    task: TaskSummary
    execution: ExecutionDetail


class TaskListResponse(BaseModel):
    tasks: list[TaskSummary]
    total: int
