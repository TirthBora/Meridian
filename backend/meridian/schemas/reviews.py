"""Cross-review schemas with the independent-reviewer invariant."""

from datetime import datetime
from typing import Literal

from pydantic import AliasChoices, BaseModel, Field, model_validator

from meridian.schemas.enums import AgentId, ReviewDecision

SEVERITY_ALIASES = {"warning": "medium", "warn": "medium", "error": "high", "informational": "info",
                    "information": "info", "minor": "low", "major": "high", "blocker": "critical"}
SEVERITY_RANK = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}


class ReviewFinding(BaseModel):
    """A single review finding.

    Canonical shape matches the dashboard (``message``/``file``/``line``). The
    earlier backend field names (``description``/``file_path``/``line_number``)
    are still accepted on input for compatibility.
    """

    # Phase 5 severity scale (critical..info); the Phase 1-3 values warning/error are
    # still accepted on input and normalised (warning -> medium, error -> high).
    severity: Literal["critical", "high", "medium", "low", "info"] = "info"
    message: str = Field(..., min_length=1, validation_alias=AliasChoices("message", "description"))
    file: str | None = Field(None, validation_alias=AliasChoices("file", "file_path"))
    line: int | None = Field(None, ge=1, validation_alias=AliasChoices("line", "line_number"))
    category: str | None = None
    suggestion: str | None = None
    evidence: str | None = None
    impact: str | None = None
    reproduction: str | None = None
    recommendation: str | None = None
    # open -> accepted | rejected (author) -> fixed (author) -> verified | unresolved (reviewer)
    resolution: Literal["open", "accepted", "rejected", "fixed", "verified", "unresolved"] = "open"
    resolution_note: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalise_severity(cls, data):
        if isinstance(data, dict):
            sev = str(data.get("severity") or "info").lower()
            data = {**data, "severity": SEVERITY_ALIASES.get(sev, sev)}
        return data


def _check_independent(author: AgentId | None, reviewer: AgentId | None) -> None:
    if author is not None and reviewer is not None and author == reviewer:
        raise ValueError(
            f"reviewer_agent ({reviewer.value}) must not equal author_agent ({author.value}); "
            "self-review is forbidden"
        )


class ReviewCreateRequest(BaseModel):
    """POST /api/v1/reviews."""

    execution_id: str
    step_id: str | None = None
    author_agent: AgentId
    reviewer_agent: AgentId
    decision: ReviewDecision = ReviewDecision.PENDING
    summary: str = ""
    findings: list[ReviewFinding] = Field(default_factory=list)

    @model_validator(mode="after")
    def _independent(self) -> "ReviewCreateRequest":
        _check_independent(self.author_agent, self.reviewer_agent)
        return self


class ReviewUpdateRequest(BaseModel):
    """PATCH /api/v1/reviews/{review_id}. Agents cannot be changed after creation."""

    decision: ReviewDecision | None = None
    summary: str | None = None
    findings: list[ReviewFinding] | None = None


class ReviewRecord(BaseModel):
    id: str
    execution_id: str
    step_id: str | None = None
    author_agent: AgentId
    reviewer_agent: AgentId
    decision: ReviewDecision
    summary: str
    findings: list[ReviewFinding] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ReviewListResponse(BaseModel):
    reviews: list[ReviewRecord]
    total: int
