"""Responses satisfy the dashboard's TypeScript types.

Required field lists transcribed from frontend/src/lib/types.ts on
agent/antigravity-frontend-dashboard at commit 0579fd0 (read via git, not from
the Antigravity worktree). Optional TS fields (``?``) are not required here.
If that file changes, update these lists and docs/API_COMPAT.md together.
"""

from tests.conftest import wait_terminal

TS_REQUIRED = {
    "HealthResponse": {"status", "service", "version", "meridian_home", "database"},
    "AgentSummary": {"id", "name", "role", "cli_command", "cli_version", "available", "health",
                     "branch", "worktree_path", "capabilities"},
    "TaskSummary": {"id", "title", "prompt", "mode", "status", "created_at"},
    "ExecutionStep": {"id", "execution_id", "step_index", "name", "agent_id", "status"},
    "ExecutionSummary": {"id", "task_id", "mode", "status", "started_at", "completed_at", "steps"},
    "ExecutionDetail": {"reviews"},
    "UsageSummary": {"input_tokens", "output_tokens", "estimated_cost_usd", "duration_ms"},
    "ExecutionLogEntry": {"seq", "execution_id", "stream", "message", "timestamp"},
    "StreamEvent": {"type", "payload", "timestamp"},
    "ReviewFinding": {"severity", "message"},
    "ReviewRecord": {"id", "execution_id", "step_id", "author_agent", "reviewer_agent", "decision",
                     "summary", "findings", "created_at"},
    "AgentAnalytics": {"agent_id", "executions", "input_tokens", "output_tokens", "estimated_cost_usd",
                       "avg_duration_ms", "success_rate"},
    "AnalyticsSummary": {"total_executions", "completed_executions", "failed_executions",
                         "total_input_tokens", "total_output_tokens", "total_estimated_cost_usd",
                         "avg_duration_ms", "by_agent"},
    "SharedContextEntry": {"id", "execution_id", "author_agent", "topic", "content", "created_at"},
}


def missing(obj: dict, type_name: str) -> set[str]:
    return TS_REQUIRED[type_name] - set(obj)


async def test_every_dashboard_type_is_satisfied(client):
    assert not missing((await client.get("/health")).json(), "HealthResponse")
    for agent in (await client.get("/api/v1/agents")).json()["agents"]:
        assert not missing(agent, "AgentSummary")

    created = (await client.post("/api/v1/tasks", json={"title": "t", "prompt": "p", "mode": "cross_review",
                                                        "primary_agent": "claude"})).json()
    assert not missing(created["task"], "TaskSummary")
    detail = await wait_terminal(client, created["execution"]["id"])
    assert not missing(detail, "ExecutionSummary") and not missing(detail, "ExecutionDetail")
    assert not missing(detail["usage_summary"], "UsageSummary")
    for step in detail["steps"]:
        assert not missing(step, "ExecutionStep")
    for review in detail["reviews"]:
        assert not missing(review, "ReviewRecord") and review["step_id"]
        for finding in review["findings"]:
            assert not missing(finding, "ReviewFinding")
            assert finding["severity"] in ("info", "warning", "error")

    for entry in (await client.get(f"/api/v1/executions/{detail['id']}/logs")).json()["logs"]:
        assert not missing(entry, "ExecutionLogEntry")
        assert entry["stream"] in ("stdout", "stderr", "system")

    stream = (await client.get(f"/api/v1/executions/{detail['id']}/stream")).text
    import json
    for line in stream.splitlines():
        if line.startswith("data: "):
            frame = json.loads(line[6:])
            assert not missing(frame, "StreamEvent")
            assert frame["type"] in ("log", "step_update", "execution_status", "heartbeat")

    summary = (await client.get("/api/v1/analytics/summary")).json()
    assert not missing(summary, "AnalyticsSummary")
    for agent in summary["by_agent"]:
        assert not missing(agent, "AgentAnalytics")

    entry = (await client.post("/api/v1/context", json={"execution_id": None, "author_agent": "claude",
                                                        "topic": "api", "content": "ready"})).json()
    assert not missing(entry, "SharedContextEntry")
