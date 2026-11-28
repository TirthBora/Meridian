"""Pydantic schemas for the inter-agent shared context bus."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from meridian.schemas.enums import AgentId


class SharedContextCreate(BaseModel):
    """Payload to post an entry to the shared context bus."""
    execution_id: Optional[str] = Field(None, description="Linked execution if any")
    author_agent: AgentId = Field(..., description="Agent broadcasting the message")
    topic: str = Field(..., min_length=1, max_length=128, description="Topic slug, e.g. 'architecture', 'api-contract'")
    content: str = Field(..., min_length=1, description="Message body or context payload")
    metadata: Dict[str, Any] = Field(default_factory=dict)


class SharedContextEntry(BaseModel):
    """Context bus entry representation."""
    id: str
    execution_id: Optional[str] = None
    author_agent: AgentId
    topic: str
    content: str
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class SharedContextListResponse(BaseModel):
    """Response envelope for GET /api/v1/context."""
    entries: List[SharedContextEntry]
    total: int
