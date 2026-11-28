"""Alembic migrations, exercised on copies of databases."""

import shutil
import sqlite3

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine

import meridian.db.models  # noqa: F401
from meridian.db import migrate
from meridian.db.base import Base


def _url(path) -> str:
    return "sqlite+aiosqlite:///" + path.as_posix()


def _drift(path) -> list:
    engine = create_engine("sqlite:///" + path.as_posix())
    try:
        with engine.connect() as conn:
            return compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    finally:
        engine.dispose()


def test_upgrade_head_matches_models(tmp_path):
    db = tmp_path / "fresh.db"
    migrate.upgrade(_url(db))
    assert _drift(db) == []


def test_downgrade_and_reupgrade_on_a_copy(tmp_path):
    original = tmp_path / "original.db"
    migrate.upgrade(_url(original))
    copy = tmp_path / "copy.db"
    shutil.copy(original, copy)

    migrate.downgrade(_url(copy), "base")
    tables = {r[0] for r in sqlite3.connect(copy).execute("select name from sqlite_master where type='table'")}
    assert tables == {"alembic_version"}

    migrate.upgrade(_url(copy))
    assert _drift(copy) == []
    # The original was never touched.
    assert _drift(original) == []


def test_reupgrade_preserves_existing_data_on_a_copy(tmp_path):
    original = tmp_path / "populated.db"
    migrate.upgrade(_url(original))
    con = sqlite3.connect(original)
    con.execute("insert into tasks (id, title, prompt, mode, target_agents_json, metadata_json, status, created_at) "
                "values ('t1', 'keep me', 'p', 'single', '[]', '{}', 'pending', '2026-11-28 00:00:00')")
    con.commit()
    con.close()
    copy = tmp_path / "copy.db"
    shutil.copy(original, copy)

    migrate.upgrade(_url(copy))  # already at head: must be a no-op
    rows = sqlite3.connect(copy).execute("select id, title from tasks").fetchall()
    assert rows == [("t1", "keep me")]
