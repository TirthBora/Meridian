"""Adapter contract, per-environment isolation and stream parsing.

Parsing fixtures are lines recorded from the real CLIs on 2026-11-28.
"""

import json
import sys

import pytest

from meridian.adapters.antigravity import AntigravityAdapter
from meridian.adapters.base import BaseAgentAdapter, ParseState
from meridian.adapters.claude_pro import ClaudeProAdapter
from meridian.adapters.gemini_backed import GeminiBackedClaudeAdapter
from meridian.adapters.registry import ADAPTER_CLASSES
from meridian.schemas.enums import AgentId, CostBasis
from tests.conftest import ROUTING_SECRET, FakeAntigravity, FakeClaudePro, FakeGeminiBacked, make_fake

PARENT = {
    "CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "cli", "CLAUDE_CONFIG_DIR": "C:/Users/x/.claude-pro",
    "CLAUDE_PID": "1", "ANTHROPIC_BASE_URL": "http://parent", "ANTHROPIC_API_KEY": "sk-parent-key-0000000000",
}

CLAUDE_STREAM = [
    '{"type":"system","subtype":"init","cwd":"C:\\\\x","session_id":"7cd1","tools":["Bash"]}',
    '{"type":"system","subtype":"thinking_tokens","estimated_tokens":51,"session_id":"7cd1"}',
    '{"type":"assistant","message":{"id":"m","type":"message","role":"assistant","content":[{"type":"thinking","thinking":"..."}],"model":"gemini-3.8-flash"}}',
    '{"type":"assistant","message":{"id":"m","type":"message","role":"assistant","content":[{"type":"text","text":"MERIDIAN_ADAPTER_OK"}],"model":"gemini-3.8-flash"}}',
    '{"type":"result","subtype":"success","is_error":false,"result":"MERIDIAN_ADAPTER_OK","session_id":"7cd1","total_cost_usd":0.024784,'
    '"usage":{"input_tokens":11662,"cache_creation_input_tokens":0,"cache_read_input_tokens":0,"output_tokens":146}}',
]
AGY_STREAM = [
    '{"event":"init","conversation_id":"3826","init":{"cwd":"C:\\\\x","tools":["ask_permission"]}}',
    '{"event":"step_update","step_update":{"conversation_id":"3826","step_index":0,"state":"DONE","step_type":"user_input"}}',
    '{"event":"step_update","step_update":{"conversation_id":"3826","step_index":1,"state":"ACTIVE","step_type":"agent_response","text_delta":"MERIDIAN_ADAPTER_OK"}}',
    '{"event":"step_update","step_update":{"conversation_id":"3826","step_index":1,"state":"DONE","step_type":"agent_response","text_delta":"\\n"}}',
    '{"event":"result","result":{"conversation_id":"3826","status":"SUCCESS","response":"MERIDIAN_ADAPTER_OK\\n","duration_seconds":3.26,'
    '"num_turns":1,"usage":{"input_tokens":15292,"output_tokens":50,"thinking_tokens":38,"cache_read_tokens":0,"total_tokens":15342}}}',
]


@pytest.fixture
def parent_env(monkeypatch):
    for key, value in PARENT.items():
        monkeypatch.setenv(key, value)


def test_registry_maps_each_agent_to_its_own_adapter_class():
    assert ADAPTER_CLASSES == {
        AgentId.CLAUDE: ClaudeProAdapter,
        AgentId.GEMINI: GeminiBackedClaudeAdapter,
        AgentId.ANTIGRAVITY: AntigravityAdapter,
    }
    assert all(issubclass(c, BaseAgentAdapter) for c in ADAPTER_CLASSES.values())


def test_claude_pro_env_isolation(settings, parent_env):
    spec = make_fake(FakeClaudePro, settings).launch_spec("hi")
    assert spec.env["CLAUDE_CONFIG_DIR"] == str(settings.cpro_config_dir)
    assert not any(k.startswith(("ANTHROPIC_", "CLAUDECODE", "CLAUDE_CODE_", "CLAUDE_PID")) for k in spec.env)


def test_gemini_backed_env_isolation(settings, parent_env):
    spec = make_fake(FakeGeminiBacked, settings).launch_spec("hi")
    assert "CLAUDE_CONFIG_DIR" not in spec.env  # must not become Claude Pro
    assert spec.env["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:9"  # user-scope routing, not parent's
    assert spec.env["ANTHROPIC_API_KEY"] == ROUTING_SECRET
    assert not any(k.startswith(("CLAUDECODE", "CLAUDE_CODE_", "CLAUDE_PID")) for k in spec.env)
    assert spec.argv[-5:] == ["--model", "gemini-3.8-flash", "--effort", "high", "hi"]


def test_antigravity_env_isolation(settings, parent_env):
    spec = make_fake(FakeAntigravity, settings).launch_spec("hi")
    assert not any(k.startswith(("ANTHROPIC_", "CLAUDE")) for k in spec.env)
    assert spec.argv[-4:] == ["--output-format", "stream-json", "-p", "hi"]  # agy's -p takes a value


def test_each_agent_runs_in_its_own_worktree(settings):
    cwds = {cls.agent_id: make_fake(cls, settings).launch_spec("x").cwd for cls in (FakeClaudePro, FakeGeminiBacked, FakeAntigravity)}
    assert len(set(cwds.values())) == 3
    assert cwds[AgentId.CLAUDE].name == "claude-backend-orchestration"


def test_prompt_cannot_be_parsed_as_an_option(settings):
    assert make_fake(FakeClaudePro, settings).launch_spec("--dangerously-skip-permissions").argv[-1] == " --dangerously-skip-permissions"


def test_prompt_bounds(settings):
    adapter = make_fake(FakeClaudePro, settings)
    with pytest.raises(ValueError):
        adapter.launch_spec("   ")
    with pytest.raises(ValueError):
        adapter.launch_spec("x" * (settings.max_prompt_chars + 1))


def test_gemini_without_routing_refuses_to_launch(settings):
    adapter = make_fake(FakeGeminiBacked, settings)
    adapter.routing = lambda: {}  # type: ignore[method-assign]
    with pytest.raises(ValueError, match="routing not configured"):
        adapter.launch_spec("hi")


def _parse(adapter, lines):
    state, events = ParseState(), []
    for line in lines:
        events += adapter.parse_line(line, state)
    return state, events


def test_claude_code_parser_on_recorded_gemini_stream(settings):
    state, events = _parse(make_fake(FakeGeminiBacked, settings), CLAUDE_STREAM)
    assert state.result_seen and state.result_error is None
    assert state.final_text == "MERIDIAN_ADAPTER_OK"
    assert state.model == "gemini-3.8-flash"  # reported by the stream itself
    assert (state.usage.input_tokens, state.usage.output_tokens) == (11662, 146)
    assert state.usage.cost_basis == CostBasis.UNRELIABLE and state.usage.cost_usd == 0.0
    assert [e.kind for e in events] == ["status", "thinking", "text", "result"]


def test_claude_pro_cost_is_subscription_not_spend(settings):
    # Claude Pro is billed by subscription: the CLI's API-list-price figure is kept
    # as reported_cost_usd for information, and never counted as spend.
    state, _ = _parse(make_fake(FakeClaudePro, settings), CLAUDE_STREAM)
    assert state.usage.cost_basis == CostBasis.SUBSCRIPTION and state.usage.cost_usd == 0.0
    assert state.usage.reported_cost_usd == pytest.approx(0.024784)


def test_claude_code_parser_error_result(settings):
    line = json.dumps({"type": "result", "subtype": "error_max_turns", "is_error": True, "result": "x", "usage": {}})
    state, _ = _parse(make_fake(FakeClaudePro, settings), [line])
    assert state.result_error and "error_max_turns" in state.result_error


def test_agy_parser_on_recorded_stream(settings):
    state, events = _parse(make_fake(FakeAntigravity, settings), AGY_STREAM)
    assert state.final_text == "MERIDIAN_ADAPTER_OK\n" and state.session_id == "3826"
    assert state.model is None  # agy does not report a model: never invented
    assert (state.usage.input_tokens, state.usage.output_tokens, state.usage.thinking_tokens) == (15292, 50, 38)
    assert state.usage.cost_basis == CostBasis.UNAVAILABLE
    assert [e.kind for e in events if e.kind == "text"] == ["text", "text"]


def test_parsers_tolerate_garbage(settings):
    for cls in (FakeClaudePro, FakeAntigravity):
        state, _ = _parse(make_fake(cls, settings), ["not json", "{broken", "[]", ""])
        assert not state.result_seen


async def test_execute_end_to_end_with_fake_cli(settings):
    result = await make_fake(FakeClaudePro, settings).execute("hello", execution_key="k")
    assert result.success and result.output == "done: hello"
    assert result.model == "fake-model" and result.usage.input_tokens == 100


async def test_child_env_contains_no_parent_session(settings, parent_env):
    result = await make_fake(FakeGeminiBacked, settings).execute("[[ENV]]", execution_key="k")
    seen = json.loads(result.output)
    assert seen["CLAUDE_CONFIG_DIR"] is None
    assert seen["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:9"
    assert not any(k.upper().startswith(("CLAUDECODE", "CLAUDE_CODE_", "CLAUDE_PID")) for k in seen["keys"])


async def test_output_and_events_are_redacted_before_callbacks(settings):
    seen = []
    result = await make_fake(FakeGeminiBacked, settings).execute(
        "[[LEAK]]", execution_key="k", stream_callback=lambda e: seen.append(e.text))
    joined = result.output + "".join(seen)
    assert "ghp_" + "A" * 36 not in joined
    assert ROUTING_SECRET not in joined  # the loaded routing key, redacted as a literal
    assert "[REDACTED]" in result.output


async def test_failed_result_is_reported_as_failure(settings):
    result = await make_fake(FakeClaudePro, settings).execute("[[FAIL]]", execution_key="k")
    assert not result.success and "error_during_execution" in (result.error_message or "")


async def test_missing_executable_fails_cleanly(settings):
    adapter = make_fake(FakeClaudePro, settings)
    adapter.executable = lambda: [str(settings.home / "nope.exe")]  # type: ignore[method-assign]
    result = await adapter.execute("hi", execution_key="k")
    assert not result.success and "failed to start" in result.error_message


async def test_cheap_probe_uses_version_only(settings):
    probe = await make_fake(FakeAntigravity, settings).probe()
    assert probe.available and probe.model is None and not probe.model_verified


@pytest.mark.skipif(sys.platform != "win32", reason="Windows-specific path")
async def test_workspace_validation_blocks_wrong_branch(settings, tmp_path):
    import subprocess

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "agent/other", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t",
                    "commit", "-q", "--allow-empty", "-m", "init"], check=True)
    settings.validate_workspaces = True
    adapter = make_fake(FakeClaudePro, settings)
    adapter.workspace = repo
    result = await adapter.execute("hi", execution_key="k")
    assert not result.success and "expected 'agent/claude-backend-orchestration'" in result.error_message
    adapter.expected_branch = "agent/other"
    assert (await adapter.execute("hi", execution_key="k2")).success
    adapter.workspace = repo / "sub"
    adapter.workspace.mkdir()
    assert "not the top level" in (await adapter.execute("hi", execution_key="k3")).error_message
