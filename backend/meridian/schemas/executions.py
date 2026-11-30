"""Execution run, step, usage and log schemas (API_CONTRACTS.md §3)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from meridian.schemas.enums import (
    AgentId,
    CostBasis,
    ExecutionMode,
    ExecutionStatus,
    StepStatus,
    StepType,
)
from meridian.schemas.reviews import ReviewRecord


class ExecutionStepSummary(BaseModel):
    """One step of an execution.

    Contract fields come first. ``step_index``, ``name``, ``output_summary`` and
    the per-step usage fields are dashboard-compatibility fields derived from
    the contract fields (see docs/API_COMPAT.md).
    """

    id: str
    execution_id: str
    step_order: int
    agent_id: AgentId
    step_type: StepType
    prompt: str
    status: StepStatus
    output_text: str | None = None
    exit_code: int | None = None
    error_message: str | None = None
    duration_ms: int | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    # dashboard compatibility
    step_index: int
    name: str
    output_summary: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    # Phase 3: OS process id of the step's CLI process and the CLI session id
    # (a follow-up instruction can resume that session).
    pid: int | None = None
    session_id: str | None = None
    model: str | None = None
    cost_basis: CostBasis | None = None
    reported_cost_usd: float | None = None


class ExecutionSummary(BaseModel):
    id: str
    task_id: str
    parent_execution_id: str | None = None
    task_title: str | None = None
    mode: ExecutionMode
    status: ExecutionStatus
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    steps: list[ExecutionStepSummary] = Field(default_factory=list)
    # ORC-01: pause stops dispatch of further steps; it does not suspend a CLI
    # process that is already running. These fields make that visible.
    active_step_ids: list[str] = Field(default_factory=list)
    lifecycle_note: str | None = None
    # Phase 3: permission profile and the human approval gate.
    permission_profile: str = "read_only"
    approval_reasons: list[str] = Field(default_factory=list)
    approved: bool = False
    parent_execution_id: str | None = None


class ExecutionUsageSummary(BaseModel):
    """Aggregated usage. ``estimated_cost_usd`` sums only ``estimated`` cost records;
    ``cost_bases`` lists every basis present so a partial total is never shown as exact."""

    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    duration_ms: int = 0
    cost_bases: list[CostBasis] = Field(default_factory=list)
    reported_cost_usd: float = 0.0  # CLI cost figures that are not spend (informational)


class ExecutionDetail(ExecutionSummary):
    reviews: list[ReviewRecord] = Field(default_factory=list)
    usage_summary: ExecutionUsageSummary = Field(default_factory=ExecutionUsageSummary)


class ExecutionListResponse(BaseModel):
    executions: list[ExecutionSummary]
    total: int


class ExecutionLogEntry(BaseModel):
    """A persisted, redacted log line. ``stream``/``timestamp``/``agent_id`` are
    dashboard-compatibility fields derived from ``source``/``created_at``/step."""

    id: int
    execution_id: str
    step_id: str | None = None
    seq: int
    level: str
    source: str
    message: str
    created_at: datetime
    # dashboard compatibility
    stream: Literal["stdout", "stderr", "system"]
    timestamp: datetime
    agent_id: AgentId | None = None


class ExecutionLogListResponse(BaseModel):
    logs: list[ExecutionLogEntry]
