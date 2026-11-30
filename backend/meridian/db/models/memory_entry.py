"""``memory_entries`` table: persistent project-level engineering memory.

Entries are short curated summaries (decisions, ADRs, bugs, conventions,
review findings ...), not CLI transcripts. ``status`` separates verified facts
from proposals; ``git_commit`` records the code version an entry was written
against so retrieval can flag entries that may be outdated. An entry that is
replaced is marked ``superseded`` (never silently overwritten).
"""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base, UTCDateTime, new_id, utc_now


class MemoryEntryModel(Base):
    __tablename__ = "memory_entries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(300))
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="proposal", server_default="proposal", index=True)
    source_files_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    tags_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    author: Mapped[str] = mapped_column(String(32), default="user", server_default="user")
    source_task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"), index=True)
    source_execution_id: Mapped[str | None] = mapped_column(ForeignKey("execution_runs.id", ondelete="SET NULL"))
    git_commit: Mapped[str | None] = mapped_column(String(64))
    supersedes_id: Mapped[str | None] = mapped_column(ForeignKey("memory_entries.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, onupdate=utc_now)

    @staticmethod
    def _load(raw: str | None) -> list[str]:
        try:
            value = json.loads(raw or "[]")
        except ValueError:
            return []
        return [str(v) for v in value] if isinstance(value, list) else []

    @property
    def source_files(self) -> list[str]:
        return self._load(self.source_files_json)

    @source_files.setter
    def source_files(self, value: list[str]) -> None:
        self.source_files_json = json.dumps(list(value or []))

    @property
    def tags(self) -> list[str]:
        return self._load(self.tags_json)

    @tags.setter
    def tags(self, value: list[str]) -> None:
        self.tags_json = json.dumps(list(value or []))
