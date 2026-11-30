# Meridian Developer Guide

## 1. Repository structure

```
backend/
  meridian/
    adapters/        CLI adapters (claude_pro, gemini_backed, antigravity), ProcessRunner (Job Objects,
                     tree kill), permission rules (claude_code.permission_args), process_manager (panels)
    api/             FastAPI routes, auth (bearer + single-use WS tickets), rate limit, serializers
    db/              SQLAlchemy models, session (WAL, FK on), migrate (approval policy), integrity
    orchestration/   analyzer (auto mode), decomposer (step graphs), scheduler, prompts (budgets),
                     review_parser, approvals, memory, verification, workspace_guard, git_safety
    ops/             backup/restore, doctor
    security/        env sanitizer, redactors, token store, origin allow-list
  alembic/versions/  0001 initial, 0002 messages/sessions, 0003 approvals/memory/threading
  tests/             pytest suites; tests/fakes/ hold fake CLIs (no tokens spent)
frontend/
  src/app/           pages (workspace, agents, executions, approvals, memory, health, analytics ...)
  src/server/        BFF proxy (token stays server-side, CSRF header, path allow-list)
  src/components/, src/hooks/, src/lib/ (api client, types), src/test/ (vitest)
scripts/             meridian.ps1 (launcher), launch-agent-terminal.ps1, secret-scan.mjs
docs/                architecture, API, schema, security, operations, known issues
```

## 2. Standards

- Python 3.11+, type hints, `ruff` (line length 120). TypeScript strict mode.
- Every subprocess call uses a fixed argv list. No `shell=True`, no `.cmd`
  shims (`ProcessRunner.check_executable`).
- Every string that can reach logs, the database, prompts or API responses
  passes through `SecretRedactor`.
- No colour accents in the UI: black, white and the zinc grayscale only.
- Conventional Commits. One verified change per commit. No agent approves its
  own work.

## 3. Running tests

```powershell
cd backend;  .venv\Scripts\python -m pytest -q            # ~450 tests, fake CLIs, no network
cd frontend; pnpm typecheck; pnpm test; pnpm build
```

Real-CLI checks (they spend tokens; run them deliberately):

- `scripts\meridian.ps1 start -BackendPort 8100 -FrontendPort 3100` with a
  temporary `MERIDIAN_HOME`.
- Then drive the BFF like the release validation script does (see
  `docs/RELEASE_CHECKLIST.md`).

Re-run the permission matrix after every Claude Code upgrade (KI-016).

## 4. Adding an agent or adapter

1. Add the id to `AgentId` (`schemas/enums.py`) and its definition (name,
   role, branch, worktree directory) to `db/seed.py`.
2. Subclass `BaseAgentAdapter` (or `ClaudeCodeAdapter` for Claude-Code-based
   environments). Implement `executable`, `build_args`, `parse_line`,
   `extra_env` (only the variables this agent needs), `secret_literals`,
   `auth_profile` and `health_check`. Set `provider` and `cost_basis` honestly.
3. Enforce `RunOptions.permission_profile`. If the CLI cannot enforce it,
   refuse `workspace_edit` (as `antigravity.py` does).
4. Register it in `adapters/registry.py`. Add a fake CLI in `tests/fakes/` and
   adapter tests: argv, env isolation, parsing, cancel/timeout.
5. Add role keywords to `orchestration/analyzer.py` / `router.py`. New agents
   are only routed to when they are active.

## 5. Adding an execution mode

1. Add the value to `ExecutionMode` and the frontend `ExecutionMode` union
   (`test_frontend_contract.py` checks they match).
2. Express it as a step graph in `decomposer.plan` (`PlannedStep` with
   `depends_on`). The scheduler runs any graph: independent steps run
   concurrently, dependants wait, and a failure skips dependants.
3. Add step instructions in `prompts.py`. Add a preview case in
   `components/workspace/ModePreview.tsx`. Write tests with the fakes.

## 6. Creating a migration

```powershell
cd backend
.venv\Scripts\python -c "from meridian.db import migrate; from alembic import command; command.revision(migrate.alembic_config('sqlite+aiosqlite:///C:/tmp/mig.db'), message='...', autogenerate=True, rev_id='0004')"
```

Generate against a database upgraded to the current head. Keep migrations
additive. Never drop or rewrite user data without an explicit, documented
data step and a downgrade. Add the new tables to `tests/test_models.py`
EXPECTED_TABLES and to `db/integrity.py` TABLES. Existing databases are only
upgraded with approval (`prepare_database`).
