"""Pydantic schemas for agent metadata, discovery, and capability probing."""

from __future__ import annotations

from typing import List, Optional
from pydantic import BaseModel, Field

from meridian.schemas.enums import AgentHealth, AgentId


class AgentCapability(BaseModel):
    """A specific capability demonstrated by an agent adapter."""
    name: str = Field(..., description="Unique capability name, e.g. 'code', 'review', 'security'")
    description: str = Field(..., description="Explanation of capability")


class AgentSummary(BaseModel):
    """Detailed summary of an agent's current configuration and state."""
    id: AgentId = Field(..., description="Unique agent identifier")
    name: str = Field(..., description="Display name of the agent")
    role: str = Field(..., description="Primary architectural role")
    cli_command: str = Field(..., description="Host CLI executable invoked")
    cli_version: Optional[str] = Field(None, description="Discovered CLI version string")
    available: bool = Field(False, description="Whether CLI command is found on PATH and runnable")
    health: AgentHealth = Field(AgentHealth.UNAVAILABLE, description="Operational health status")
    branch: str = Field(..., description="Dedicated Git branch for this agent")
    worktree_path: str = Field(..., description="Path to isolated Git worktree")
    capabilities: List[str] = Field(default_factory=list, description="Demonstrated capability list")


class AgentListResponse(BaseModel):
    """Response envelope for GET /api/v1/agents."""
    agents: List[AgentSummary]


class AgentProbeRequest(BaseModel):
    """Optional parameters for agent CLI probe."""
    timeout_sec: int = Field(10, ge=1, le=60, description="Probe execution timeout")


class AgentProbeResponse(BaseModel):
    """Response for POST /api/v1/agents/{agent_id}/probe."""
    agent: AgentSummary
    probe_output: str
    exit_code: int
    duration_ms: float
