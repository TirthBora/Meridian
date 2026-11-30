"""Import, model registration, single-Base and async DB behaviour."""

import ast
import importlib
import pkgutil
from datetime import timezone
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import configure_mappers

import meridian
from meridian.db import migrate
from meridian.db.base import Base
from meridian.db.models import ExecutionRunModel, ReviewModel, TaskModel
from meridian.db.session import Database

EXPECTED_TABLES = {
    "agent_messages",
    "approvals",
    "memory_entries",
    "agents", "tasks", "execution_runs", "execution_steps", "execution_logs",
    "reviews", "usage_records", "shared_context_entries",
}


def test_every_module_imports():
    failures = []
    for mod in pkgutil.walk_packages(meridian.__path__, "meridian."):
        try:
            importlib.import_module(mod.name)
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{mod.name}: {exc!r}")
    assert failures == []


def test_all_documented_tables_registered_on_the_single_base():
    configure_mappers()
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_no_second_declarative_base_in_source():
    root = Path(meridian.__file__).parent
    offenders = []
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ClassDef) and any(
                getattr(b, "id", getattr(b, "attr", None)) == "DeclarativeBase" for b in node.bases
            ):
                offenders.append(f"{path.relative_to(root)}:{node.name}")
    assert offenders == ["db\\base.py:Base"] or offenders == ["db/base.py:Base"]


@pytest.fixture
async def db(tmp_path):
    url = "sqlite+aiosqlite:///" + (tmp_path / "m.db").as_posix()
    await migrate.upgrade_async(url)
    database = Database(url)
    yield database
    await database.dispose()


async def test_async_roundtrip_returns_timezone_aware_utc(db):
    async with db.session() as s:
        task = TaskModel(title="t", prompt="p", mode="single")
        s.add(task)
        await s.commit()
        task_id = task.id
    async with db.session() as s:
        loaded = await s.get(TaskModel, task_id)
        assert loaded.created_at.tzinfo == timezone.utc


async def test_db_check_rejects_self_review(db):
    async with db.session() as s:
        task = TaskModel(title="t", prompt="p", mode="single")
        s.add(task)
        await s.flush()
        run = ExecutionRunModel(task_id=task.id, mode="single")
        s.add(run)
        await s.flush()
        s.add(ReviewModel(execution_id=run.id, author_agent="claude", reviewer_agent="claude"))
        with pytest.raises(IntegrityError):
            await s.commit()


async def test_foreign_keys_are_enforced(db):
    async with db.session() as s:
        s.add(ExecutionRunModel(task_id="does-not-exist", mode="single"))
        with pytest.raises(IntegrityError):
            await s.commit()


async def test_deleting_task_cascades_to_runs(db):
    async with db.session() as s:
        task = TaskModel(title="t", prompt="p", mode="single")
        s.add(task)
        await s.flush()
        s.add(ExecutionRunModel(task_id=task.id, mode="single"))
        await s.commit()
        await s.delete(task)
        await s.commit()
        assert (await s.scalars(select(ExecutionRunModel))).all() == []
