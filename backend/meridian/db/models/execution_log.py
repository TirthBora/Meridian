"""``execution_logs`` table (DATABASE_SCHEMA.md §5). Messages are stored redacted."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base, UTCDateTime, utc_now

if TYPE_CHECKING:
    from meridian.db.models.execution_run import ExecutionRunModel


class ExecutionLogModel(Base):
    __tablename__ = "execution_logs"
    __table_args__ = (UniqueConstraint("execution_id", "seq"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    execution_id: Mapped[str] = mapped_column(
        ForeignKey("execution_runs.id", ondelete="CASCADE"), index=True
    )
    step_id: Mapped[str | None] = mapped_column(
        ForeignKey("execution_steps.id", ondelete="SET NULL")
    )
    seq: Mapped[int] = mapped_column(Integer)
    level: Mapped[str] = mapped_column(String(16), default="info", server_default="info")
    source: Mapped[str] = mapped_column(String(16))  # scheduler | stdout | stderr | review
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)

    execution: Mapped[ExecutionRunModel] = relationship(back_populates="logs")
