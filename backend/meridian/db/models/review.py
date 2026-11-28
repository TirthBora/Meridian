"""SQLAlchemy CrossReview model recording inter-agent evaluations."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Dict, List, Optional
from sqlalchemy import CheckConstraint, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from meridian.db.models.execution import ExecutionModel
    from meridian.db.models.step import StepModel


class ReviewModel(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A cross-review submitted by one agent evaluating another agent's work."""

    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint(
            "reviewer_agent != author_agent",
            name="ck_different_reviewer_agent",
        ),
    )

    execution_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("executions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    step_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("steps.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    author_agent: Mapped[str] = mapped_column(String(32), nullable=False)
    reviewer_agent: Mapped[str] = mapped_column(String(32), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    findings_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    execution: Mapped[ExecutionModel] = relationship("ExecutionModel", back_populates="reviews")
    step: Mapped[Optional[StepModel]] = relationship("StepModel", back_populates="reviews")

    @property
    def findings(self) -> List[Dict[str, Any]]:
        """Deserialize findings list from JSON."""
        try:
            return json.loads(self.findings_json)
        except Exception:
            return []

    @findings.setter
    def findings(self, val: List[Dict[str, Any]]) -> None:
        self.findings_json = json.dumps(val)
