"""Execution run, step, and log schemas."""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

from meridian.schemas.agents import AgentId
from meridian.schemas.reviews import ReviewRecord


class ExecutionMode(str, Enum):
    """Supported orchestration execution modes."""

    SINGLE = "single"
    PARALLEL = "parallel"
    PIPELINE = "pipeline"
    CROSS_REVIEW = "cross_review"
    CONSENSUS = "consensus"


class ExecutionStatus(str, Enum):
    """Lifecycle status of a task or execution run."""

    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StepStatus(str, Enum):
    """Lifecycle status of an individual execution step."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class ExecutionStepSummary(BaseModel):
    """Individual step within an execution run."""

    id: str
    execution_id: str
    step_order: int
    agent_id: AgentId
    step_type: str
    prompt: str
    status: StepStatus
    output_text: str | None = None
    exit_code: int | None = None
    duration_ms: int | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class ExecutionSummary(BaseModel):
    """Execution run summary with its ordered steps."""

    id: str
    task_id: str
    mode: ExecutionMode
    status: ExecutionStatus
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime | None = None
    steps: list[ExecutionStepSummary] = Field(default_factory=list)


class ExecutionUsageSummary(BaseModel):
    """Aggregated token and cost usage for an execution run."""

    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    duration_ms: int = 0


class ExecutionDetail(ExecutionSummary):
    """Detailed execution view including reviews and usage summary."""

    reviews: list[ReviewRecord] = Field(default_factory=list)
    usage_summary: ExecutionUsageSummary = Field(default_factory=ExecutionUsageSummary)


class ExecutionListResponse(BaseModel):
    """Response for GET /api/v1/executions."""

    executions: list[ExecutionSummary]
    total: int


class ExecutionLogEntry(BaseModel):
    """Single log line emitted during an execution."""

    id: int
    execution_id: str
    step_id: str | None = None
    seq: int
    level: str
    source: str
    message: str
    created_at: datetime


class ExecutionLogListResponse(BaseModel):
    """Response for GET /api/v1/executions/{execution_id}/logs."""

    logs: list[ExecutionLogEntry]
