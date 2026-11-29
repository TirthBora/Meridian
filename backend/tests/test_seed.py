"""Agent seeding: idempotent, transaction-neutral, preserves probe state."""

import pytest
from sqlalchemy import func, select

from meridian.db import migrate
from meridian.db.models import AgentModel
from meridian.db.seed import seed_agents
from meridian.db.session import Database


@pytest.fixture
async def db(tmp_path):
    url = "sqlite+aiosqlite:///" + (tmp_path / "s.db").as_posix()
    await migrate.upgrade_async(url)
    database = Database(url)
    yield database
    await database.dispose()


async def _count(db) -> int:
    async with db.session() as s:
        return await s.scalar(select(func.count()).select_from(AgentModel))


async def test_seed_does_not_commit_or_rollback(db, settings):
    async with db.session() as s:
        await seed_agents(s, settings)
        assert await _count(db) == 0  # invisible to other sessions until caller commits
        await s.rollback()
    assert await _count(db) == 0


async def test_seed_is_idempotent_and_maps_real_environments(db, settings):
    for _ in range(3):
        async with db.session() as s:
            await seed_agents(s, settings)
            await s.commit()
    async with db.session() as s:
        rows = {r.id: r for r in (await s.scalars(select(AgentModel))).all()}
    assert set(rows) == {"claude", "gemini", "antigravity"}
    assert rows["claude"].cli_command == "cpro"
    assert rows["gemini"].cli_command == "claude"
    assert rows["antigravity"].cli_command == "agy"


async def test_reseed_fixes_static_fields_but_keeps_probe_state(db, settings):
    async with db.session() as s:
        await seed_agents(s, settings)
        await s.commit()
    async with db.session() as s:
        row = await s.get(AgentModel, "claude")
        row.cli_command = "claude"  # stale value from the pre-correction mapping
        row.health, row.cli_version, row.available = "ready", "2.1.332", True
        await s.commit()
    async with db.session() as s:
        await seed_agents(s, settings)
        await s.commit()
    async with db.session() as s:
        row = await s.get(AgentModel, "claude")
        assert (row.cli_command, row.health, row.cli_version, row.available) == ("cpro", "ready", "2.1.332", True)
