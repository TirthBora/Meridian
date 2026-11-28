"""Agent schemas and shared enums."""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class AgentId(str, Enum):
    """Canonical agent identifiers."""

    CLAUDE = "claude"
    GEMINI = "gemini"
    ANTIGRAVITY = "antigravity"


class AgentHealth(str, Enum):
    """Live health state of an agent CLI."""

    READY = "ready"
    BUSY = "busy"
    UNAVAILABLE = "unavailable"
    DEGRADED = "degraded"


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
