"""``execution_steps`` table (DATABASE_SCHEMA.md §4)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base, UTCDateTime, new_id

if TYPE_CHECKING:
    from meridian.db.models.execution_run import ExecutionRunModel


class ExecutionStepModel(Base):
    __tablename__ = "execution_steps"
    __table_args__ = (UniqueConstraint("execution_id", "step_order"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    execution_id: Mapped[str] = mapped_column(
        ForeignKey("execution_runs.id", ondelete="CASCADE"), index=True
    )
    step_order: Mapped[int] = mapped_column(Integer)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"))
    step_type: Mapped[str] = mapped_column(String(32))  # execute | review | synthesize
    prompt: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="pending", server_default="pending")
    output_text: Mapped[str | None] = mapped_column(Text)
    exit_code: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)  # documented addition
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    # CLI session id reported by the run; lets a follow-up instruction resume
    # the same CLI conversation (``--resume``) instead of resending context.
    session_id: Mapped[str | None] = mapped_column(String(64))
    # OS process id of the agent CLI while/after it ran (process-tree root).
    pid: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    execution: Mapped[ExecutionRunModel] = relationship(back_populates="steps")
