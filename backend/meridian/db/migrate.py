"""Programmatic Alembic entry points and the startup migration policy (prepare_database)."""

from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND_DIR = Path(__file__).resolve().parents[2]


def alembic_config(url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.attributes["url"] = url
    return cfg


def upgrade(url: str, revision: str = "head") -> None:
    command.upgrade(alembic_config(url), revision)


def downgrade(url: str, revision: str) -> None:
    command.downgrade(alembic_config(url), revision)


async def upgrade_async(url: str, revision: str = "head") -> None:
    # env.py drives its own event loop, so run it off the caller's loop.
    await asyncio.to_thread(upgrade, url, revision)


class MigrationRefused(RuntimeError):
    """The database is in a state Meridian will not migrate automatically."""


class MigrationApprovalRequired(MigrationRefused):
    """A known, older revision: upgradable, but only with explicit approval."""


@dataclass
class MigrationReport:
    action: str  # "created" | "up-to-date" | "upgraded"
    from_revision: str | None
    to_revision: str
    backup: Path | None = None


def _sqlite_path(url: str) -> Path:
    prefix = "sqlite+aiosqlite:///"
    if not url.startswith(prefix):
        raise MigrationRefused("only SQLite databases are supported by the startup migration policy")
    return Path(url[len(prefix):])


def _inspect(db_path: Path) -> tuple[bool, str | None, set[str]]:
    """(managed by Alembic?, current revision or None, application tables), read-only."""
    if not db_path.exists() or db_path.stat().st_size == 0:
        return False, None, set()
    con = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        revision = None
        if "alembic_version" in tables:
            row = con.execute("select version_num from alembic_version").fetchone()
            revision = row[0] if row else None
        return "alembic_version" in tables, revision, tables - {"alembic_version", "sqlite_sequence"}
    finally:
        con.close()


def _backup(db_path: Path, backup_dir: Path, label: str) -> Path:
    """Consistent copy via SQLite's online backup API (safe with WAL)."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = backup_dir / f"meridian-{stamp}-before-{label}.db"
    src = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return target


def prepare_database(url: str, backup_dir: Path, approve: bool = True) -> MigrationReport:
    """Startup migration policy for new and existing databases.

    - new/empty file             -> create schema (upgrade to head)
    - at head                    -> nothing
    - known older revision       -> needs ``approve``; then back up (SQLite
                                    online backup) and upgrade. Without
                                    approval: refuse, database untouched
    - tables, no alembic table   -> refuse: a legacy/unmanaged database is never
                                    stamped, dropped or altered automatically
    - unknown (e.g. newer) rev   -> refuse: never downgrade or guess
    """
    db_path = _sqlite_path(url)
    script = ScriptDirectory.from_config(alembic_config(url))
    head = script.get_current_head()
    known = {rev.revision for rev in script.walk_revisions()}
    managed, current, tables = _inspect(db_path)

    if not managed and tables:
        raise MigrationRefused(
            f"{db_path.name} contains tables ({', '.join(sorted(tables)[:5])}...) but no Alembic "
            "revision; it was not created by this Meridian version. Move it aside (it is not "
            "modified) and start again to create a fresh database, or migrate it manually."
        )
    if current is not None and current not in known:
        raise MigrationRefused(
            f"{db_path.name} is at revision {current!r}, unknown to this Meridian version "
            "(probably created by newer code). Refusing to downgrade or modify it."
        )
    if current == head:
        return MigrationReport("up-to-date", current, head)
    if current is not None and not approve:
        raise MigrationApprovalRequired(
            f"{db_path.name} is at revision {current!r}; this Meridian version needs {head!r}. "
            "Upgrading an existing database requires your approval. A backup is taken first. "
            "Approve once with:  python -m meridian.db.migrate --approve   (from backend/), "
            "or start the backend with MERIDIAN_APPROVE_MIGRATIONS=1."
        )
    backup = None
    if current is not None or tables or (db_path.exists() and db_path.stat().st_size > 0):
        backup = _backup(db_path, backup_dir, f"rev-{current or 'none'}")
    upgrade(url)
    return MigrationReport("upgraded" if current else "created", current, head, backup)


async def prepare_database_async(url: str, backup_dir: Path, approve: bool = True) -> MigrationReport:
    return await asyncio.to_thread(prepare_database, url, backup_dir, approve)


def main(argv: list[str] | None = None) -> int:
    """``python -m meridian.db.migrate [--approve]``: show, or approve and apply, the upgrade."""
    import argparse

    from meridian.config import MeridianSettings

    parser = argparse.ArgumentParser(prog="python -m meridian.db.migrate")
    parser.add_argument("--approve", action="store_true", help="back up, then upgrade an existing database")
    args = parser.parse_args(argv)
    settings = MeridianSettings()
    settings.ensure_directories()
    url = settings.database_url
    db_path = _sqlite_path(url)
    head = ScriptDirectory.from_config(alembic_config(url)).get_current_head()
    _, current, _ = _inspect(db_path)
    print(f"database: {db_path}")
    print(f"current revision: {current}")
    print(f"required revision: {head}")
    if current == head:
        print("up to date; nothing to do")
        return 0
    if not args.approve:
        print("not applied. Re-run with --approve to back up and upgrade.")
        return 1
    report = prepare_database(url, settings.home / "backups" / "db", approve=True)
    print(f"{report.action}: {report.from_revision} -> {report.to_revision}; backup: {report.backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
