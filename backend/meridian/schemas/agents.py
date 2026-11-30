"""Agent API schemas."""

from datetime import datetime

from pydantic import BaseModel, Field

from meridian.schemas.enums import AgentHealth, AgentId, PermissionProfile


class AgentSummary(BaseModel):
    """Agent metadata, identity and last probe status (API_CONTRACTS.md §2).

    ``worktree_path`` is a *display* path: the user's home directory is shown as
    ``~`` so absolute local machine paths are not exposed by the API.
    """

    id: AgentId
    name: str
    role: str
    cli_command: str
    cli_version: str | None = None
    available: bool = False
    health: AgentHealth = AgentHealth.UNAVAILABLE
    branch: str
    worktree_path: str
    capabilities: list[str] = Field(default_factory=list)
    last_probed_at: datetime | None = None
    # Identity (never secrets). model is None unless actually reported by the CLI.
    provider: str | None = None
    model: str | None = None
    model_verified: bool = False
    auth_profile: str | None = None
    health_detail: str | None = None
    paused: bool = False
    paused_reason: str | None = None


class AgentListResponse(BaseModel):
    """Response for GET /api/v1/agents."""

    agents: list[AgentSummary]


class AgentPanelState(BaseModel):
    """Real-time live status of an independent CLI agent panel."""

    agent_id: str
    name: str
    cli_command: str
    provider: str
    account: str
    config_dir: str | None = None
    worktree_path: str
    branch: str
    status: str = "idle"  # "idle" | "running" | "paused" | "stopped" | "error"
    pid: int | None = None
    session_id: str | None = None
    active_task_id: str | None = None
    active_task_title: str | None = None
    active_mode: str | None = None
    current_activity: str = "Idle"
    last_error: str | None = None
    recent_logs: list[dict[str, str]] = Field(default_factory=list)
    last_probed_at: str | None = None
    paused: bool = False
    paused_reason: str | None = None


class AgentPanelListResponse(BaseModel):
    panels: list[AgentPanelState]


class AgentInstructionRequest(BaseModel):
    """A direct instruction to one agent. It becomes a normal single-mode task (scheduler,
    approval gate, history), never an ungated side channel."""

    instruction: str = Field(..., min_length=1, max_length=20000)
    title: str | None = Field(None, max_length=200)
    permission_profile: PermissionProfile = PermissionProfile.READ_ONLY
    require_approval: bool = False
    # Continue this agent's most recent native CLI session (claude --resume).
    resume_session: bool = False
    # Deprecated (Phase 3 dashboard): a fresh session is the default now.
    reset_session: bool = False
    mode: str | None = "single"


class AgentInstructionResponse(BaseModel):
    agent_id: str
    task_id: str
    execution_id: str
    status: str
    resumed_session: bool = False


class TerminalLaunchResponse(BaseModel):
    status: str
    agent_id: str
    detail: str

