"""Structured, redacted, rotating application logs.

Every record is one JSON object per line in ``<home>/logs/meridian.jsonl``:
``ts, level, logger, category, message`` plus, when known, ``task_id,
execution_id, step_id, agent_id, pid, session_id`` and ``error``. A filter
runs the SecretRedactor over the message and every string field before the
record is written, so credentials never reach disk. Files rotate at 5 MB and
five generations are kept.
"""

from __future__ import annotations

import json
import logging
import logging.handlers
from datetime import datetime, timezone
from pathlib import Path

from meridian.security.redactor import SecretRedactor

CONTEXT_FIELDS = ("task_id", "execution_id", "step_id", "agent_id", "pid", "session_id", "category", "error")
LOG_FILE = "meridian.jsonl"
_HANDLER_NAME = "meridian-jsonl"


class RedactingFilter(logging.Filter):
    def __init__(self) -> None:
        super().__init__()
        self.redactor = SecretRedactor()

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = self.redactor.redact(record.getMessage())
        except Exception:  # noqa: BLE001 - a bad format string must not lose the record
            record.msg = self.redactor.redact(str(record.msg))
        record.args = None
        for name in CONTEXT_FIELDS:
            value = getattr(record, name, None)
            if isinstance(value, str):
                setattr(record, name, self.redactor.redact(value))
        if record.exc_info and record.exc_info[1] is not None:
            record.error = self.redactor.redact(f"{type(record.exc_info[1]).__name__}: {record.exc_info[1]}")
            record.exc_info = None
            record.exc_text = None
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        for name in CONTEXT_FIELDS:
            value = getattr(record, name, None)
            if value is not None:
                payload[name] = value
        payload.setdefault("category", record.name.removeprefix("meridian.") or "app")
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(home: Path, level: int = logging.INFO, max_bytes: int = 5_000_000,
                      backups: int = 5) -> Path:
    """Installs the JSONL handler on the ``meridian`` logger (idempotent)."""
    log_dir = Path(home) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / LOG_FILE
    root = logging.getLogger("meridian")
    for handler in list(root.handlers):
        if handler.get_name() == _HANDLER_NAME:
            if Path(getattr(handler, "baseFilename", "")) == path.resolve():
                return path
            root.removeHandler(handler)
            handler.close()
    handler = logging.handlers.RotatingFileHandler(path, maxBytes=max_bytes, backupCount=backups, encoding="utf-8")
    handler.set_name(_HANDLER_NAME)
    handler.addFilter(RedactingFilter())
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(min(root.level or level, level) if root.level else level)
    return path


def tail(home: Path, limit: int = 200, min_level: str | None = None) -> list[dict[str, object]]:
    """Last ``limit`` structured records (already redacted on write; redacted again here)."""
    path = Path(home) / "logs" / LOG_FILE
    if not path.is_file():
        return []
    order = {"debug": 10, "info": 20, "warning": 30, "error": 40, "critical": 50}
    floor = order.get((min_level or "debug").lower(), 10)
    redactor = SecretRedactor()
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        lines = fh.readlines()[-max(limit * 5, limit):]
    out: list[dict[str, object]] = []
    for line in lines:
        try:
            rec = json.loads(redactor.redact(line))
        except ValueError:
            continue
        if order.get(str(rec.get("level")), 0) >= floor:
            out.append(rec)
    return out[-limit:]
