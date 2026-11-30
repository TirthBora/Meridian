"""Read-only database integrity checks (used by diagnostics, backup and restore)."""

from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass, field
from pathlib import Path

from alembic.script import ScriptDirectory

from meridian.db import migrate

TABLES = ("agents", "tasks", "execution_runs", "execution_steps", "execution_logs", "reviews",
          "usage_records", "shared_context_entries", "agent_messages", "approvals", "memory_entries")


@dataclass
class IntegrityReport:
    path: str
    exists: bool
    ok: bool = False
    integrity: str = "not checked"
    foreign_key_violations: int = 0
    journal_mode: str | None = None
    revision: str | None = None
    head: str | None = None
    at_head: bool = False
    counts: dict[str, int] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def head_revision() -> str | None:
    return ScriptDirectory.from_config(migrate.alembic_config("sqlite+aiosqlite:///:memory:")).get_current_head()


def check(db_path: Path, quick: bool = False) -> IntegrityReport:
    """PRAGMA integrity/quick_check, foreign_key_check, revision and row counts. Never writes."""
    db_path = Path(db_path)
    report = IntegrityReport(path=str(db_path), exists=db_path.is_file(), head=head_revision())
    if not report.exists:
        report.problems.append("database file does not exist")
        return report
    con = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True, timeout=5)
    try:
        report.integrity = str(con.execute("PRAGMA quick_check" if quick else "PRAGMA integrity_check").fetchone()[0])
        report.foreign_key_violations = len(con.execute("PRAGMA foreign_key_check").fetchall())
        report.journal_mode = str(con.execute("PRAGMA journal_mode").fetchone()[0])
        tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        if "alembic_version" in tables:
            row = con.execute("select version_num from alembic_version").fetchone()
            report.revision = row[0] if row else None
        for name in TABLES:
            if name in tables:
                report.counts[name] = int(con.execute(f'select count(*) from "{name}"').fetchone()[0])  # noqa: S608 - fixed names
    except sqlite3.DatabaseError as exc:
        report.problems.append(f"database error: {exc}")
    finally:
        con.close()
    report.at_head = report.revision is not None and report.revision == report.head
    if report.integrity != "ok":
        report.problems.append(f"integrity check: {report.integrity}")
    if report.foreign_key_violations:
        report.problems.append(f"{report.foreign_key_violations} foreign-key violation(s)")
    if not report.at_head:
        report.problems.append(f"schema revision {report.revision} is not head {report.head}")
    report.ok = not report.problems
    return report
