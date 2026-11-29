"""``tasks`` table (DATABASE_SCHEMA.md §2)."""

from __future__ import annotations

import json
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base, UTCDateTime, new_id, utc_now

if TYPE_CHECKING:
    from meridian.db.models.execution_run import ExecutionRunModel


class TaskModel(Base):
    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(256))
    prompt: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(32))
    primary_agent: Mapped[str | None] = mapped_column(String(32))
    reviewer_agent: Mapped[str | None] = mapped_column(String(32))
    target_agents_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    metadata_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    status: Mapped[str] = mapped_column(String(32), default="pending", server_default="pending")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)

    executions: Mapped[list[ExecutionRunModel]] = relationship(
        back_populates="task", cascade="all, delete-orphan", order_by="ExecutionRunModel.created_at"
    )

    @property
    def target_agents(self) -> list[str]:
        try:
            value = json.loads(self.target_agents_json or "[]")
            return [str(v) for v in value] if isinstance(value, list) else []
        except ValueError:
            return []

    @target_agents.setter
    def target_agents(self, value: list[str]) -> None:
        self.target_agents_json = json.dumps(list(value))

    @property
    def metadata_dict(self) -> dict[str, Any]:
        try:
            value = json.loads(self.metadata_json or "{}")
            return value if isinstance(value, dict) else {}
        except ValueError:
            return {}

    @metadata_dict.setter
    def metadata_dict(self, value: dict[str, Any]) -> None:
        self.metadata_json = json.dumps(value)
