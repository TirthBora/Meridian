"""Pydantic schemas for inter-agent cross-reviews with invariant validation."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, model_validator

from meridian.schemas.enums import AgentId, ReviewDecision


class ReviewFinding(BaseModel):
    """Specific observation or defect identified during cross-review."""
    category: str = Field(..., description="e.g. security, logic, typing, style, performance")
    severity: str = Field(..., description="info | warning | error | critical")
    file_path: Optional[str] = Field(None, description="Affected file path if applicable")
    line_number: Optional[int] = Field(None, description="Affected line number if applicable")
    description: str = Field(..., description="Clear explanation of the finding")
    suggestion: Optional[str] = Field(None, description="Remediation suggestion")


class ReviewCreateRequest(BaseModel):
    """Request payload for submitting a cross-review."""
    execution_id: str = Field(..., description="Execution identifier")
    step_id: Optional[str] = Field(None, description="Optional step identifier")
    author_agent: AgentId = Field(..., description="Agent that produced the work")
    reviewer_agent: AgentId = Field(..., description="Independent agent conducting review")
    decision: ReviewDecision = Field(..., description="approved | changes_requested | rejected")
    summary: str = Field(..., min_length=1, description="Overview of review conclusions")
    findings: List[ReviewFinding] = Field(default_factory=list, description="Specific findings list")

    @model_validator(mode="after")
    def verify_independent_reviewer(self) -> ReviewCreateRequest:
        """Enforce core architectural invariant: reviewer cannot be the author."""
        if self.author_agent == self.reviewer_agent:
            raise ValueError(
                f"Cross-review invariant violation: reviewer_agent ({self.reviewer_agent}) "
                f"must not equal author_agent ({self.author_agent}). Self-reviews are forbidden."
            )
        return self


class ReviewRecord(BaseModel):
    """Complete cross-review record returned by API."""
    id: str
    execution_id: str
    step_id: Optional[str] = None
    author_agent: AgentId
    reviewer_agent: AgentId
    decision: ReviewDecision
    summary: str
    findings: List[ReviewFinding] = Field(default_factory=list)
    created_at: datetime


class ReviewListResponse(BaseModel):
    """Response envelope for GET /api/v1/reviews."""
    reviews: List[ReviewRecord]
    total: int
