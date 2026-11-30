"""``approvals`` table: the persistent, auditable human-approval gate.

One row per approval request. Rows are never deleted by Meridian; a decision
(approved / rejected / expired / superseded) is written once and is final, so
the table doubles as the approval audit history.
"""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base, UTCDateTime, new_id, utc_now


class ApprovalModel(Base):
    __tablename__ = "approvals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    execution_id: Mapped[str | None] = mapped_column(
        ForeignKey("execution_runs.id", ondelete="CASCADE"), index=True
    )
    operation_type: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(Text)
    target_resource: Mapped[str] = mapped_column(Text, default="", server_default="")
    reasons_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    risk: Mapped[str] = mapped_column(String(16), default="high", server_default="high")
    requested_by: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending", index=True)
    decided_by: Mapped[str | None] = mapped_column(String(64))
    decision_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, index=True)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    @property
    def reasons(self) -> list[str]:
        try:
            value = json.loads(self.reasons_json or "[]")
        except ValueError:
            return []
        return [str(v) for v in value] if isinstance(value, list) else []

    @reasons.setter
    def reasons(self, value: list[str]) -> None:
        self.reasons_json = json.dumps(list(value or []))
