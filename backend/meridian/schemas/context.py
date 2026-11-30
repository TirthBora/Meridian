"""Shared context bus schemas (API_CONTRACTS.md §6)."""

from datetime import datetime

from pydantic import BaseModel, Field

from meridian.schemas.enums import AgentId


class SharedContextCreateRequest(BaseModel):
    execution_id: str | None = None
    task_id: str | None = None
    author_agent: AgentId
    recipient_agent: AgentId | None = None
    message_type: str | None = None
    topic: str = Field(..., min_length=1, max_length=128)
    content: str = Field(..., min_length=1, max_length=200_000)
    related_files: list[str] = Field(default_factory=list)
    status: str | None = None


class SharedContextEntry(BaseModel):
    id: str
    execution_id: str | None = None
    task_id: str | None = None
    author_agent: AgentId
    recipient_agent: AgentId | None = None
    message_type: str | None = None
    topic: str
    content: str
    related_files: list[str] = Field(default_factory=list)
    status: str | None = None
    created_at: datetime


class SharedContextListResponse(BaseModel):
    entries: list[SharedContextEntry]
    total: int
