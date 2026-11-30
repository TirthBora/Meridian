"""``execution_runs`` table (DATABASE_SCHEMA.md §3)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base, UTCDateTime, new_id, utc_now

if TYPE_CHECKING:
    from meridian.db.models.execution_log import ExecutionLogModel
    from meridian.db.models.execution_step import ExecutionStepModel
    from meridian.db.models.review import ReviewModel
    from meridian.db.models.task import TaskModel
    from meridian.db.models.usage_record import UsageRecordModel


class ExecutionRunModel(Base):
    __tablename__ = "execution_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    parent_execution_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    mode: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(
        String(32), default="pending", server_default="pending", index=True
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    permission_profile: Mapped[str] = mapped_column(String(32), default="read_only", server_default="read_only")
    sensitive_approved: Mapped[bool] = mapped_column(default=False, server_default="0")
    approval_reasons_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    approval_note: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)

    @property
    def approval_reasons(self) -> list[str]:
        import json
        try:
            val = json.loads(self.approval_reasons_json or "[]")
            return val if isinstance(val, list) else []
        except ValueError:
            return []

    @approval_reasons.setter
    def approval_reasons(self, value: list[str]) -> None:
        import json
        self.approval_reasons_json = json.dumps(list(value or []))

    task: Mapped[TaskModel] = relationship(back_populates="executions")
    steps: Mapped[list[ExecutionStepModel]] = relationship(
        back_populates="execution",
        cascade="all, delete-orphan",
        order_by="ExecutionStepModel.step_order",
    )
    logs: Mapped[list[ExecutionLogModel]] = relationship(
        back_populates="execution", cascade="all, delete-orphan", order_by="ExecutionLogModel.seq"
    )
    reviews: Mapped[list[ReviewModel]] = relationship(
        back_populates="execution", cascade="all, delete-orphan", order_by="ReviewModel.created_at"
    )
    usage_records: Mapped[list[UsageRecordModel]] = relationship(
        back_populates="execution", cascade="all, delete-orphan"
    )
