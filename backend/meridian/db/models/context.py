"""SQLAlchemy SharedContext model for inter-agent communication bus."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional
from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from meridian.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class SharedContextModel(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """An entry in the inter-agent shared context bus."""

    __tablename__ = "shared_context"

    execution_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    author_agent: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    topic: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)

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
