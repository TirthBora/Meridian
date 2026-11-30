# Meridian Architecture

**Project:** MERIDIAN — Unified Intelligence Infrastructure  
**Tagline:** Multiple Minds. One Intelligence.

> **Status:** PROPOSAL — updated by Claude Pro (`cpro`) on `recovery/claude-backend`
> to reflect the three real agent environments. Requires independent review by
> the Gemini-backed agent (architecture/security) and Antigravity (frontend
> integration) before it is treated as agreed.

## 0. The Three Agent Environments (verified 2026-11-28)

Agent ids name role slots, not executables. `claude` and `cpro` run the same
Claude Code binary but are **separate identities** with different config
directories, credentials, providers, models and cost semantics. Gemini CLI is
not part of this setup.

| Agent id | Environment | Launch | Adapter | Provider / model (as reported) | Role |
|---|---|---|---|---|---|
| `claude` | Claude Pro | `cpro` | `ClaudeProAdapter` | Anthropic, `claude-opus-5-5` | Lead architect, backend, orchestration, MCP, integration |
| `gemini` | Gemini-backed Claude Code | `claude` | `GeminiBackedClaudeAdapter` | Vertex AI via local LiteLLM, `gemini-3.8-flash` | Research, security, independent review, validation, optimization |
| `antigravity` | Antigravity Pro | `agy` | `AntigravityAdapter` | Antigravity; model **not reported** (unverified) | Frontend, UI/UX, dashboard, frontend integration |

How each is launched (details: `CLI_VERIFICATION.md`, `SECURITY.md`):
- **cpro** — Meridian reproduces the `claude-pro.cmd` wrapper's environment
  (`CLAUDE_CONFIG_DIR=~/.claude-pro`, no `ANTHROPIC_*` routing) and runs the
  Claude Code binary directly; the `.cmd` is never launched (cmd.exe would
  re-parse the prompt).
- **claude (Gemini-backed)** — Claude Code with its default profile and
  `ANTHROPIC_BASE_URL`/key read from the user's persistent (User-scope)
  environment at launch, never inherited from Meridian's own process.
  Default `--model gemini-3.8-flash --effort high`, configurable.
- **agy** — native binary, own login, nothing added to its environment.

## 1. System Overview

Meridian coordinates the three agents above through a FastAPI orchestration
backend, a SQLite persistence layer, and a monochrome Next.js dashboard. An MCP
server is planned but **not yet implemented**.

```
+-------------------------------------------------------------------+
|                 Next.js Monochrome Dashboard (3000)                |
|  Overview | Workspace | Agents | Executions | Reviews | Analytics  |
+---------------------------------+---------------------------------+
                                  | REST (/api/v1/*) + WS/SSE
+---------------------------------v---------------------------------+
|                    Meridian FastAPI Backend (8000)                 |
|  +--------------+  +--------------+  +-------------------------+   |
|  | Task Planner |  | Task Router  |  | Asyncio Scheduler       |   |
|  +------+-------+  +------+-------+  +------------+------------+   |
|         |                 |                       |                |
|  +------v-----------------v-----------------------v------------+   |
|  |                  Execution & Review Engine                  |   |
|  |   Modes: single | parallel | pipeline | cross_review |      |
|  |          consensus                                          |   |
|  +------+-----------------+-----------------------+------------+   |
|         |                 |                       |                |
|  +------v-------+  +------v-------+  +------------v------------+   |
|  | ClaudePro    |  | GeminiBacked |  | Antigravity             |   |
|  | Adapter      |  | ClaudeAdapter|  | Adapter                 |   |
|  | (cpro)       |  | (claude)     |  | (agy)                   |   |
|  +------+-------+  +------+-------+  +------------+------------+   |
|         |   ProcessRunner: sanitized env, bounded output,         |
|         |   timeout/cancel with process-tree cleanup               |
|  +------v-----------------v-----------------------v------------+   |
|  |  SQLite (~/.meridian/meridian.db, Alembic)  | MCP (planned) |   |
|  +-------------------------------------------------------------+   |
+-------------------------------------------------------------------+
```

Each adapter launches its CLI with cwd = its own worktree, after verifying the
worktree is on the agent's assigned branch.

## 2. Repository Layout

```text
meridian/
├── backend/
│   ├── pyproject.toml
│   ├── alembic.ini, alembic/    # versioned migrations (async env)
│   ├── meridian/
│   │   ├── __init__.py
│   │   ├── main.py              # create_app(): migrate, seed, recover, routers
│   │   ├── config.py            # MeridianSettings (~/.meridian/), per-agent routing
│   │   ├── db/                  # base.py (the ONLY Base), session.py (async),
│   │   │                        # models/ (one package), seed.py, migrate.py
│   │   ├── schemas/             # Pydantic v2 contracts; enums.py owns all enums
│   │   ├── adapters/            # base.py contract, process.py runner, workspace.py,
│   │   │                        # executables.py, claude_code.py parser,
│   │   │                        # claude_pro.py, gemini_backed.py, antigravity.py
│   │   ├── orchestration/       # decomposer, router, prompts, review_parser,
│   │   │                        # scheduler, event_bus
│   │   ├── security/            # Env sanitizer, secret redactor, path guard
│   │   ├── mcp/                 # (planned) MCP server exposing Meridian tools
│   │   └── api/                 # state, serializers, routes/ (REST, SSE, WS)
│   └── tests/                   # flat pytest suite + fakes/ (recorded CLI streams)
├── frontend/
│   ├── package.json
│   └── src/
│       ├── app/                 # Next.js App Router pages
│       ├── components/          # Monochrome UI primitives & feature views
│       ├── hooks/               # Live WebSocket/SSE hooks
│       └── lib/                 # Typed API client & formatters
├── docs/                        # Shared architecture, contracts & trackers
└── scripts/                     # Secret scanner & CLI probes
```

## 3. Isolation Boundaries

- **Config & State**: Stored exclusively under `~/.meridian/` (`MERIDIAN_HOME` override for tests).
- **Subprocess Environment**: No agent inherits Meridian's environment. Each gets
  an allow-list of OS essentials plus only its own additions (see `SECURITY.md`).
  This is required, not cosmetic: a Meridian started from inside a `cpro`
  session carries `CLAUDE_CONFIG_DIR=~/.claude-pro`, which would silently turn
  the Gemini-backed `claude` into Claude Pro.
- **Process launch**: argv lists via `create_subprocess_exec` (no shell); `.cmd`/`.bat`
  refused; output bounded; timeout/cancel kill the whole process tree.
- **No Cross-Contamination**: Meridian never writes to Catalyst, any agent's
  config directory (`~/.claude/`, `~/.claude-pro/`, Antigravity's), the user's
  environment, or global Git config. It *reads* only the User-scope routing
  variables needed to launch the Gemini-backed agent.

## 4. Orchestration

- **Plan**: each execution mode becomes a step graph (`decomposer.plan`):
  single → 1 step; parallel → N independent; pipeline → chain; cross_review →
  execute + review (reviewer ≠ author); consensus → N independent + synthesize.
- **Route**: if no primary agent is given, `router.route` picks one from role
  keywords in the task text, skipping agents whose last probe was unavailable.
- **Run**: the scheduler runs ready steps concurrently (one at a time per
  agent, since each agent has one worktree), persists every event as a
  redacted, seq-ordered log row, and publishes it to SSE/WebSocket clients.
- **Review**: a review step's verdict is taken only from an explicit first-line
  `APPROVED` / `CHANGES_REQUESTED` / `REJECTED`; otherwise it stays `pending`.
- **Context**: shared-context entries for an execution, and clipped outputs of
  dependency steps, are included in later prompts (token-bounded).

## 5. Phase 4–6 architecture (0.2.0)

- **Request path:** dashboard → BFF (token server-side, CSRF header, path allow-list) → FastAPI (TrustedHost → rate limit → RequestGuard → CORS → bearer auth) → routes → `ExecutionScheduler`.
- **Task creation:** `analyzer.analyze` (auto mode) → `decomposer.plan` (step graph, bounded review rounds) → `approvals.approval_reasons` → persistent approval row when gated.
- **Execution:** the scheduler runs ready steps concurrently under per-agent locks and a global slot semaphore; each step gets a budgeted prompt (`prompts.build_step_prompt`: findings, memory, files, messages-as-data, prior output) and CLI flags from `claude_code.permission_args` (`--settings` JSON). Workspace-edit steps are bracketed by `workspace_guard` snapshots; reviews feed `_reviews`/`_finding_refs` for loop control and resolution tracking; completed runs may be verified by `verification.run_checks`; plans, reviews and decisions produce memory proposals.
- **Single decision path** for approvals: `ExecutionScheduler.decide` (compare-and-set on run status and request status).
- **Operations:** `scripts/meridian.ps1` + `meridian.ops.doctor` / `meridian.ops.backup`; `meridian.logging_setup` (JSONL, redacted, rotating); `/api/v1/diagnostics/*`.
