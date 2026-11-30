"""Phase 4: persistent approvals (audit, identity, expiry, no bypass), permission flags,
session-id validation, env isolation, test-result honesty, recovery, logging, diagnostics,
DB integrity and backup/restore."""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from meridian.adapters.base import RunOptions
from meridian.adapters.claude_code import permission_args
from meridian.db import integrity
from meridian.db.models import ApprovalModel
from meridian.logging_setup import configure_logging, tail
from meridian.ops import backup
from meridian.orchestration.approvals import ApprovalError, ApprovalManager
from meridian.orchestration.scheduler import parse_test_results
from meridian.schemas.enums import ApprovalStatus, PermissionProfile
from meridian.security.env_sanitizer import EnvSanitizer
from tests.conftest import FakeClaudePro, FakeGeminiBacked, make_fake, wait_terminal

SENSITIVE = {"permission_profile": "workspace_edit", "prompt": "git commit the change"}


async def _task(client, **body):
    payload = {"title": "t", "prompt": "do it", "mode": "single", "primary_agent": "claude", **body}
    response = await client.post("/api/v1/tasks", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


async def _approvals(client, **params):
    return (await client.get("/api/v1/approvals", params=params)).json()


# ------------------------------------------------------------------ approvals
async def test_sensitive_task_creates_persistent_pending_approval(client):
    created = await _task(client, **SENSITIVE)
    eid = created["execution"]["id"]
    assert created["execution"]["status"] == "waiting_for_approval"
    listing = await _approvals(client, execution_id=eid)
    assert listing["pending_count"] == 1
    rec = listing["approvals"][0]
    assert rec["status"] == "pending" and rec["requested_by"] == "meridian" and rec["risk"] == "high"
    assert "git commit / merge / push" in rec["reasons"] and rec["task_id"] == created["task"]["id"]
    assert rec["expires_at"] is not None


async def test_decision_via_approval_center_starts_run_and_records_actor(client):
    eid = (await _task(client, **SENSITIVE))["execution"]["id"]
    aid = (await _approvals(client, execution_id=eid))["approvals"][0]["id"]
    res = await client.post(f"/api/v1/approvals/{aid}/decision", json={"decision": "approved", "note": "ok"},
                            headers={"X-Meridian-Client": "dashboard"})
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "approved" and res.json()["decided_by"] == "user:dashboard"
    # approving from the Approval Center starts the run (Phase 5 review finding #1)
    assert (await wait_terminal(client, eid))["status"] == "completed"
    assert (await client.post(f"/api/v1/executions/{eid}/start")).status_code == 409
    again = await client.post(f"/api/v1/approvals/{aid}/decision", json={"decision": "rejected"})
    assert again.status_code == 409  # decisions are final


async def test_execution_approve_route_uses_the_same_single_path(client):
    eid = (await _task(client, **SENSITIVE))["execution"]["id"]
    assert (await client.post(f"/api/v1/executions/{eid}/approve", json={"note": "go"})).status_code == 200
    rec = (await _approvals(client, execution_id=eid))["approvals"][0]
    assert rec["status"] == "approved" and rec["decided_by"].startswith("user")
    await wait_terminal(client, eid)
    # second approve on a no-longer-waiting run is refused
    assert (await client.post(f"/api/v1/executions/{eid}/approve")).status_code == 409


async def test_reject_only_while_waiting(client):
    created = await _task(client)
    eid = created["execution"]["id"]
    await wait_terminal(client, eid)
    assert (await client.post(f"/api/v1/executions/{eid}/reject")).status_code == 409
    detail = (await client.get(f"/api/v1/executions/{eid}")).json()
    assert detail["status"] == "completed"  # a finished run cannot be rewritten as cancelled


async def test_rejection_cancels_without_running(client):
    eid = (await _task(client, **SENSITIVE))["execution"]["id"]
    assert (await client.post(f"/api/v1/executions/{eid}/reject", json={"note": "no"})).status_code == 200
    detail = (await client.get(f"/api/v1/executions/{eid}")).json()
    assert detail["status"] == "cancelled" and all(s["status"] == "cancelled" for s in detail["steps"])
    assert (await _approvals(client, execution_id=eid))["approvals"][0]["status"] == "rejected"


async def test_start_refused_while_waiting(client):
    eid = (await _task(client, **SENSITIVE))["execution"]["id"]
    assert (await client.post(f"/api/v1/executions/{eid}/start")).status_code == 409


async def test_expired_approval_cancels_and_cannot_be_approved(client, app):
    eid = (await _task(client, **SENSITIVE))["execution"]["id"]
    db = app.state.meridian.db
    async with db.session() as s:
        row = (await s.execute(ApprovalModel.__table__.select().where(ApprovalModel.execution_id == eid))).first()
        await s.execute(ApprovalModel.__table__.update().where(ApprovalModel.id == row.id)
                        .values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1)))
        await s.commit()
    rec = (await _approvals(client, execution_id=eid))["approvals"][0]
    assert rec["status"] == "expired"
    assert (await client.get(f"/api/v1/executions/{eid}")).json()["status"] == "cancelled"
    assert (await client.post(f"/api/v1/approvals/{rec['id']}/decision", json={"decision": "approved"})).status_code == 409


async def test_agents_cannot_decide_and_requesters_cannot_self_approve(app):
    mgr: ApprovalManager = app.state.meridian.approval_manager
    async with app.state.meridian.db.session() as s:
        row = mgr.new_request(s, operation_type="git", description="merge", requested_by="claude")
        await s.commit()
    for actor in ("claude", "gemini", "meridian", "antigravity"):
        with pytest.raises(ApprovalError) as exc:
            await mgr.decide_standalone(row.id, ApprovalStatus.APPROVED, actor, None)
        assert exc.value.status_code == 403
    async with app.state.meridian.db.session() as s:
        own = mgr.new_request(s, operation_type="git", description="x", requested_by="user:api")
        await s.commit()
    with pytest.raises(ApprovalError):
        await mgr.decide_standalone(own.id, ApprovalStatus.APPROVED, "user:api", None)


async def test_standalone_agent_request_is_recorded_and_decided_by_human(client):
    res = await client.post("/api/v1/approvals", json={"operation_type": "git", "description": "merge agent branch",
                                                       "requested_by_agent": "gemini", "target_resource": "develop"})
    assert res.status_code == 201
    aid = res.json()["id"]
    assert (await client.post("/api/v1/approvals", json={"operation_type": "git", "description": "x",
                                                         "requested_by_agent": "user"})).status_code == 422
    decided = await client.post(f"/api/v1/approvals/{aid}/decision", json={"decision": "rejected", "note": "not now"})
    assert decided.json()["status"] == "rejected" and decided.json()["decided_by"] == "user:api"


async def test_approvals_survive_restart_and_waiting_runs_are_not_interrupted(settings, registry):
    from meridian.main import create_app
    import httpx

    from tests.conftest import api_token

    async def boot():
        application = create_app(settings, registry)
        return application, application.router.lifespan_context(application)

    app1, ctx1 = await boot()
    async with ctx1:
        headers = {"Authorization": f"Bearer {api_token(settings)}"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app1), base_url="http://test", headers=headers) as c:
            eid = (await _task(c, **SENSITIVE))["execution"]["id"]
    app2, ctx2 = await boot()
    async with ctx2:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app2), base_url="http://test", headers=headers) as c:
            assert (await c.get(f"/api/v1/executions/{eid}")).json()["status"] == "waiting_for_approval"
            assert (await _approvals(c, execution_id=eid))["approvals"][0]["status"] == "pending"
            assert (await c.post(f"/api/v1/executions/{eid}/approve")).status_code == 200
            assert (await wait_terminal(c, eid))["status"] == "completed"


async def test_retry_regates_a_forced_approval_task(client):
    eid = (await _task(client, require_approval=True))["execution"]["id"]
    await client.post(f"/api/v1/executions/{eid}/reject")
    retried = await client.post(f"/api/v1/executions/{eid}/retry")
    assert retried.status_code == 200
    assert retried.json()["status"] == "waiting_for_approval"  # Phase 3 bug: retry skipped the gate


async def test_follow_up_with_sensitive_edit_is_gated(client):
    eid = (await _task(client))["execution"]["id"]
    await wait_terminal(client, eid)
    res = await client.post(f"/api/v1/executions/{eid}/follow-up",
                            json={"agent_id": "claude", "instruction": "now git push it", "permission_profile": "workspace_edit"})
    assert res.status_code == 201
    new = (await client.get(f"/api/v1/executions/{res.json()['execution_id']}")).json()
    assert new["status"] == "waiting_for_approval"


async def test_client_metadata_cannot_inject_internal_flags(client, app):
    created = await _task(client, metadata={"_meridian": {"resume_session_id": "attacker-session-1"}, "x": 1})
    from meridian.db.models import TaskModel
    async with app.state.meridian.db.session() as s:
        task = await s.get(TaskModel, created["task"]["id"])
        assert "resume_session_id" not in task.metadata_dict["_meridian"] and task.metadata_dict["x"] == 1


# ------------------------------------------------------------- CLI boundaries
def test_permission_flags_per_profile():
    ro = permission_args(RunOptions())
    assert ro[:3] == ["--permission-mode", "dontAsk", "--settings"]
    deny = set(json.loads(ro[3])["permissions"]["deny"])
    for rule in ("Edit", "Write", "MultiEdit", "NotebookEdit", "Bash(git push *)", "PowerShell(git push *)",
                 "Bash(rm *)", "Bash(rm)", "PowerShell(Remove-Item *)", "Bash(git commit *)", "Read(~/.meridian/auth/**)",
                 "Read(~/.claude/.credentials.json)", "Read(~/.claude-pro/.credentials.json)", "Bash(cat *.env*)",
                 "PowerShell(Get-Content *.env*)"):
        assert rule in deny, rule
    edit = json.loads(permission_args(RunOptions(permission_profile=PermissionProfile.WORKSPACE_EDIT))[3])["permissions"]
    assert "Bash(git commit *)" in edit["deny"] and "Bash(python -m pytest *)" in edit["allow"]
    approved = json.loads(permission_args(RunOptions(permission_profile=PermissionProfile.WORKSPACE_EDIT,
                                                     sensitive_approved=True))[3])["permissions"]
    assert "Bash(git commit *)" in approved["allow"] and "Bash(git push *)" in approved["deny"]
    assert "Bash(git reset *)" in approved["deny"]


def test_antigravity_refuses_unenforceable_workspace_edit(settings):
    from tests.conftest import FakeAntigravity

    with pytest.raises(ValueError):
        make_fake(FakeAntigravity, settings).build_args("x", RunOptions(permission_profile=PermissionProfile.WORKSPACE_EDIT))


async def test_concurrent_start_launches_exactly_one_run(client, app):
    import asyncio

    created = await _task(client, auto_start=False)
    eid = created["execution"]["id"]
    results = await asyncio.gather(*(client.post(f"/api/v1/executions/{eid}/start") for _ in range(5)))
    assert sorted(r.status_code for r in results) == [200, 409, 409, 409, 409]
    detail = await wait_terminal(client, eid)
    assert detail["status"] == "completed" and len(detail["steps"]) == 1


async def test_expired_request_via_execution_route_is_409_not_500(client, app):
    eid = (await _task(client, **SENSITIVE))["execution"]["id"]
    async with app.state.meridian.db.session() as s:
        await s.execute(ApprovalModel.__table__.update().where(ApprovalModel.execution_id == eid)
                        .values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1)))
        await s.commit()
    res = await client.post(f"/api/v1/executions/{eid}/approve")
    assert res.status_code == 409
    assert (await client.get(f"/api/v1/executions/{eid}")).json()["status"] == "cancelled"


async def test_follow_up_inherits_forced_approval(client):
    eid = (await _task(client, require_approval=True))["execution"]["id"]
    await client.post(f"/api/v1/executions/{eid}/approve")
    await wait_terminal(client, eid)
    res = await client.post(f"/api/v1/executions/{eid}/follow-up", json={"agent_id": "claude", "instruction": "summarise"})
    new = (await client.get(f"/api/v1/executions/{res.json()['execution_id']}")).json()
    assert new["status"] == "waiting_for_approval"


async def test_concurrent_standalone_decisions_only_one_wins(client):
    import asyncio

    aid = (await client.post("/api/v1/approvals", json={"operation_type": "git", "description": "merge",
                                                        "requested_by_agent": "claude"})).json()["id"]
    results = await asyncio.gather(
        client.post(f"/api/v1/approvals/{aid}/decision", json={"decision": "approved"}),
        client.post(f"/api/v1/approvals/{aid}/decision", json={"decision": "rejected"}),
    )
    assert sorted(r.status_code for r in results) == [200, 409]
    final = (await client.get(f"/api/v1/approvals/{aid}")).json()
    winner = next(r for r in results if r.status_code == 200).json()
    assert final["status"] == winner["status"]


def test_backup_manifest_cannot_point_outside(settings, tmp_path):
    snap = tmp_path / "evil"
    snap.mkdir()
    (snap / "manifest.json").write_text(json.dumps({"database": {"file": "../../other.db", "sha256": "x"}}))
    v = backup.verify_backup(snap)
    assert not v.ok and "unexpected database file name" in v.problems[0]


def test_backend_probe_maps_wildcard_host(settings, monkeypatch):
    seen = {}

    def fake_conn(addr, timeout):
        seen["addr"] = addr
        raise OSError("closed")

    monkeypatch.setattr(backup.socket, "create_connection", fake_conn)
    settings.host = "0.0.0.0"
    backup._backend_listening(settings)
    assert seen["addr"][0] == "127.0.0.1"


@pytest.mark.parametrize("bad", ["--dangerously-skip-permissions", "-x", "../../etc", "a b", "short", "x" * 80])
def test_resume_session_id_is_validated(bad):
    with pytest.raises(ValueError):
        RunOptions(resume_session_id=bad)
    RunOptions(resume_session_id="3f2a9c1e-0b7d-4e55-9a10-1c2d3e4f5a6b")


def test_profiles_are_isolated(settings, monkeypatch):
    parent = {"PATH": "x", "ANTHROPIC_BASE_URL": "http://127.0.0.1:4000", "ANTHROPIC_AUTH_TOKEN": "sk-leak-123456",
              "CLAUDE_CONFIG_DIR": "/elsewhere", "MERIDIAN_API_TOKEN": "t" * 20, "CLAUDECODE": "1"}
    env = EnvSanitizer().build_env(parent, make_fake(FakeClaudePro, settings).extra_env())
    assert "ANTHROPIC_BASE_URL" not in env and "ANTHROPIC_AUTH_TOKEN" not in env and "MERIDIAN_API_TOKEN" not in env
    assert env["CLAUDE_CONFIG_DIR"] == str(settings.cpro_config_dir)
    gemini = make_fake(FakeGeminiBacked, settings)
    monkeypatch.setattr(type(gemini), "routing", lambda self: {"ANTHROPIC_BASE_URL": "http://127.0.0.1:4000"})
    genv = EnvSanitizer().build_env(parent, gemini.extra_env())
    assert "CLAUDE_CONFIG_DIR" not in genv and genv["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:4000"
    assert "ANTHROPIC_AUTH_TOKEN" not in genv  # only what the adapter resolved, never inherited


# ------------------------------------------------------------ result honesty
def test_test_results_are_parsed_never_fabricated():
    assert parse_test_results("I wrote tests for the parser.") is None
    assert parse_test_results("All good, the tests should pass") is None
    assert parse_test_results("ran it\n===== 12 passed, 1 skipped in 3.2s =====") == "===== 12 passed, 1 skipped in 3.2s ====="
    assert "2 failed" in parse_test_results("## Test results\npytest -q: 2 failed, 9 passed\n## Next\nx")


# ------------------------------------------------------- observability / ops
def test_structured_logs_are_json_redacted_and_rotating(tmp_path):
    path = configure_logging(tmp_path)
    log = logging.getLogger("meridian.test")
    log.warning("token ghp_%s leaked", "A" * 36, extra={"execution_id": "e1", "agent_id": "claude", "pid": 42})
    for h in logging.getLogger("meridian").handlers:
        h.flush()
    rec = tail(tmp_path, 5)[-1]
    assert rec["execution_id"] == "e1" and rec["agent_id"] == "claude" and rec["pid"] == 42
    assert "ghp_" not in path.read_text(encoding="utf-8") and "[REDACTED]" in rec["message"]
    handler = next(h for h in logging.getLogger("meridian").handlers if h.get_name() == "meridian-jsonl")
    assert handler.maxBytes > 0 and handler.backupCount >= 3


async def test_diagnostics_health_never_invokes_paused_agent(paused_settings, client):
    data = (await client.get("/api/v1/diagnostics/health")).json()
    comps = {c["name"]: c for c in data["components"]}
    assert comps["agent:antigravity"]["status"] == "paused"
    assert comps["database"]["status"] == "healthy"
    assert {"backend", "process_manager", "websocket", "worktrees", "approvals"} <= set(comps)


async def test_diagnostic_export_is_redacted(client, app):
    created = await _task(client, prompt="[[LEAK]]")
    await wait_terminal(client, created["execution"]["id"])
    res = await client.get("/api/v1/diagnostics/export", params={"execution_id": created["execution"]["id"]})
    text = res.text
    assert res.status_code == 200 and "ghp_" not in text
    assert json.loads(text)["executions"][0]["execution_id"] == created["execution"]["id"]


async def test_integrity_check_backup_verify_preview_restore(settings, client):
    await _task(client)
    report = integrity.check(settings.resolved_db_path)
    assert report.ok and report.integrity == "ok" and report.journal_mode == "wal" and report.at_head
    snap = backup.create_backup(settings, label="test")
    v = backup.verify_backup(snap)
    assert v.ok and v.manifest["database"]["counts"]["tasks"] >= 1
    assert not (snap / "api_token").exists() and "API token" in v.manifest["excluded"][0]
    preview = backup.restore_preview(settings, snap)
    assert preview["verified"] and not preview["destructive"]
    with pytest.raises(backup.RestoreRefused):
        backup.restore_backup(settings, snap, approve=False)
    # tamper -> verification fails -> restore refused
    con = sqlite3.connect(snap / "meridian.db"); con.execute("delete from tasks"); con.commit(); con.close()
    assert not backup.verify_backup(snap).ok
    with pytest.raises(backup.RestoreRefused):
        backup.restore_backup(settings, snap, approve=True)


async def test_restore_round_trip(settings, app, client, monkeypatch):
    t1 = await _task(client)
    await wait_terminal(client, t1["execution"]["id"])
    snap = backup.create_backup(settings)
    t2 = await _task(client)
    await wait_terminal(client, t2["execution"]["id"])
    await app.state.meridian.db.dispose()  # release the file (stands in for a stopped backend)
    monkeypatch.setattr(backup, "_backend_listening", lambda s: False)
    preview = backup.restore_preview(settings, snap)
    assert preview["destructive"]  # the backup has fewer tasks than now
    result = backup.restore_backup(settings, snap, approve=True)
    assert result["integrity"] == "ok" and result["counts"]["tasks"] == 1 and result["safety_backup"]
    assert backup.verify_backup(result["safety_backup"]).ok
    con = sqlite3.connect(settings.resolved_db_path)
    assert con.execute("select id from tasks").fetchall() == [(t1["task"]["id"],)]
    con.close()


# --------------------------------------------------------- resource bounds
async def test_active_execution_cap_returns_429_and_keeps_task(settings, client):
    settings.max_active_executions = 1
    first = await _task(client, prompt="[[SLEEP]]")
    res = await client.post("/api/v1/tasks", json={"title": "t", "prompt": "x", "mode": "single", "primary_agent": "gemini"})
    assert res.status_code == 429 and "not started" in res.json()["detail"]
    await client.post(f"/api/v1/executions/{first['execution']['id']}/cancel")


async def test_mutation_rate_limit(app, settings):
    import httpx

    from meridian.api.ratelimit import RateLimitMiddleware
    from tests.conftest import api_token

    limited = RateLimitMiddleware(app, per_minute=3)
    headers = {"Authorization": f"Bearer {api_token(settings)}"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=limited), base_url="http://test", headers=headers) as c:
        codes = [(await c.post("/api/v1/agents/ws-ticket")).status_code for _ in range(5)]
        assert codes[:3] == [200, 200, 200] and codes[3:] == [429, 429]
        assert (await c.get("/api/v1/agents")).status_code == 200  # reads are not limited


async def test_metadata_size_is_bounded(client):
    res = await client.post("/api/v1/tasks", json={"title": "t", "prompt": "p", "metadata": {"x": "a" * 20000}})
    assert res.status_code == 422


def test_antigravity_is_paused_by_default():
    """Regression: the merged Phase 3 config defaulted to no paused agents, so Antigravity
    counted as active and default parallel/consensus runs would have dispatched to it."""
    from meridian.config import MeridianSettings

    assert MeridianSettings().is_paused("antigravity")
    assert not MeridianSettings().is_paused("claude") and not MeridianSettings().is_paused("gemini")
