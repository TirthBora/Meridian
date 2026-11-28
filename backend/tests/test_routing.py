"""ADP-01: Gemini-backed routing resolution (registry first, explicit process
fallback, single source, allow-listed names only, no identity leakage).

A fake registry reader is injected; the real HKCU\\Environment is never written."""

import sys

import pytest

from meridian.adapters.claude_pro import ClaudeProAdapter
from meridian.adapters.executables import resolve_routing, user_scope_env
from meridian.adapters.gemini_backed import ROUTING_VARS, GeminiBackedClaudeAdapter
from tests.conftest import make_fake

REG_URL, REG_KEY = "http://localhost:4000", "sk-registry-key-0000000000"
PROC_URL, PROC_KEY = "http://127.0.0.1:4100", "sk-process-key-1111111111"


def reader(values):
    return lambda names: {k: v for k, v in values.items() if k in names}


def test_registry_only():
    r = resolve_routing(ROUTING_VARS, process_env={}, registry_reader=reader(
        {"ANTHROPIC_BASE_URL": REG_URL, "ANTHROPIC_API_KEY": REG_KEY}))
    assert r.source == "user-registry" and r.values == {"ANTHROPIC_BASE_URL": REG_URL, "ANTHROPIC_API_KEY": REG_KEY}


def test_process_only_fallback():
    r = resolve_routing(ROUTING_VARS, registry_reader=reader({}),
                        process_env={"ANTHROPIC_BASE_URL": PROC_URL, "ANTHROPIC_AUTH_TOKEN": PROC_KEY, "PATH": "x"})
    assert r.source == "process" and r.values == {"ANTHROPIC_BASE_URL": PROC_URL, "ANTHROPIC_AUTH_TOKEN": PROC_KEY}


def test_registry_wins_and_sources_are_never_mixed():
    r = resolve_routing(ROUTING_VARS, registry_reader=reader({"ANTHROPIC_BASE_URL": REG_URL}),
                        process_env={"ANTHROPIC_BASE_URL": PROC_URL, "ANTHROPIC_API_KEY": PROC_KEY})
    assert r.source == "user-registry"
    assert r.values == {"ANTHROPIC_BASE_URL": REG_URL}  # the process key is NOT paired with the registry URL


def test_key_without_url_in_either_source_is_not_used():
    r = resolve_routing(ROUTING_VARS, registry_reader=reader({"ANTHROPIC_API_KEY": REG_KEY}),
                        process_env={"ANTHROPIC_API_KEY": PROC_KEY})
    assert r.source == "none" and r.values == {}


def test_missing_everywhere():
    assert resolve_routing(ROUTING_VARS, registry_reader=reader({}), process_env={}).source == "none"


@pytest.mark.parametrize("names", [("CLAUDE_CONFIG_DIR",), ("ANTHROPIC_BASE_URL", "GH_TOKEN"), ("PATH",)])
def test_non_routing_names_are_blocked(names):
    with pytest.raises(ValueError, match="not routing variables"):
        resolve_routing(names, registry_reader=reader({}), process_env={})


def test_blocked_process_variables_never_ride_along():
    r = resolve_routing(ROUTING_VARS, registry_reader=reader({}), process_env={
        "ANTHROPIC_BASE_URL": PROC_URL, "CLAUDE_CONFIG_DIR": "C:/Users/x/.claude-pro", "CLAUDECODE": "1",
        "ANTHROPIC_MODEL": "claude-opus-5-5", "LITELLM_MASTER_KEY": "m"})
    assert set(r.values) == {"ANTHROPIC_BASE_URL"}


@pytest.mark.parametrize("url", ["ftp://host", "localhost:4000", "http://user:pw@localhost:4000", "http://"])
def test_bad_base_urls_are_refused(url):
    with pytest.raises(ValueError):
        resolve_routing(ROUTING_VARS, registry_reader=reader({}), process_env={"ANTHROPIC_BASE_URL": url})


def _gemini(settings, monkeypatch, registry_values, process_values):
    adapter = make_fake(GeminiBackedClaudeAdapter, settings)
    monkeypatch.setattr("meridian.adapters.executables.user_scope_env", reader(registry_values))
    monkeypatch.setattr(
        "meridian.adapters.gemini_backed.resolve_routing",
        lambda names: resolve_routing(names, registry_reader=reader(registry_values), process_env=process_values),
    )
    return adapter


def test_process_routing_reaches_only_the_gemini_launch_env(settings, monkeypatch):
    parent = {"ANTHROPIC_BASE_URL": PROC_URL, "ANTHROPIC_API_KEY": PROC_KEY,
              "CLAUDE_CONFIG_DIR": "C:/Users/x/.claude-pro", "CLAUDECODE": "1"}
    for k, v in parent.items():
        monkeypatch.setenv(k, v)
    gemini = _gemini(settings, monkeypatch, {}, parent)
    env = gemini.sanitizer.build_env(extra_env=gemini.extra_env())
    assert env["ANTHROPIC_BASE_URL"] == PROC_URL and env["ANTHROPIC_API_KEY"] == PROC_KEY
    assert "CLAUDE_CONFIG_DIR" not in env and "CLAUDECODE" not in env
    assert gemini.secret_literals() == [PROC_KEY]
    assert "routing from process" in gemini.auth_profile() and PROC_KEY not in gemini.auth_profile()

    cpro = make_fake(ClaudeProAdapter, settings)
    cpro_env = cpro.sanitizer.build_env(extra_env=cpro.extra_env())
    assert not any(k.startswith("ANTHROPIC_") for k in cpro_env)  # routing never leaks into Claude Pro
    assert cpro_env["CLAUDE_CONFIG_DIR"] == str(settings.cpro_config_dir)


def test_missing_routing_blocks_launch_with_clear_error(settings, monkeypatch):
    gemini = _gemini(settings, monkeypatch, {}, {})
    with pytest.raises(ValueError, match="routing not configured"):
        gemini.extra_env()


async def test_invalid_routing_degrades_probe_instead_of_crashing(settings, monkeypatch):
    gemini = _gemini(settings, monkeypatch, {"ANTHROPIC_BASE_URL": "http://user:pw@h:1"}, {})
    ok, detail = await gemini.health_check()
    assert not ok and "routing invalid" in detail and "pw" not in detail
    assert "routing invalid" in gemini.auth_profile()


@pytest.mark.skipif(sys.platform != "win32", reason="HKCU registry is Windows-only")
def test_real_registry_read_is_restricted_and_read_only():
    found = user_scope_env(ROUTING_VARS)
    assert set(found) <= set(ROUTING_VARS)
    assert resolve_routing(ROUTING_VARS, process_env={}).source in ("user-registry", "none")


@pytest.mark.skipif(sys.platform == "win32", reason="non-Windows behaviour")
def test_no_registry_off_windows():
    assert user_scope_env(ROUTING_VARS) == {}


async def test_api_exposes_source_but_never_routing_values(client, registry, settings, monkeypatch):
    gemini = _gemini(settings, monkeypatch, {}, {"ANTHROPIC_BASE_URL": PROC_URL, "ANTHROPIC_API_KEY": PROC_KEY})
    gemini.executable = registry.get("gemini").executable  # keep the fake CLI binary
    registry.register(gemini)
    body = (await client.post("/api/v1/agents/gemini/probe")).text
    assert "routing from process" in body and PROC_KEY not in body
