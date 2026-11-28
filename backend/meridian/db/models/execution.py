"""SQLAlchemy Execution model representing an active or completed orchestration run."""

from __future__ import annotations

import json
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, List, Optional
from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from meridian.db.models.task import TaskModel
    from meridian.db.models.step import StepModel
    from meridian.db.models.review import ReviewModel
    from meridian.db.models.log import ExecutionLogModel
    from meridian.db.models.usage import TokenUsageModel


class ExecutionModel(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """An execution represents a concrete orchestration pass over a task."""

    __tablename__ = "executions"

    task_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    mode: Mapped[str] = mapped_column(String(32), default="single", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    context_data_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)

    task: Mapped[TaskModel] = relationship("TaskModel", back_populates="executions")
    steps: Mapped[List[StepModel]] = relationship(
        "StepModel",
        back_populates="execution",
        cascade="all, delete-orphan",
        order_by="StepModel.sequence_order.asc()",
    )
    reviews: Mapped[List[ReviewModel]] = relationship(
        "ReviewModel",
        back_populates="execution",
        cascade="all, delete-orphan",
        order_by="ReviewModel.created_at.asc()",
    )
    logs: Mapped[List[ExecutionLogModel]] = relationship(
        "ExecutionLogModel",
        back_populates="execution",
        cascade="all, delete-orphan",
        order_by="ExecutionLogModel.sequence_seq.asc()",
    )
    usage_records: Mapped[List[TokenUsageModel]] = relationship(
        "TokenUsageModel",
        back_populates="execution",
        cascade="all, delete-orphan",
    )

    @property
    def context_data(self) -> Dict[str, Any]:
        """Deserialize context dictionary from JSON."""
        try:
            return json.loads(self.context_data_json)
        except Exception:
            return {}

    @context_data.setter
    def context_data(self, val: Dict[str, Any]) -> None:
        self.context_data_json = json.dumps(val)
