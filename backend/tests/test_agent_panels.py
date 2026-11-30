"""Tests for multi-agent Command Center panel endpoints."""

import pytest


async def test_agent_panels_listing(paused_settings, client):
    res = await client.get("/api/v1/agents/panels")
    assert res.status_code == 200
    data = res.json()
    assert "panels" in data
    assert len(data["panels"]) == 3
    panel_map = {p["agent_id"]: p for p in data["panels"]}
    assert "claude" in panel_map
    assert "gemini" in panel_map
    assert "antigravity" in panel_map

    cpro = panel_map["claude"]
    assert cpro["name"] == "Claude Pro"
    assert cpro["cli_command"] == "cpro"
    assert "@" not in cpro["account"]  # no personal identifiers in code; labels come from local settings
    assert "claude-pro" in cpro["config_dir"]

    gemini = panel_map["gemini"]
    assert gemini["name"] == "Gemini-backed Claude Code"
    assert gemini["cli_command"] == "claude"
    assert "LiteLLM" in gemini["account"]
    assert gemini["config_dir"].startswith("~/.claude")

    agy = panel_map["antigravity"]
    assert agy["name"] == "Antigravity"
    assert agy["cli_command"] == "agy"
    assert "@" not in agy["account"]
    assert agy["status"] == "paused"


async def test_single_agent_panel(client):
    res = await client.get("/api/v1/agents/claude/panel")
    assert res.status_code == 200
    data = res.json()
    assert data["agent_id"] == "claude"
    assert data["status"] in ("idle", "ready", "running")


async def test_agent_ws_ticket(client):
    res = await client.post("/api/v1/agents/ws-ticket")
    assert res.status_code == 200
    data = res.json()
    assert "ticket" in data
    assert len(data["ticket"]) > 10


async def test_agent_instruction_endpoint(client):
    """A direct instruction is a normal scheduled task, visible in history."""
    from tests.conftest import wait_terminal

    res = await client.post("/api/v1/agents/claude/instruction", json={"instruction": "echo hello"})
    assert res.status_code == 201
    data = res.json()
    assert data["agent_id"] == "claude" and data["execution_id"] and data["task_id"]
    detail = await wait_terminal(client, data["execution_id"])
    assert detail["status"] == "completed"
    assert [s["agent_id"] for s in detail["steps"]] == ["claude"]


async def test_sensitive_direct_instruction_waits_for_approval(client):
    res = await client.post("/api/v1/agents/claude/instruction",
                            json={"instruction": "git commit the fix", "permission_profile": "workspace_edit"})
    assert res.status_code == 201 and res.json()["status"] == "waiting_for_approval"


async def test_antigravity_paused_guard(paused_settings, client):
    res = await client.post("/api/v1/agents/antigravity/instruction", json={"instruction": "echo hello"})
    assert res.status_code == 422
    assert "paused" in res.json()["detail"].lower()


async def test_unknown_agent_is_404(client):
    assert (await client.post("/api/v1/agents/nobody/instruction", json={"instruction": "x"})).status_code == 404
