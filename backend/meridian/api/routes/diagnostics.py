"""Unified health and diagnostics (API_CONTRACTS.md §Diagnostics).

``GET /api/v1/diagnostics/health`` checks every component without invoking
any agent (no tokens or quota are spent; Antigravity is never contacted while
paused). Each component reports ``healthy | degraded | offline |
misconfigured | paused`` with detail and a remediation hint.
``GET /api/v1/diagnostics/export`` returns a redacted JSON bundle for
troubleshooting a failed execution (no tokens, keys, credentials or
absolute home paths).
"""

from __future__ import annotations

import asyncio
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy import select

from meridian import __version__
from meridian.api.state import AppState, get_state
from meridian.config import display_path
from meridian.db import integrity
from meridian.db.models import ExecutionLogModel, ExecutionRunModel, ExecutionStepModel
from meridian.db.seed import DEFINITIONS_BY_ID, worktree_for
from meridian.logging_setup import tail
from meridian.schemas.enums import AgentId
from meridian.security.redactor import SecretRedactor

router = APIRouter(prefix="/api/v1/diagnostics", tags=["diagnostics"])

ORDER = {"healthy": 0, "paused": 1, "degraded": 2, "misconfigured": 3, "offline": 4}


def _component(name: str, status: str, detail: str, remediation: str | None = None, **extra: Any) -> dict[str, Any]:
    return {"name": name, "status": status, "detail": detail, "remediation": remediation, **extra}


def _pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    if sys.platform == "win32":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def _git_branch(path: Path) -> str | None:
    try:
        out = subprocess.run(["git", "-C", str(path), "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True,
                             text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


async def _agent_component(state: AppState, aid: AgentId) -> dict[str, Any]:
    adapter = state.registry.get(aid)
    name = f"agent:{aid.value}"
    if state.settings.is_paused(aid):
        return _component(name, "paused", f"paused ({state.settings.paused_reason}); not invoked",
                          "Reactivate manually: set MERIDIAN_PAUSED_AGENTS='[]' and restart (docs/OPERATIONS.md)",
                          provider=adapter.provider)
    try:
        exe = adapter.executable()[0]
    except Exception as exc:  # noqa: BLE001 - reported, not raised
        return _component(name, "misconfigured", f"CLI not found: {exc}", "Install the CLI or set its MERIDIAN_*_EXECUTABLE path",
                          provider=adapter.provider)
    if aid == AgentId.CLAUDE and not Path(state.settings.cpro_config_dir).is_dir():
        return _component(name, "misconfigured", "Claude Pro profile directory missing",
                          "Log in once with: cpro (CLAUDE_CONFIG_DIR=~/.claude-pro)", provider=adapter.provider)
    ok, detail = await adapter.health_check()
    if not ok:
        hint = "Start LiteLLM on 127.0.0.1:4000 (scripts/meridian.ps1 start does this)" if aid == AgentId.GEMINI else None
        return _component(name, "degraded" if aid != AgentId.GEMINI else "offline", detail or "health check failed", hint,
                          provider=adapter.provider, executable=display_path(exe))
    return _component(name, "healthy", detail or "CLI resolved", provider=adapter.provider,
                      executable=display_path(exe), profile=adapter.auth_profile())


async def collect_health(state: AppState) -> dict[str, Any]:
    comps: list[dict[str, Any]] = [_component("backend", "healthy", f"Meridian {__version__} on {state.settings.host}:{state.settings.port}")]
    db_ok = await state.db.ping()
    rep = await asyncio.to_thread(integrity.check, Path(state.settings.resolved_db_path), True)
    if not db_ok:
        comps.append(_component("database", "offline", "database unreachable", "Check ~/.meridian/meridian.db permissions"))
    elif not rep.ok:
        comps.append(_component("database", "degraded", "; ".join(rep.problems),
                                "Run python -m meridian.db.migrate --approve, or restore a verified backup",
                                revision=rep.revision, head=rep.head))
    else:
        comps.append(_component("database", "healthy", f"integrity ok, revision {rep.revision}, journal {rep.journal_mode}",
                                revision=rep.revision, counts=rep.counts))
    for aid in (AgentId.CLAUDE, AgentId.GEMINI, AgentId.ANTIGRAVITY):
        comps.append(await _agent_component(state, aid))
    panels = state.process_manager.get_panel_states()
    live = [{"agent_id": p.agent_id, "pid": p.pid, "alive": _pid_alive(p.pid)} for p in panels if p.pid]
    stale = [p for p in live if not p["alive"]]
    comps.append(_component("process_manager", "degraded" if stale else "healthy",
                            f"{len(live)} tracked process(es), {len(stale)} not alive", None, processes=live))
    comps.append(_component("websocket", "healthy",
                            f"{len(getattr(state.process_manager, '_subscribers', ()))} terminal subscriber(s); tickets single-use, ttl {state.settings.ws_ticket_ttl_sec}s"))
    wt_problems = []
    for aid, defn in DEFINITIONS_BY_ID.items():
        path = worktree_for(defn, state.settings)
        if not path.is_dir():
            wt_problems.append(f"{aid.value}: worktree missing")
            continue
        branch = await asyncio.to_thread(_git_branch, path)
        if branch != defn.branch:
            wt_problems.append(f"{aid.value}: on {branch or 'unknown'}, expected {defn.branch}")
    comps.append(_component("worktrees", "misconfigured" if wt_problems else "healthy",
                            "; ".join(wt_problems) or "all agent worktrees present on their branches",
                            "git worktree list; never reset or force-switch a worktree with uncommitted work" if wt_problems else None))
    pending = await state.approval_manager.pending_count()
    comps.append(_component("approvals", "healthy", f"{pending} pending approval request(s)", pending=pending))
    worst = max(comps, key=lambda c: ORDER.get(c["status"], 0))["status"]
    overall = "healthy" if worst in ("healthy", "paused") else worst
    return {"status": overall, "checked_at": datetime.now(timezone.utc).isoformat(), "components": comps}


@router.get("/health")
async def diagnostics_health(state: AppState = Depends(get_state)) -> dict[str, Any]:
    return await collect_health(state)


@router.get("/logs")
async def diagnostics_logs(limit: int = Query(200, ge=1, le=2000), level: str | None = Query(None, pattern="^(debug|info|warning|error|critical)$"),
                           state: AppState = Depends(get_state)) -> dict[str, Any]:
    return {"records": await asyncio.to_thread(tail, state.settings.home, limit, level)}


@router.get("/export")
async def diagnostics_export(execution_id: str | None = Query(None, max_length=36),
                             state: AppState = Depends(get_state)) -> JSONResponse:
    redactor = SecretRedactor()
    bundle: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "meridian_version": __version__,
        "platform": {"os": platform.platform(), "python": platform.python_version()},
        "settings": {"paused_agents": state.settings.paused_agents, "max_concurrent_executions": state.settings.max_concurrent_executions,
                     "default_step_timeout_sec": state.settings.default_step_timeout_sec,
                     "gemini_model": state.settings.gemini_model, "approval_ttl_hours": state.settings.approval_ttl_hours},
        "health": await collect_health(state),
        "recent_log_records": await asyncio.to_thread(tail, state.settings.home, 300, "warning"),
    }
    async with state.db.session() as s:
        q = select(ExecutionRunModel).order_by(ExecutionRunModel.created_at.desc())
        q = q.where(ExecutionRunModel.id == execution_id) if execution_id else q.where(
            ExecutionRunModel.status.in_(["failed", "interrupted", "cancelled"])).limit(10)
        runs = (await s.scalars(q)).all()
        failures = []
        for run in runs:
            steps = (await s.scalars(select(ExecutionStepModel).where(ExecutionStepModel.execution_id == run.id))).all()
            logs = (await s.scalars(select(ExecutionLogModel).where(ExecutionLogModel.execution_id == run.id)
                                    .order_by(ExecutionLogModel.seq.desc()).limit(80))).all()
            failures.append({
                "execution_id": run.id, "task_id": run.task_id, "mode": run.mode, "status": run.status,
                "error": run.error_message, "created_at": run.created_at,
                "steps": [{"order": st.step_order, "agent_id": st.agent_id, "type": st.step_type, "status": st.status,
                           "pid": st.pid, "session_id": st.session_id, "exit_code": st.exit_code,
                           "error": st.error_message, "duration_ms": st.duration_ms} for st in steps],
                "logs": [{"seq": lg.seq, "level": lg.level, "source": lg.source, "message": lg.message[:2000]} for lg in reversed(logs)],
            })
        bundle["executions"] = failures
    import json

    text = redactor.redact(json.dumps(bundle, default=str))
    home = str(Path.home())
    text = text.replace(home.replace("\\", "\\\\"), "~").replace(home, "~")
    return JSONResponse(json.loads(text), headers={"Content-Disposition": 'attachment; filename="meridian-diagnostics.json"'})
