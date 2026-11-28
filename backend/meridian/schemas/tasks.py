"""Task schemas for Meridian API."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from meridian.schemas.agents import AgentId
from meridian.schemas.executions import ExecutionMode, ExecutionStatus, ExecutionSummary


class TaskCreateRequest(BaseModel):
    """Request payload for POST /api/v1/tasks."""

    title: str = Field(..., min_length=1, max_length=256)
    prompt: str = Field(..., min_length=1)
    mode: ExecutionMode = ExecutionMode.SINGLE
    primary_agent: AgentId | None = None
    reviewer_agent: AgentId | None = None
    target_agents: list[AgentId] = Field(default_factory=list)
    auto_start: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class TaskSummary(BaseModel):
    """Summary representation of a task."""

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
    """Response payload for POST /api/v1/tasks."""

    task: TaskSummary
    execution: ExecutionSummary


class TaskListResponse(BaseModel):
    """Response payload for GET /api/v1/tasks."""

    tasks: list[TaskSummary]
    total: int
