"""SQLAlchemy Step model representing discrete agent execution actions."""

from __future__ import annotations

import json
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, List, Optional
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from meridian.db.models.execution import ExecutionModel
    from meridian.db.models.review import ReviewModel


class StepModel(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A discrete unit of work executed by a specific agent within an execution."""

    __tablename__ = "steps"

    execution_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("executions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sequence_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    agent_id: Mapped[str] = mapped_column(String(32), nullable=False)
    step_type: Mapped[str] = mapped_column(String(32), default="generation", nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    output: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[Optional[float]] = mapped_column(nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    execution: Mapped[ExecutionModel] = relationship("ExecutionModel", back_populates="steps")
    reviews: Mapped[List[ReviewModel]] = relationship(
        "ReviewModel",
        back_populates="step",
        cascade="all, delete-orphan",
    )
