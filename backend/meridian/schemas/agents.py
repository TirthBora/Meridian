"""Agent API schemas."""

from datetime import datetime

from pydantic import BaseModel, Field

from meridian.schemas.enums import AgentHealth, AgentId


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


class AgentListResponse(BaseModel):
    """Response for GET /api/v1/agents."""

    agents: list[AgentSummary]
