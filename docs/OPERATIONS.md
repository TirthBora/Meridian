# Meridian Operations Guide

Everything here is local to your workstation. Commands assume PowerShell in the
repository root.

## 1. Startup

```powershell
scripts\meridian.ps1 doctor     # read-only prerequisite check, with remediation for each problem
scripts\meridian.ps1 start      # LiteLLM (only if the proxy is down) -> backend -> dashboard
```

`start` checks each service's health endpoint and skips what is already
running, so it never starts a duplicate backend or proxy. A service that does
not become healthy is reported with the last log lines; it is **not** retried.
Options: `-ApproveMigrations` (see §6), `-NoBrowser`, `-BackendPort`,
`-FrontendPort`, `-Python <interpreter>`.

LiteLLM is started from your **existing** config, which is never modified
(defaults: `~/.local/share/litellm-gemini/Scripts/litellm.exe` and
`~/.config/litellm/config.yaml`; override them with `MERIDIAN_LITELLM_EXE` and
`MERIDIAN_LITELLM_CONFIG`).

Manual equivalent:

```powershell
cd backend;  .venv\Scripts\python -m uvicorn meridian.main:app --host 127.0.0.1 --port 8000
cd frontend; pnpm build; pnpm start -H 127.0.0.1 -p 3000
```

## 2. Shutdown and restart

```powershell
scripts\meridian.ps1 stop       # only processes this launcher started (PID files in ~/.meridian/run)
scripts\meridian.ps1 status
```

Each PID file is checked against the process command line before anything is
stopped, so a reused PID is never killed. Services you started yourself are
left alone. When the backend stops, running agent CLIs are tree-killed through
their Job Object. Executions that were running are marked `interrupted` at the
next start. They are **never re-run automatically**; use **Retry**, which
gates sensitive work for approval again. Executions waiting for approval stay
waiting.

## 3. Health checks

- Dashboard **Health** page, or `GET /api/v1/diagnostics/health`. It checks
  the backend, database (integrity and revision), each agent CLI (resolved,
  never prompted), the LiteLLM proxy, the process manager (tracked PIDs
  alive), WebSockets, worktrees (present, on the expected branch) and
  approvals. Each component reports one of healthy / degraded / offline /
  misconfigured / paused, with a fix.
- `GET /health` is a public liveness check only.

## 4. Logs and diagnostics

- `~/.meridian/logs/meridian.jsonl`: structured JSON lines (ts, level,
  category, message, task/execution/step/agent ids, pid, session id, error).
  Secrets are redacted before they are written. The file rotates at 5 MB and
  keeps 5 generations.
- `~/.meridian/logs/launcher-*.log`: stdout/stderr of the services the
  launcher started.
- Per-execution logs: the execution page, or
  `GET /api/v1/executions/{id}/logs`.
- `GET /api/v1/diagnostics/export?execution_id=…` returns a redacted bundle
  (health, settings without secrets, recent warnings, steps with PIDs, session
  ids and exit codes, and the log tail) to attach to a bug report.

## 5. Backup and restore

```powershell
cd backend
.venv\Scripts\python -m meridian.ops.backup create            # online, consistent (SQLite backup API)
.venv\Scripts\python -m meridian.ops.backup list
.venv\Scripts\python -m meridian.ops.backup verify  <dir>     # checksum + integrity + foreign keys
.venv\Scripts\python -m meridian.ops.backup preview <dir>     # row counts now vs backup; "destructive" flag
scripts\meridian.ps1 stop
.venv\Scripts\python -m meridian.ops.backup restore <dir> --approve
```

- A backup contains the database (tasks, executions, steps, logs, reviews,
  usage, agent messages, approvals, project memory, shared context) and a
  manifest. It **never** contains the API token, CLI profiles or credential
  stores.
- Restore refuses without `--approve`, refuses an unverified or tampered
  backup, and refuses while the database is in use (a running backend, or
  another process holding the file). It takes a `pre-restore` backup first and
  copies and checks the backup before replacing anything.
- Snapshots are written to `~/.meridian/backups/snapshots`. Automatic
  pre-migration backups are written to `~/.meridian/backups/db`.

## 6. Database migrations

A new database is created at head automatically. An existing database that is
behind head is upgraded only with your approval:
`scripts\meridian.ps1 start -ApproveMigrations`, or
`python -m meridian.db.migrate --approve`. A backup is taken first. Migration
0003 only adds tables (`approvals`, `memory_entries`) and one nullable column;
executions already waiting for approval get a pending approval row.

## 7. Recovery

| Symptom | Action |
|---|---|
| Backend will not start: "requires your approval" | Back up, then `start -ApproveMigrations` |
| Database integrity failure | `backup list` → `verify` → `preview` → stop → `restore --approve` |
| Execution stuck `running` after a crash | Restart the backend: it is marked `interrupted`; inspect, then Retry |
| `--resume` fails: "No conversation found" | The CLI's local session store no longer has it; send the follow-up without resume |
| Gemini agent offline | `scripts\meridian.ps1 start` (starts LiteLLM), or start your proxy; check the Health page |
| Agent changed files you had modified | The run posts an `escalation` message; inspect the diff (Agents → Worktrees → Diff) before committing |
| Approval expired | The run was cancelled without running; Retry to request approval again |

## 8. Configuration reference

All settings use the `MERIDIAN_` prefix: `HOME`, `HOST`, `PORT`, `CORS_ORIGINS`,
`ALLOWED_HOSTS`, `PAUSED_AGENTS`, `PAUSED_REASON`,
`MAX_CONCURRENT_EXECUTIONS`, `MAX_ACTIVE_EXECUTIONS`,
`DEFAULT_STEP_TIMEOUT_SEC`, `APPROVAL_TTL_HOURS`, `RATE_LIMIT_PER_MINUTE`,
`GEMINI_MODEL`, `GEMINI_EFFORT`, `CPRO_CONFIG_DIR`,
`CLAUDE_CODE_EXECUTABLE`, `AGY_EXECUTABLE`, `CPRO_ACCOUNT_LABEL`,
`GEMINI_ACCOUNT_LABEL`, `AGY_ACCOUNT_LABEL`, `APPROVE_MIGRATIONS`,
`WORKTREE_ROOT`. The dashboard reads `MERIDIAN_BACKEND_URL`,
`MERIDIAN_DASHBOARD_ORIGINS` and `MERIDIAN_HOME` (to find the token
server-side). The Gemini-backed agent's routing (`ANTHROPIC_BASE_URL` and its
key) is read from your user environment and only ever passed to that agent.

## 9. Antigravity reactivation (manual only)

Antigravity is paused (`MERIDIAN_PAUSED_AGENTS` defaults to `["antigravity"]`).
Meridian never reactivates it, never invokes it while it is paused, and never
retries it. When quota is available:

1. `agy --version` in a terminal of your own, to confirm the CLI and your
   login. Meridian does not log in.
2. `scripts\meridian.ps1 doctor`: the antigravity worktree must exist on
   `agent/antigravity-frontend-dashboard`.
3. Restart with the pause lifted:
   `$env:MERIDIAN_PAUSED_AGENTS='[]'; scripts\meridian.ps1 start`.
4. Health page: `agent:antigravity` should be healthy. The panel leaves the
   PAUSED state.
5. Safe first test: Agents → Antigravity → Probe (the free probe), then a
   **read-only** single task such as "Reply with exactly OK". Antigravity
   refuses workspace-edit work because Meridian cannot enforce a permission
   boundary on it (KNOWN_ISSUES KI-015).
6. To pause it again, restart without the variable.
