"""SQLAlchemy ExecutionLog model storing streamed subprocess and system events."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional
from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from meridian.db.models.execution import ExecutionModel


class ExecutionLogModel(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """An event or line of output recorded during an execution run."""

    __tablename__ = "execution_logs"

    execution_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("executions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    step_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    sequence_seq: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True)
    agent_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    level: Mapped[str] = mapped_column(String(16), default="info", nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)

    execution: Mapped[ExecutionModel] = relationship("ExecutionModel", back_populates="logs")
