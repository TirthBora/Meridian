"""Shared fixtures. Every test gets its own MERIDIAN home, database and fake
agent worktrees under tmp_path; nothing touches ~/.meridian or real agents."""

from __future__ import annotations

import sys
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from meridian.adapters.antigravity import AntigravityAdapter
from meridian.adapters.claude_pro import ClaudeProAdapter
from meridian.adapters.gemini_backed import GeminiBackedClaudeAdapter
from meridian.adapters.process import ProcessRunner
from meridian.adapters.registry import AdapterRegistry
from meridian.config import MeridianSettings
from meridian.db.seed import AGENT_DEFINITIONS, worktree_for

FAKES = Path(__file__).parent / "fakes"
ROUTING_SECRET = "sk-test-routing-secret-0123456789"


class FakeClaudePro(ClaudeProAdapter):
    def executable(self) -> list[str]:
        return [sys.executable, str(FAKES / "fake_claude_cli.py")]


class FakeGeminiBacked(GeminiBackedClaudeAdapter):
    def executable(self) -> list[str]:
        return [sys.executable, str(FAKES / "fake_claude_cli.py")]

    def routing(self) -> dict[str, str]:
        return {"ANTHROPIC_BASE_URL": "http://127.0.0.1:9", "ANTHROPIC_API_KEY": ROUTING_SECRET}

    async def health_check(self):
        return True, "fake proxy"


class FakeAntigravity(AntigravityAdapter):
    def executable(self) -> list[str]:
        return [sys.executable, str(FAKES / "fake_agy_cli.py")]


FAKE_CLASSES = (FakeClaudePro, FakeGeminiBacked, FakeAntigravity)


@pytest.fixture
def settings(tmp_path: Path) -> MeridianSettings:
    s = MeridianSettings(
        home=tmp_path / "home",
        worktree_root=tmp_path / "worktrees",
        validate_workspaces=False,
        default_step_timeout_sec=30,
        cancel_grace_sec=1.0,
        cpro_config_dir=tmp_path / "fake-claude-pro-profile",
        allowed_hosts=["127.0.0.1", "localhost", "test", "testserver"],
        paused_agents=[],  # the existing suites exercise all three agents; pausing has its own tests
    )
    s.ensure_directories()
    for defn in AGENT_DEFINITIONS:
        worktree_for(defn, s).mkdir(parents=True, exist_ok=True)
    return s


def make_fake(cls, settings: MeridianSettings):
    defn = next(d for d in AGENT_DEFINITIONS if d.id == cls.agent_id)
    return cls(settings=settings, workspace=worktree_for(defn, settings), expected_branch=defn.branch,
               runner=ProcessRunner(grace_sec=settings.cancel_grace_sec))


@pytest.fixture
def registry(settings: MeridianSettings) -> AdapterRegistry:
    reg = AdapterRegistry(settings)
    for cls in FAKE_CLASSES:
        reg.register(make_fake(cls, settings))
    return reg


@pytest.fixture
async def app(settings, registry):
    from meridian.main import create_app

    application = create_app(settings, registry)
    async with application.router.lifespan_context(application):
        yield application


def api_token(settings: MeridianSettings) -> str:
    from meridian.security.token_store import read_token, token_path

    return read_token(token_path(settings.home))


@pytest.fixture
async def client(app, settings) -> AsyncIterator[httpx.AsyncClient]:
    """Authenticated client (as the dashboard's server side would be)."""
    headers = {"Authorization": f"Bearer {api_token(settings)}"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 headers=headers) as c:
        yield c


@pytest.fixture
async def anon(app) -> AsyncIterator[httpx.AsyncClient]:
    """Client without credentials."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def wait_terminal(client: httpx.AsyncClient, execution_id: str, timeout: float = 30.0) -> dict:
    import asyncio
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        detail = (await client.get(f"/api/v1/executions/{execution_id}")).json()
        if detail["status"] in ("completed", "failed", "cancelled", "interrupted"):
            app_state = client._transport.app.state.meridian  # type: ignore[attr-defined]
            if not app_state.scheduler.is_active(execution_id):
                return detail
        await asyncio.sleep(0.1)
    raise AssertionError(f"execution {execution_id} not terminal after {timeout}s")


@pytest.fixture
def paused_settings(settings: MeridianSettings) -> MeridianSettings:
    """The production default: Antigravity paused (quota unavailable)."""
    settings.paused_agents = ["antigravity"]
    return settings
