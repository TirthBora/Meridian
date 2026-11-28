"""Agent schemas and shared enums."""

from datetime import datetime
from pydantic import BaseModel, Field

from meridian.schemas.enums import AgentHealth, AgentId




class AgentSummary(BaseModel):
    """Agent metadata and probe status."""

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


class AgentListResponse(BaseModel):
    """Response for GET /api/v1/agents."""

    agents: list[AgentSummary]
