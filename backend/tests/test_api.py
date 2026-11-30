"""API contract tests against the real app, scheduler and adapters (fake CLIs)."""

import json
from pathlib import Path

import pytest

from tests.conftest import ROUTING_SECRET, wait_terminal


async def _task(client, **body):
    payload = {"title": "t", "prompt": "build api", "mode": "single", **body}
    response = await client.post("/api/v1/tasks", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


async def test_health_hides_absolute_home(client):
    body = (await client.get("/health")).json()
    assert body["status"] == "ok" and body["database"] == "connected"
    assert body["meridian_home"].startswith("~/") and str(Path.home()) not in json.dumps(body)


async def test_agents_listing_maps_real_environments_without_abs_paths(client):
    agents = {a["id"]: a for a in (await client.get("/api/v1/agents")).json()["agents"]}
    assert {k: v["cli_command"] for k, v in agents.items()} == {"claude": "cpro", "gemini": "claude", "antigravity": "agy"}
    assert all(a["worktree_path"].startswith("~/") for a in agents.values())
    assert str(Path.home()) not in json.dumps(agents)


async def test_probe_updates_agent(client):
    agent = (await client.post("/api/v1/agents/antigravity/probe")).json()
    assert agent["available"] and agent["health"] == "ready" and agent["last_probed_at"]
    assert agent["model"] is None and agent["model_verified"] is False
    deep = (await client.post("/api/v1/agents/claude/probe?deep=true")).json()
    assert deep["health"] == "ready" and deep["model"] == "fake-model" and deep["model_verified"]


async def test_single_task_runs_and_persists(client):
    created = await _task(client)
    assert created["execution"]["reviews"] == []  # ExecutionDetail shape
    detail = await wait_terminal(client, created["execution"]["id"])
    assert detail["status"] == "completed"
    step = detail["steps"][0]
    assert step["agent_id"] == "claude" and step["output_text"] == "done: build api"
    assert step["input_tokens"] == 100 and step["step_index"] == 1
    tasks = (await client.get("/api/v1/tasks")).json()
    assert tasks["total"] == 1 and tasks["tasks"][0]["status"] == "completed"


async def test_routing_picks_agent_when_none_given(client):
    created = await _task(client, title="dashboard page", prompt="build the frontend component")
    assert created["task"]["primary_agent"] == "antigravity"


async def test_cross_review_records_independent_review(client):
    created = await _task(client, mode="cross_review", primary_agent="claude")
    detail = await wait_terminal(client, created["execution"]["id"])
    assert [s["agent_id"] for s in detail["steps"]] == ["claude", "gemini"]
    [review] = detail["reviews"]
    assert (review["author_agent"], review["reviewer_agent"], review["decision"]) == ("claude", "gemini", "approved")
    assert review["step_id"] == detail["steps"][0]["id"]
    assert review["findings"][0]["file"] == "app.py" and review["findings"][0]["line"] == 3


async def test_parallel_runs_all_three_agents(client):
    detail = await wait_terminal(client, (await _task(client, mode="parallel"))["execution"]["id"])
    assert detail["status"] == "completed"
    assert {s["agent_id"] for s in detail["steps"]} == {"claude", "gemini", "antigravity"}


async def test_pipeline_failure_skips_dependants(client):
    created = await _task(client, mode="pipeline", prompt="[[FAIL]]", target_agents=["claude", "antigravity"])
    detail = await wait_terminal(client, created["execution"]["id"])
    assert detail["status"] == "failed"
    assert [s["status"] for s in detail["steps"]] == ["failed", "skipped"]


async def test_self_review_rejected_everywhere(client):
    response = await client.post("/api/v1/tasks", json={"title": "t", "prompt": "p", "mode": "cross_review",
                                                        "primary_agent": "gemini", "reviewer_agent": "gemini"})
    assert response.status_code == 422
    created = await _task(client)
    response = await client.post("/api/v1/reviews", json={"execution_id": created["execution"]["id"],
                                                          "author_agent": "claude", "reviewer_agent": "claude"})
    assert response.status_code == 422


async def test_manual_review_validates_step_author(client):
    detail = await wait_terminal(client, (await _task(client))["execution"]["id"])
    step_id = detail["steps"][0]["id"]
    bad = await client.post("/api/v1/reviews", json={"execution_id": detail["id"], "step_id": step_id,
                                                     "author_agent": "antigravity", "reviewer_agent": "gemini"})
    assert bad.status_code == 422
    good = await client.post("/api/v1/reviews", json={
        "execution_id": detail["id"], "step_id": step_id, "author_agent": "claude", "reviewer_agent": "antigravity",
        "decision": "changes_requested", "summary": "UI contract mismatch",
        "findings": [{"severity": "warning", "description": "legacy field names accepted", "file_path": "x.ts", "line_number": 1}]})
    assert good.status_code == 201
    review = good.json()
    finding = review["findings"][0]
    # legacy severity "warning" is normalised to the Phase 5 scale
    assert {k: finding[k] for k in ("severity", "message", "file", "line", "resolution")} == {
        "severity": "medium", "message": "legacy field names accepted", "file": "x.ts", "line": 1, "resolution": "open"}
    patched = await client.patch(f"/api/v1/reviews/{review['id']}", json={"decision": "approved"})
    assert patched.json()["decision"] == "approved"
    listed = (await client.get("/api/v1/reviews?reviewer_agent=antigravity")).json()
    assert listed["total"] == 1


async def test_logs_are_ordered_redacted_and_paginated(client):
    detail = await wait_terminal(client, (await _task(client, primary_agent="gemini", prompt="[[LEAK]]"))["execution"]["id"])
    logs = (await client.get(f"/api/v1/executions/{detail['id']}/logs")).json()["logs"]
    seqs = [entry["seq"] for entry in logs]
    assert seqs == sorted(seqs) == list(range(1, len(seqs) + 1))
    dump = json.dumps(logs) + json.dumps(detail)
    assert "ghp_" + "A" * 36 not in dump and ROUTING_SECRET not in dump
    assert {e["stream"] for e in logs} <= {"stdout", "stderr", "system"}
    later = (await client.get(f"/api/v1/executions/{detail['id']}/logs?after_seq=3")).json()["logs"]
    assert later[0]["seq"] == 4


async def test_cancel_kills_running_execution(client):
    created = await _task(client, prompt="[[SLEEP]]")
    execution_id = created["execution"]["id"]
    for _ in range(100):
        logs = (await client.get(f"/api/v1/executions/{execution_id}/logs")).json()["logs"]
        if any("GRANDCHILD" in e["message"] for e in logs):
            break
        import asyncio
        await asyncio.sleep(0.1)
    response = await client.post(f"/api/v1/executions/{execution_id}/cancel")
    assert response.status_code == 200
    detail = await wait_terminal(client, execution_id)
    assert detail["status"] == "cancelled" and detail["steps"][0]["status"] == "cancelled"
    again = await client.post(f"/api/v1/executions/{execution_id}/cancel")
    assert again.status_code == 409


async def test_pause_resume_and_retry(client):
    created = await _task(client, mode="pipeline", prompt="[[SLEEP]]", target_agents=["antigravity", "claude"])
    execution_id = created["execution"]["id"]
    p1 = await client.post(f"/api/v1/executions/{execution_id}/pause")
    p2 = await client.post(f"/api/v1/executions/{execution_id}/pause")
    r1 = await client.post(f"/api/v1/executions/{execution_id}/resume")
    assert p1.json()["status"] == "paused"
    assert p2.status_code == 409
    assert r1.json()["status"] in ("running", "queued")
    await client.post(f"/api/v1/executions/{execution_id}/cancel")
    await wait_terminal(client, execution_id)
    retried = (await client.post(f"/api/v1/executions/{execution_id}/retry")).json()
    assert retried["id"] != execution_id and retried["task_id"] == created["task"]["id"]
    await client.post(f"/api/v1/executions/{retried['id']}/cancel")
    await wait_terminal(client, retried["id"])
    assert (await client.post(f"/api/v1/executions/{execution_id}/start")).status_code == 409


async def test_manual_start_of_pending_execution(client):
    created = await _task(client, auto_start=False)
    assert created["execution"]["status"] == "pending"
    started = await client.post(f"/api/v1/executions/{created['execution']['id']}/start")
    assert started.json()["status"] in ("queued", "running")  # queued until a slot is free
    assert (await wait_terminal(client, created["execution"]["id"]))["status"] == "completed"


async def test_list_filters_and_404s(client):
    await wait_terminal(client, (await _task(client))["execution"]["id"])
    assert (await client.get("/api/v1/executions?status=completed")).json()["total"] == 1
    assert (await client.get("/api/v1/executions?mode=parallel")).json()["total"] == 0
    assert (await client.get("/api/v1/executions/nope")).status_code == 404
    assert (await client.get("/api/v1/executions/nope/logs")).status_code == 404
    assert (await client.post("/api/v1/executions/nope/cancel")).status_code == 404


async def test_analytics_counts_only_trustworthy_cost(client):
    await wait_terminal(client, (await _task(client, mode="parallel"))["execution"]["id"])
    summary = (await client.get("/api/v1/analytics/summary")).json()
    assert summary["total_executions"] == 1 and summary["completed_executions"] == 1
    assert summary["total_input_tokens"] == 100 + 100 + 50
    # No API-billed agent here: Claude Pro is subscription (figure kept as 'reported'),
    # Gemini's figure is unreliable, agy reports none. So no spend is summed at all.
    assert summary["total_estimated_cost_usd"] == 0
    assert summary["cost_is_partial"] is True
    by_agent = {a["agent_id"]: a for a in summary["by_agent"]}
    assert by_agent["claude"]["cost_bases"] == ["subscription"] and by_agent["claude"]["estimated_cost_usd"] == 0
    assert by_agent["claude"]["reported_cost_usd"] == pytest.approx(0.0123)
    assert by_agent["gemini"]["estimated_cost_usd"] == 0 and by_agent["gemini"]["cost_bases"] == ["unreliable"]
    assert by_agent["antigravity"]["cost_bases"] == ["unavailable"]
    assert by_agent["claude"]["success_rate"] == 1.0


async def test_shared_context_is_stored_redacted_and_fed_to_prompts(client):
    created = await _task(client, mode="pipeline", target_agents=["claude", "gemini"], auto_start=False)
    execution_id = created["execution"]["id"]
    note = await client.post("/api/v1/context", json={"execution_id": execution_id, "author_agent": "antigravity",
                                                      "topic": "ui", "content": "needs step_index; key ghp_" + "B" * 36})
    assert note.status_code == 201 and "ghp_" not in note.json()["content"]
    await client.post(f"/api/v1/executions/{execution_id}/start")
    detail = await wait_terminal(client, execution_id)
    assert "antigravity/ui: needs step_index" in detail["steps"][0]["prompt"]
    assert (await client.get(f"/api/v1/context?execution_id={execution_id}")).json()["total"] == 1
    assert (await client.post("/api/v1/context", json={"execution_id": "nope", "author_agent": "claude",
                                                       "topic": "x", "content": "y"})).status_code == 404


async def test_sse_stream_replays_backlog_and_ends_on_terminal(client):
    detail = await wait_terminal(client, (await _task(client))["execution"]["id"])
    response = await client.get(f"/api/v1/executions/{detail['id']}/stream")
    assert response.headers["content-type"].startswith("text/event-stream")
    frames = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    assert frames[-1]["type"] == "execution_status" and frames[-1]["payload"]["status"] == "completed"
    log_seqs = [f["payload"]["seq"] for f in frames if f["type"] == "log"]
    assert log_seqs == sorted(log_seqs) and len(log_seqs) >= 3
    assert all(set(f) == {"type", "payload", "timestamp"} for f in frames)
    resumed = await client.get(f"/api/v1/executions/{detail['id']}/stream", headers={"Last-Event-ID": str(log_seqs[-2])})
    resumed_seqs = [json.loads(l[6:])["payload"].get("seq") for l in resumed.text.splitlines()
                    if l.startswith("data: ") and '"type": "log"' in l]
    assert resumed_seqs == [log_seqs[-1]]


async def test_pause_reports_that_running_steps_continue(client):
    """ORC-01: pause stops dispatch, does not suspend the running CLI, and says so."""
    import asyncio

    created = await _task(client, mode="pipeline", prompt="[[SLEEP]]", target_agents=["claude", "gemini"])
    execution_id = created["execution"]["id"]
    for _ in range(100):
        detail = (await client.get(f"/api/v1/executions/{execution_id}")).json()
        if detail["active_step_ids"]:
            break
        await asyncio.sleep(0.1)
    running_step = detail["active_step_ids"][0]
    assert detail["lifecycle_note"] is None  # only explained while paused

    paused = (await client.post(f"/api/v1/executions/{execution_id}/pause")).json()
    assert paused["status"] == "paused" and paused["active_step_ids"] == [running_step]
    note = paused["lifecycle_note"]
    assert "will continue" in note and "does not suspend" in note and "cancel" in note
    await asyncio.sleep(0.5)
    still = (await client.get(f"/api/v1/executions/{execution_id}")).json()
    assert [s["status"] for s in still["steps"]] == ["running", "pending"]  # second step not dispatched

    resumed = (await client.post(f"/api/v1/executions/{execution_id}/resume")).json()
    assert resumed["lifecycle_note"] is None
    await client.post(f"/api/v1/executions/{execution_id}/cancel")
    final = await wait_terminal(client, execution_id)
    assert final["active_step_ids"] == [] and final["status"] == "cancelled"


async def test_cancel_immediately_after_retry_stops_the_new_run(client):
    """Regression: cancel arriving while a step is being prepared (before its
    process key is registered) used to miss it, leaving the run going."""
    created = await _task(client, prompt="[[SLEEP]]")
    first = created["execution"]["id"]
    await client.post(f"/api/v1/executions/{first}/cancel")
    await wait_terminal(client, first)
    for _ in range(5):
        retried = (await client.post(f"/api/v1/executions/{first}/retry")).json()
        response = await client.post(f"/api/v1/executions/{retried['id']}/cancel")
        assert response.status_code == 200
        detail = await wait_terminal(client, retried["id"], timeout=20)
        assert detail["status"] == "cancelled"
        assert all(s["status"] in ("cancelled", "skipped") for s in detail["steps"])
        first = retried["id"]
