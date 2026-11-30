"""Phase 3: paused agents, two-agent modes, messages, approvals, permissions,
lifecycle states, recovery, follow-up sessions, workspace guard, git safety."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import subprocess

import pytest

from meridian.adapters.base import RunOptions
from meridian.adapters.claude_code import permission_args
from meridian.orchestration.approvals import approval_reasons
from meridian.orchestration.decomposer import PlanError, plan
from meridian.orchestration import workspace_guard
from meridian.schemas.enums import AgentId, ExecutionMode, PermissionProfile, StepType
from tests.conftest import FakeAntigravity, FakeClaudePro, make_fake, wait_terminal


async def _task(client, **body):
    payload = {"title": "t", "prompt": "do it", "mode": "single", "primary_agent": "claude", **body}
    response = await client.post("/api/v1/tasks", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


async def _messages(client, execution_id):
    return (await client.get(f"/api/v1/messages?execution_id={execution_id}")).json()["messages"]


# ---------------------------------------------------------------- paused agents


async def test_paused_agent_is_refused_everywhere(paused_settings, client):
    for body in ({"primary_agent": "antigravity"},
                 {"mode": "parallel", "target_agents": ["claude", "antigravity"]},
                 {"mode": "cross_review", "primary_agent": "claude", "reviewer_agent": "antigravity"}):
        response = await client.post("/api/v1/tasks", json={"title": "t", "prompt": "p", "mode": "single", **body})
        assert response.status_code == 422 and "paused" in response.text
    assert (await client.post("/api/v1/agents/antigravity/instruction", json={"instruction": "x"})).status_code == 422
    assert (await client.post("/api/v1/agents/antigravity/probe?deep=true")).status_code == 409
    assert (await client.post("/api/v1/agents/antigravity/terminal")).status_code == 409
    assert (await client.post("/api/v1/agents/antigravity/restart")).status_code == 409


async def test_paused_agent_stays_visible_and_is_skipped_by_defaults(paused_settings, client):
    agents = {a["id"]: a for a in (await client.get("/api/v1/agents")).json()["agents"]}
    assert agents["antigravity"]["paused"] is True and agents["antigravity"]["health"] == "paused"
    assert agents["antigravity"]["paused_reason"] == "quota unavailable"
    probe = (await client.post("/api/v1/agents/antigravity/probe")).json()  # free probe: still no spawn
    assert probe["health"] == "paused"
    panel = (await client.get("/api/v1/agents/antigravity/panel")).json()
    assert panel["paused"] is True and panel["status"] == "paused"
    created = await _task(client, mode="parallel", primary_agent=None)
    assert {s["agent_id"] for s in created["execution"]["steps"]} == {"claude", "gemini"}
    detail = await wait_terminal(client, created["execution"]["id"])
    assert detail["status"] == "completed"


async def test_adapter_itself_refuses_a_paused_agent(paused_settings):
    result = await make_fake(FakeAntigravity, paused_settings).execute("hi", execution_key="k")
    assert not result.success and "paused" in result.error_message


def test_reactivation_is_configuration_only(settings):
    settings.paused_agents = []
    assert not settings.is_paused(AgentId.ANTIGRAVITY)
    steps = plan(ExecutionMode.PARALLEL, active_agents=(AgentId.CLAUDE, AgentId.GEMINI, AgentId.ANTIGRAVITY))
    assert [s.agent_id for s in steps] == [AgentId.CLAUDE, AgentId.GEMINI, AgentId.ANTIGRAVITY]


# ---------------------------------------------------------------- planning
def test_collaborative_plan_lead_plans_all_execute_lead_integrates():
    steps = plan(ExecutionMode.COLLABORATIVE, AgentId.CLAUDE, active_agents=(AgentId.CLAUDE, AgentId.GEMINI))
    assert [(s.order, s.agent_id, s.step_type, s.depends_on) for s in steps] == [
        (1, AgentId.CLAUDE, StepType.PLAN, []),
        (2, AgentId.CLAUDE, StepType.EXECUTE, [1]),
        (3, AgentId.GEMINI, StepType.EXECUTE, [1]),
        (4, AgentId.CLAUDE, StepType.SYNTHESIZE, [2, 3]),
    ]
    with pytest.raises(PlanError):
        plan(ExecutionMode.COLLABORATIVE, AgentId.CLAUDE, target_agents=[AgentId.CLAUDE],
             active_agents=(AgentId.CLAUDE,))


def test_cross_review_revise_loop_and_reverse_arrangement():
    steps = plan(ExecutionMode.CROSS_REVIEW, AgentId.CLAUDE, revise_after_review=True)
    assert [(s.agent_id, s.step_type, s.depends_on) for s in steps] == [
        (AgentId.CLAUDE, StepType.EXECUTE, []), (AgentId.GEMINI, StepType.REVIEW, [1]),
        (AgentId.CLAUDE, StepType.REVISE, [1, 2]), (AgentId.GEMINI, StepType.REVIEW, [3, 2])]  # reviewer verifies
    two = plan(ExecutionMode.CROSS_REVIEW, AgentId.CLAUDE, revise_after_review=True, review_rounds=2)
    assert [(s.step_type, s.depends_on) for s in two][4:] == [(StepType.REVISE, [3, 4]), (StepType.REVIEW, [5, 4])]
    capped = plan(ExecutionMode.CROSS_REVIEW, AgentId.CLAUDE, revise_after_review=True, review_rounds=99)
    assert len(capped) == 2 + 2 * 3  # bounded: never more than MAX_REVIEW_ROUNDS
    reverse = plan(ExecutionMode.CROSS_REVIEW, AgentId.GEMINI, AgentId.CLAUDE)
    assert [(s.agent_id, s.step_type) for s in reverse] == [(AgentId.GEMINI, StepType.EXECUTE),
                                                            (AgentId.CLAUDE, StepType.REVIEW)]


def test_consensus_synthesizer_is_claude_pro_among_two_agents():
    steps = plan(ExecutionMode.CONSENSUS, active_agents=(AgentId.CLAUDE, AgentId.GEMINI))
    assert [s.agent_id for s in steps] == [AgentId.CLAUDE, AgentId.GEMINI, AgentId.CLAUDE]
    assert steps[-1].step_type == StepType.SYNTHESIZE


# ---------------------------------------------------------------- two-agent runs + messages
async def test_cross_review_with_revision_exchanges_structured_messages(client):
    created = await _task(client, mode="cross_review", primary_agent="claude", reviewer_agent="gemini",
                          revise_after_review=True, prompt="implement x [[TESTS]]")
    detail = await wait_terminal(client, created["execution"]["id"])
    assert detail["status"] == "completed"
    assert [(s["agent_id"], s["step_type"]) for s in detail["steps"]] == [
        ("claude", "execute"), ("gemini", "review"), ("claude", "revise"), ("gemini", "review")]
    revise_prompt = detail["steps"][2]["prompt"]
    assert "=== Output from gemini ===" in revise_prompt and "ACCEPTED or REJECTED" in revise_prompt
    msgs = await _messages(client, detail["id"])
    kinds = [(m["sender"], m["recipient"], m["message_type"]) for m in msgs]
    assert ("meridian", "claude", "task_assignment") in kinds and ("meridian", "gemini", "task_assignment") in kinds
    assert ("gemini", "claude", "review") in kinds
    assert sum(1 for k in kinds if k == ("gemini", "claude", "finding")) == 4  # one per parsed finding, two reviews
    assert ("claude", "user", "test_result") in kinds
    test_result = next(m for m in msgs if m["message_type"] == "test_result")
    assert "3 passed" in test_result["content"]
    assert detail["reviews"][0]["decision"] == "approved"


async def test_collaborative_run_passes_the_plan_to_each_agent(client):
    created = await _task(client, mode="collaborative", primary_agent="claude", target_agents=["claude", "gemini"])
    detail = await wait_terminal(client, created["execution"]["id"])
    assert detail["status"] == "completed"
    plan_step, *work, integrate = detail["steps"]
    assert plan_step["step_type"] == "plan" and "Split this task between the agents claude, gemini" in plan_step["prompt"]
    for step in work:
        assert "=== Output from claude ===" in step["prompt"]
        assert f"assigns to '{step['agent_id']}'" in step["prompt"]
    assert integrate["step_type"] == "synthesize" and "Integrate the agents' results" in integrate["prompt"]
    types = {m["message_type"] for m in await _messages(client, detail["id"])}
    assert {"plan", "response", "decision"} <= types


async def test_consensus_prompt_forbids_manufactured_agreement(client):
    created = await _task(client, mode="consensus", primary_agent=None, target_agents=["claude", "gemini"])
    detail = await wait_terminal(client, created["execution"]["id"])
    synth = detail["steps"][-1]
    assert synth["agent_id"] == "claude"
    for heading in ("## Agreements", "## Disagreements", "## Risks", "## Recommended decision"):
        assert heading in synth["prompt"]
    assert "do not invent consensus" in synth["prompt"]


async def test_parallel_two_agents_have_separate_processes_and_outputs(client):
    created = await _task(client, mode="parallel", primary_agent=None, target_agents=["claude", "gemini"],
                          prompt="independent work")
    detail = await wait_terminal(client, created["execution"]["id"])
    a, b = detail["steps"]
    assert a["pid"] and b["pid"] and a["pid"] != b["pid"]
    assert a["agent_id"] != b["agent_id"] and a["output_text"] == b["output_text"] == "done: independent work"


async def test_user_message_reaches_the_agents_next_prompt(client):
    created = await _task(client, mode="cross_review", primary_agent="claude", reviewer_agent="gemini",
                          auto_start=False)
    execution_id = created["execution"]["id"]
    posted = await client.post("/api/v1/messages", json={
        "task_id": created["task"]["id"], "execution_id": execution_id, "recipient": "gemini",
        "message_type": "question", "content": "Please check the error handling path"})
    assert posted.status_code == 201
    await client.post(f"/api/v1/executions/{execution_id}/start")
    detail = await wait_terminal(client, execution_id)
    assert "Please check the error handling path" in detail["steps"][1]["prompt"]
    assert "Please check the error handling path" not in detail["steps"][0]["prompt"]


async def test_message_validation(client):
    created = await _task(client, auto_start=False)
    bad = await client.post("/api/v1/messages", json={"task_id": created["task"]["id"], "recipient": "evil",
                                                      "message_type": "question", "content": "x"})
    assert bad.status_code == 422
    missing = await client.post("/api/v1/messages", json={"task_id": "nope", "recipient": "all",
                                                          "message_type": "question", "content": "x"})
    assert missing.status_code == 404


# ---------------------------------------------------------------- permissions & approvals
def _rules(args):
    assert args[2] == "--settings"
    return args[1], json.loads(args[3])["permissions"]


def test_permission_flags_read_only_by_default():
    mode, rules = _rules(permission_args(RunOptions()))
    assert mode == "dontAsk"  # anything not explicitly allowed is refused without a prompt
    deny = rules["deny"]
    assert {"Edit", "Write", "MultiEdit", "NotebookEdit"} <= set(deny)
    assert {"Bash(git push *)", "PowerShell(git push *)", "Bash(git commit *)", "Bash(rm *)"} <= set(deny)
    assert "Read(~/.claude-pro/.credentials.json)" in deny and "Read(**/.env)" in deny
    assert set(rules["allow"]) >= {"Read", "Grep", "Glob", "Bash(git diff *)"}
    assert not any(r.startswith(("Bash(python", "Bash(rm", "Bash(git commit")) for r in rules["allow"])


def test_permission_flags_workspace_edit_and_approval():
    mode, rules = _rules(permission_args(RunOptions(permission_profile=PermissionProfile.WORKSPACE_EDIT)))
    assert mode == "acceptEdits"
    assert "Edit" not in rules["deny"] and "Bash(git commit *)" in rules["deny"]
    assert "Bash(python -m pytest *)" in rules["allow"]
    mode, approved = _rules(permission_args(RunOptions(permission_profile=PermissionProfile.WORKSPACE_EDIT,
                                                       sensitive_approved=True)))
    assert "Bash(git commit *)" in approved["allow"] and "Bash(git commit *)" not in approved["deny"]
    assert "Bash(git push *)" in approved["deny"] and "Bash(git push *)" not in approved["allow"]  # never allowed


def test_prompt_is_always_the_last_argument(settings):
    adapter = make_fake(FakeClaudePro, settings)
    argv = adapter.launch_spec("hello world", RunOptions(resume_session_id="abcd1234-ef")).argv
    assert argv[-1] == "hello world"
    assert argv[argv.index("--resume") + 1] == "abcd1234-ef"
    assert argv.index("-p") > argv.index("--settings")
    # every rule travels inside one JSON argument; none is a separate (space-split) argv item
    assert not any(a.startswith(("Bash(", "PowerShell(", "Read(")) for a in argv)
    with pytest.raises(ValueError):
        RunOptions(resume_session_id="--dangerously-skip-permissions")


async def test_real_spawn_receives_the_permission_flags(client):
    created = await _task(client, primary_agent="gemini", prompt="[[ARGV]]")
    detail = await wait_terminal(client, created["execution"]["id"])
    flags = json.loads(detail["steps"][0]["output_text"])
    assert flags[flags.index("--permission-mode") + 1] == "dontAsk"
    assert "Edit" in json.loads(flags[flags.index("--settings") + 1])["permissions"]["deny"]


def test_approval_classifier():
    edit = PermissionProfile.WORKSPACE_EDIT
    assert approval_reasons("t", "then git commit and git push the branch", edit, False)
    assert approval_reasons("t", "add an alembic migration for the new table", edit, False) == ["database migration"]
    assert approval_reasons("t", "pip install requests", edit, False) == ["dependency installation"]
    assert approval_reasons("t", "delete the old log files", edit, False) == ["file deletion"]
    assert approval_reasons("t", "rotate the api key", edit, False) == ["authentication change"]
    assert approval_reasons("t", "refactor the parser and add tests", edit, False) == []
    # read-only tasks cannot perform these operations (CLI flags), so they never wait
    assert approval_reasons("t", "git commit everything", PermissionProfile.READ_ONLY, False) == []
    assert approval_reasons("t", "x", PermissionProfile.READ_ONLY, True) == ["approval requested"]


async def test_sensitive_task_waits_for_approval_then_runs_with_lifted_blocks(client):
    created = await _task(client, prompt="[[ARGV]] then git commit the change", permission_profile="workspace_edit")
    execution = created["execution"]
    assert execution["status"] == "waiting_for_approval" and execution["approval_reasons"]
    execution_id = execution["id"]
    assert (await client.post(f"/api/v1/executions/{execution_id}/start")).status_code == 409
    approved = await client.post(f"/api/v1/executions/{execution_id}/approve", json={"note": "ok"})
    assert approved.status_code == 200 and approved.json()["approved"] is True
    detail = await wait_terminal(client, execution_id)
    assert detail["status"] == "completed"
    flags = json.loads(detail["steps"][0]["output_text"])
    rules = json.loads(flags[flags.index("--settings") + 1])["permissions"]
    assert "Bash(git commit *)" in rules["allow"] and "Bash(git push *)" not in rules["allow"]
    kinds = [(m["sender"], m["message_type"]) for m in await _messages(client, execution_id)]
    assert ("meridian", "question") in kinds and ("user", "decision") in kinds


async def test_rejected_and_retried_sensitive_tasks(client):
    created = await _task(client, prompt="git merge develop", permission_profile="workspace_edit")
    execution_id = created["execution"]["id"]
    rejected = (await client.post(f"/api/v1/executions/{execution_id}/reject")).json()
    assert rejected["status"] == "cancelled"
    assert (await client.post(f"/api/v1/executions/{execution_id}/approve")).status_code == 409
    retried = (await client.post(f"/api/v1/executions/{execution_id}/retry")).json()
    assert retried["status"] == "waiting_for_approval"  # a retry needs approval again


# ---------------------------------------------------------------- lifecycle
async def test_queued_state_and_cancel_while_queued(settings, registry):
    from meridian.main import create_app
    import httpx
    from tests.conftest import api_token

    settings.max_concurrent_executions = 1
    app = create_app(settings, registry)
    async with app.router.lifespan_context(app):
        headers = {"Authorization": f"Bearer {api_token(settings)}"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     headers=headers) as c:
            first = (await _task(c, prompt="[[SLEEP]]"))["execution"]["id"]
            second = (await _task(c, primary_agent="gemini"))["execution"]["id"]
            await asyncio.sleep(0.5)
            assert (await c.get(f"/api/v1/executions/{second}")).json()["status"] == "queued"
            assert (await c.post(f"/api/v1/executions/{second}/cancel")).status_code == 200
            assert (await wait_terminal(c, second, timeout=10))["status"] == "cancelled"
            await c.post(f"/api/v1/executions/{first}/cancel")
            assert (await wait_terminal(c, first))["status"] == "cancelled"


async def test_review_step_sets_reviewing_status(client, app):
    seen = []
    state = app.state.meridian
    original = state.scheduler._publish_status

    def spy(execution_id, status, error=None):
        seen.append(status.value)
        original(execution_id, status, error)

    state.scheduler._publish_status = spy
    created = await _task(client, mode="cross_review", primary_agent="claude", reviewer_agent="gemini")
    await wait_terminal(client, created["execution"]["id"])
    assert seen[:2] == ["queued", "running"] and "reviewing" in seen and seen[-1] == "completed"
    assert seen.index("reviewing") < len(seen) - 1 and seen[seen.index("reviewing") + 1] == "running"


async def test_backend_restart_marks_active_runs_interrupted_without_rerunning(settings, registry):
    from meridian.main import create_app
    import httpx
    from tests.conftest import api_token

    app = create_app(settings, registry)
    async with app.router.lifespan_context(app):
        headers = {"Authorization": f"Bearer {api_token(settings)}"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     headers=headers) as c:
            execution_id = (await _task(c, auto_start=False))["execution"]["id"]
    con = sqlite3.connect(settings.resolved_db_path)  # simulate a crash mid-run
    con.execute("update execution_runs set status='running' where id=?", (execution_id,))
    con.execute("update execution_steps set status='running' where execution_id=?", (execution_id,))
    con.commit()
    con.close()
    app = create_app(settings, registry)
    async with app.router.lifespan_context(app):
        headers = {"Authorization": f"Bearer {api_token(settings)}"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     headers=headers) as c:
            detail = (await c.get(f"/api/v1/executions/{execution_id}")).json()
            assert detail["status"] == "interrupted" and detail["steps"][0]["status"] == "failed"
            assert "not resumed automatically" in detail["lifecycle_note"]
            assert app.state.meridian.scheduler.is_active(execution_id) is False  # nothing re-ran
            msgs = (await c.get(f"/api/v1/messages?execution_id={execution_id}")).json()["messages"]
            assert any("interrupted" in m["content"] for m in msgs)
            retried = (await c.post(f"/api/v1/executions/{execution_id}/retry")).json()
            assert (await wait_terminal(c, retried["id"]))["status"] == "completed"


async def test_agent_crash_does_not_affect_the_other_agent(client):
    created = await _task(client, mode="parallel", primary_agent=None, target_agents=["claude", "gemini"],
                          prompt="[[FAIL]]")
    detail = await wait_terminal(client, created["execution"]["id"])
    assert detail["status"] == "failed"
    ok = await _task(client, primary_agent="gemini", prompt="still fine")
    assert (await wait_terminal(client, ok["execution"]["id"]))["status"] == "completed"


async def test_invalid_task_is_rejected(client):
    for body in ({"title": "", "prompt": "x"}, {"title": "t", "prompt": ""},
                 {"title": "t", "prompt": "x", "mode": "nope"},
                 {"title": "t", "prompt": "x", "permission_profile": "root"}):
        assert (await client.post("/api/v1/tasks", json=body)).status_code == 422


# ---------------------------------------------------------------- follow-up / sessions
async def test_follow_up_resumes_the_cli_session(client):
    first = await _task(client, primary_agent="gemini", prompt="initial")
    detail = await wait_terminal(client, first["execution"]["id"])
    assert detail["steps"][0]["session_id"] == "fake-session"
    response = await client.post(f"/api/v1/executions/{detail['id']}/follow-up",
                                 json={"agent_id": "gemini", "instruction": "[[ARGV]] continue"})
    assert response.status_code == 201 and response.json()["resumed_session"] is True
    follow = await wait_terminal(client, response.json()["execution_id"])
    flags = json.loads(follow["steps"][0]["output_text"])
    assert flags[flags.index("--resume") + 1] == "fake-session"
    assert follow["parent_execution_id"] == detail["id"]
    missing = await client.post(f"/api/v1/executions/{detail['id']}/follow-up",
                                json={"agent_id": "claude", "instruction": "x"})
    assert missing.status_code == 409


# ---------------------------------------------------------------- workspace guard / git safety
def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *args],
                   check=True, capture_output=True)


async def test_workspace_guard_flags_changes_to_preexisting_uncommitted_files(tmp_path):
    repo = tmp_path / "wt"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "a.py").write_text("one\n")
    (repo / "b.py").write_text("two\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "init")
    (repo / "a.py").write_text("user's uncommitted work\n")  # dirty before the step
    before = await workspace_guard.snapshot(repo)
    (repo / "a.py").write_text("overwritten by agent\n")
    (repo / "new.py").write_text("new\n")
    delta = workspace_guard.compare(before, await workspace_guard.snapshot(repo))
    assert delta.changed == ["a.py", "new.py"] and delta.preexisting_touched == ["a.py"]
    unchanged = workspace_guard.compare(before, before)
    assert not unchanged.any


async def test_git_safety_endpoints_on_non_git_worktrees(client):
    status = (await client.get("/api/v1/git/status")).json()
    assert {w["agent_id"] for w in status["worktrees"]} == {"claude", "gemini", "antigravity"}
    assert all(w["is_git"] is False for w in status["worktrees"])
    conflicts = (await client.get("/api/v1/git/conflicts")).json()
    assert conflicts["pairs"] == [] and "never merges" in conflicts["note"]
    assert (await client.get("/api/v1/git/status?target=--evil")).status_code == 422


def test_merge_preview_detects_conflicts_without_merging(tmp_path):
    from meridian.orchestration.git_safety import _merge_check

    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "develop")
    (repo / "f.txt").write_text("base\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    for branch, text in (("left", "left\n"), ("right", "right\n")):
        _git(repo, "checkout", "-q", "-b", branch, "develop")
        (repo / "f.txt").write_text(text)
        _git(repo, "commit", "-q", "-am", branch)
    _git(repo, "checkout", "-q", "develop")
    head_before = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
    report = _merge_check(repo, "left", "right")
    assert report.clean is False and report.conflicted_files == ["f.txt"]
    assert _merge_check(repo, "develop", "left").clean is True
    head_after = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
    assert head_before == head_after and (repo / "f.txt").read_text() == "base\n"


# ---------------------------------------------------------------- migrations approval
def test_existing_database_upgrade_requires_approval(tmp_path):
    from meridian.db import migrate
    from meridian.db.migrate import MigrationApprovalRequired, prepare_database

    db = tmp_path / "m.db"
    url = "sqlite+aiosqlite:///" + db.as_posix()
    migrate.upgrade(url, "0001")
    con = sqlite3.connect(db)
    con.execute("insert into tasks (id, title, prompt, mode, target_agents_json, metadata_json, status, created_at) "
                "values ('t1', 'keep', 'p', 'single', '[]', '{}', 'pending', '2026-11-29 00:00:00')")
    con.execute("insert into execution_runs (id, task_id, mode, status, created_at) "
                "values ('r1', 't1', 'single', 'completed', '2026-11-29 00:00:00')")
    con.execute("insert into usage_records (id, execution_id, agent_id, input_tokens, output_tokens, "
                "estimated_cost_usd, duration_ms, created_at, cache_read_tokens, cache_write_tokens, cost_basis) "
                "values ('u1', 'r1', 'claude', 1, 1, 0.5, 1, '2026-11-29 00:00:00', 0, 0, 'estimated')")
    con.commit()
    con.close()
    before = db.read_bytes()
    with pytest.raises(MigrationApprovalRequired, match="requires your approval"):
        prepare_database(url, tmp_path / "b", approve=False)
    assert db.read_bytes() == before and not (tmp_path / "b").exists()
    report = prepare_database(url, tmp_path / "b", approve=True)
    assert report.action == "upgraded" and report.backup.exists()
    row = sqlite3.connect(db).execute(
        "select cost_basis, estimated_cost_usd, reported_cost_usd from usage_records").fetchone()
    assert row == ("subscription", 0.0, 0.5)  # Claude Pro history no longer counted as spend


async def test_app_refuses_to_upgrade_an_old_database_without_approval(settings, registry):
    from meridian.db import migrate
    from meridian.db.migrate import MigrationApprovalRequired
    from meridian.main import create_app

    settings.resolved_db_path.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(migrate.upgrade, settings.database_url, "0001")
    app = create_app(settings, registry)
    with pytest.raises(MigrationApprovalRequired):
        async with app.router.lifespan_context(app):
            pass
    settings.approve_migrations = True
    app = create_app(settings, registry)
    async with app.router.lifespan_context(app):
        pass


# ---------------------------------------------------------------- observability
async def test_analytics_reports_retries_failures_and_reported_cost(client):
    failed = await _task(client, prompt="[[FAIL]]")
    await wait_terminal(client, failed["execution"]["id"])
    retried = (await client.post(f"/api/v1/executions/{failed['execution']['id']}/retry")).json()
    await wait_terminal(client, retried["id"])
    summary = (await client.get("/api/v1/analytics/summary")).json()
    assert summary["retried_executions"] == 1 and summary["failed_executions"] == 2
    claude = next(a for a in summary["by_agent"] if a["agent_id"] == "claude")
    assert claude["failed_steps"] == 2 and claude["retried_executions"] == 1
    assert claude["cost_bases"] == ["subscription"] and claude["estimated_cost_usd"] == 0
    assert claude["reported_cost_usd"] == pytest.approx(0.0246) and "subscription" in claude["billing_note"]
    assert claude["providers"] == ["anthropic"] and claude["models"]
