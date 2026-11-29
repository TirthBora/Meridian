"""Startup migration policy for existing databases (prepare_database)."""

import hashlib
import shutil
import sqlite3

import pytest

from meridian.db import migrate
from meridian.db.migrate import MigrationRefused, prepare_database


def _url(path) -> str:
    return "sqlite+aiosqlite:///" + path.as_posix()


def _digest(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_new_database_is_created_without_backup(tmp_path):
    report = prepare_database(_url(tmp_path / "new.db"), tmp_path / "backups")
    assert report.action == "created" and report.backup is None
    assert not (tmp_path / "backups").exists()


def test_database_at_head_is_left_alone(tmp_path):
    db = tmp_path / "m.db"
    prepare_database(_url(db), tmp_path / "b")
    before = _digest(db)
    report = prepare_database(_url(db), tmp_path / "b")
    assert report.action == "up-to-date" and report.backup is None and _digest(db) == before


def test_database_behind_head_is_backed_up_before_upgrade(tmp_path):
    db = tmp_path / "m.db"
    migrate.upgrade(_url(db))
    migrate.downgrade(_url(db), "base")  # simulate an older schema state
    con = sqlite3.connect(db)
    con.execute("create table keep_me (x)")  # data that must survive in the backup
    con.execute("insert into keep_me values (42)")
    con.commit()
    con.close()
    report = prepare_database(_url(db), tmp_path / "backups")
    assert report.action == "created" or report.action == "upgraded"
    assert report.backup is not None and report.backup.exists()
    assert sqlite3.connect(report.backup).execute("select x from keep_me").fetchone() == (42,)
    assert prepare_database(_url(db), tmp_path / "backups").action == "up-to-date"


def test_legacy_unmanaged_database_is_refused_and_untouched(tmp_path):
    db = tmp_path / "legacy.db"
    con = sqlite3.connect(db)
    con.execute("create table executions (id text primary key)")  # pre-Alembic layout
    con.execute("insert into executions values ('old-run')")
    con.commit()
    con.close()
    before = _digest(db)
    with pytest.raises(MigrationRefused, match="no Alembic revision"):
        prepare_database(_url(db), tmp_path / "b")
    assert _digest(db) == before


def test_unknown_future_revision_is_refused_and_untouched(tmp_path):
    db = tmp_path / "future.db"
    migrate.upgrade(_url(db))
    con = sqlite3.connect(db)
    con.execute("update alembic_version set version_num = '9999_from_newer_code'")
    con.commit()
    con.close()
    before = _digest(db)
    with pytest.raises(MigrationRefused, match="unknown to this Meridian version"):
        prepare_database(_url(db), tmp_path / "b")
    assert _digest(db) == before


def test_policy_runs_on_a_copy_of_a_populated_database(tmp_path):
    original = tmp_path / "orig.db"
    migrate.upgrade(_url(original))
    con = sqlite3.connect(original)
    con.execute("insert into tasks (id, title, prompt, mode, target_agents_json, metadata_json, status, created_at) "
                "values ('t1', 'keep', 'p', 'single', '[]', '{}', 'pending', '2026-11-29 00:00:00')")
    con.commit()
    con.close()
    copy = tmp_path / "copy.db"
    shutil.copy(original, copy)
    assert prepare_database(_url(copy), tmp_path / "b").action == "up-to-date"
    assert sqlite3.connect(copy).execute("select title from tasks").fetchall() == [("keep",)]


async def test_app_refuses_to_start_on_a_legacy_database(settings, registry):
    from meridian.main import create_app

    db = settings.resolved_db_path
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db)
    con.execute("create table executions (id text)")
    con.commit()
    con.close()
    app = create_app(settings, registry)
    with pytest.raises(MigrationRefused):
        async with app.router.lifespan_context(app):
            pass
