"""Shared context bus schemas (API_CONTRACTS.md §6)."""

from datetime import datetime

from pydantic import BaseModel, Field

from meridian.schemas.enums import AgentId


class SharedContextCreateRequest(BaseModel):
    execution_id: str | None = None
    author_agent: AgentId
    topic: str = Field(..., min_length=1, max_length=128)
    content: str = Field(..., min_length=1, max_length=200_000)


class SharedContextEntry(BaseModel):
    id: str
    execution_id: str | None = None
    author_agent: AgentId
    topic: str
    content: str
    created_at: datetime


class SharedContextListResponse(BaseModel):
    entries: list[SharedContextEntry]
    total: int
