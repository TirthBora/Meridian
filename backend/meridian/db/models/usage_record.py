"""``usage_records`` table (DATABASE_SCHEMA.md §7).

Only figures a CLI actually reported are stored. ``cost_basis`` says whether
``estimated_cost_usd`` can be trusted at all (see CostBasis).
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base, UTCDateTime, new_id, utc_now

if TYPE_CHECKING:
    from meridian.db.models.execution_run import ExecutionRunModel


class UsageRecordModel(Base):
    __tablename__ = "usage_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    execution_id: Mapped[str] = mapped_column(
        ForeignKey("execution_runs.id", ondelete="CASCADE"), index=True
    )
    step_id: Mapped[str | None] = mapped_column(
        ForeignKey("execution_steps.id", ondelete="SET NULL")
    )
    agent_id: Mapped[str] = mapped_column(String(32), index=True)
    model: Mapped[str | None] = mapped_column(String(128))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    # documented additions
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cost_basis: Mapped[str] = mapped_column(
        String(16), default="unavailable", server_default="unavailable"
    )
    provider: Mapped[str | None] = mapped_column(String(64))
    # What the CLI itself printed as cost (e.g. Claude Code's API-list-price
    # figure for a Claude Pro run). Informational only: never summed as spend.
    reported_cost_usd: Mapped[float | None] = mapped_column(Float)

    execution: Mapped[ExecutionRunModel] = relationship(back_populates="usage_records")
