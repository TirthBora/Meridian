"""SQLAlchemy Task model representing high-level user and orchestrator requests."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Dict, List, Optional
from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meridian.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from meridian.db.models.execution import ExecutionModel


class TaskModel(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A task represents an engineering objective submitted to Meridian."""

    __tablename__ = "tasks"

    title: Mapped[str] = mapped_column(String(255), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    mode: Mapped[str] = mapped_column(String(32), default="single", nullable=False)
    primary_agent: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    reviewer_agent: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    target_agents_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)

    executions: Mapped[List[ExecutionModel]] = relationship(
        "ExecutionModel",
        back_populates="task",
        cascade="all, delete-orphan",
        order_by="ExecutionModel.created_at.desc()",
    )

    @property
    def target_agents(self) -> List[str]:
        """Deserialize target agents list from JSON."""
        try:
            return json.loads(self.target_agents_json)
        except Exception:
            return []

    @target_agents.setter
    def target_agents(self, val: List[str]) -> None:
        self.target_agents_json = json.dumps(val)

    @property
    def metadata_dict(self) -> Dict[str, Any]:
        """Deserialize metadata dict from JSON."""
        try:
            return json.loads(self.metadata_json)
        except Exception:
            return {}

    @metadata_dict.setter
    def metadata_dict(self, val: Dict[str, Any]) -> None:
        self.metadata_json = json.dumps(val)
