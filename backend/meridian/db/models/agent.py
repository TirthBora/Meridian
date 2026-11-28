"""``agents`` table (DATABASE_SCHEMA.md §1)."""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base, UTCDateTime


class AgentModel(Base):
    __tablename__ = "agents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(256))
    cli_command: Mapped[str] = mapped_column(String(128))
    cli_version: Mapped[str | None] = mapped_column(String(128))
    available: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    health: Mapped[str] = mapped_column(String(32), default="unavailable", server_default="unavailable")
    branch: Mapped[str] = mapped_column(String(256))
    worktree_path: Mapped[str] = mapped_column(String(1024))
    capabilities_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    last_probed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    # Identity additions (documented in DATABASE_SCHEMA.md). Never secrets.
    provider: Mapped[str | None] = mapped_column(String(64))
    model: Mapped[str | None] = mapped_column(String(128))
    model_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    auth_profile: Mapped[str | None] = mapped_column(String(128))
    health_detail: Mapped[str | None] = mapped_column(Text)

    @property
    def capabilities(self) -> list[str]:
        try:
            value = json.loads(self.capabilities_json or "[]")
            return [str(v) for v in value] if isinstance(value, list) else []
        except ValueError:
            return []

    @capabilities.setter
    def capabilities(self, value: list[str]) -> None:
        self.capabilities_json = json.dumps(list(value))
