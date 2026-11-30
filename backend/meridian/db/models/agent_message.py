"""``agent_messages`` table: structured agent-to-agent communication.

Every message belongs to a task (and usually an execution / step), names its
sender and recipient (an agent id, ``meridian`` for the orchestrator, ``user``
for the human, or ``all``), and carries a MessageType. Content is redacted
before it is stored. Agents receive only a compact, relevant slice of these
messages in later prompts, never the full history.
"""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base, UTCDateTime, new_id, utc_now


class AgentMessageModel(Base):
    __tablename__ = "agent_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    execution_id: Mapped[str | None] = mapped_column(
        ForeignKey("execution_runs.id", ondelete="SET NULL"), index=True
    )
    step_id: Mapped[str | None] = mapped_column(ForeignKey("execution_steps.id", ondelete="SET NULL"))
    sender: Mapped[str] = mapped_column(String(32), index=True)
    recipient: Mapped[str] = mapped_column(String(32), index=True)
    message_type: Mapped[str] = mapped_column(String(32), index=True)
    content: Mapped[str] = mapped_column(Text)
    related_files_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    status: Mapped[str] = mapped_column(String(16), default="open", server_default="open")
    # Threading: a reply / response points at the message it answers.
    parent_message_id: Mapped[str | None] = mapped_column(
        ForeignKey("agent_messages.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, index=True)

    @property
    def related_files(self) -> list[str]:
        try:
            value = json.loads(self.related_files_json or "[]")
        except ValueError:
            return []
        return [str(v) for v in value] if isinstance(value, list) else []

    @related_files.setter
    def related_files(self, value: list[str]) -> None:
        self.related_files_json = json.dumps(list(value or [])[:200])
