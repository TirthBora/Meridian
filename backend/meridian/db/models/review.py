"""``reviews`` table (DATABASE_SCHEMA.md §6). reviewer_agent != author_agent is a DB CHECK."""

from __future__ import annotations

import json
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base, UTCDateTime, new_id, utc_now

if TYPE_CHECKING:
    from meridian.db.models.execution_run import ExecutionRunModel


class ReviewModel(Base):
    __tablename__ = "reviews"
    __table_args__ = (CheckConstraint("reviewer_agent != author_agent", name="independent_reviewer"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    execution_id: Mapped[str] = mapped_column(
        ForeignKey("execution_runs.id", ondelete="CASCADE"), index=True
    )
    step_id: Mapped[str | None] = mapped_column(
        ForeignKey("execution_steps.id", ondelete="SET NULL")
    )
    author_agent: Mapped[str] = mapped_column(String(32))
    reviewer_agent: Mapped[str] = mapped_column(String(32))
    decision: Mapped[str] = mapped_column(String(32), default="pending", server_default="pending")
    summary: Mapped[str] = mapped_column(Text, default="", server_default="")
    findings_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, onupdate=utc_now)

    execution: Mapped[ExecutionRunModel] = relationship(back_populates="reviews")

    @property
    def findings(self) -> list[dict[str, Any]]:
        try:
            value = json.loads(self.findings_json or "[]")
            return value if isinstance(value, list) else []
        except ValueError:
            return []

    @findings.setter
    def findings(self, value: list[dict[str, Any]]) -> None:
        self.findings_json = json.dumps(value)
