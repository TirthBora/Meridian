# Meridian Architecture

> **Status:** PROPOSAL v0.1 — authored by Agent 03 (Claude Pro, lead architect).
> Requires independent review by Agent 01 (Gemini-backed) and Agent 02
> (Antigravity) before implementation. Review outcomes go in
> [`DECISIONS.md`](DECISIONS.md).

## 1. The three agents (verified environments)

Meridian drives three **independent** AI execution environments that already
exist on the host. Meridian never creates, modifies or stores their
authentication or routing — it only launches them with a controlled process
environment. All facts below were verified on 2026-11-28; see
[`CLI_VERIFICATION.md`](CLI_VERIFICATION.md).

| ID | Name | Launch | Engine | Model routing (verified) | Role |
|---|---|---|---|---|---|
| `gemini` | Gemini-backed Claude Code | `claude` | Claude Code 2.1.332 | Config `~/.claude`; User-scope `ANTHROPIC_BASE_URL=http://localhost:4000` → local LiteLLM proxy → Vertex AI Gemini (e.g. alias `claude-sonnet-5-5` → `gemini-3.8-flash`) | Research, security, independent architecture review, validation, optimization |
| `antigravity` | Antigravity Pro | `agy` | agy 1.5.19 | Antigravity's own auth; model not reported in output | Frontend, UI/UX, dashboard, frontend integration |
| `cpro` | Claude Pro | `cpro` | Claude Code 2.1.332 | Config `~/.claude-pro`; all `ANTHROPIC_*` routing vars stripped → Anthropic directly (Claude Pro subscription; reports `claude-opus-5-5`) | Lead architect, backend, orchestration, MCP, integration |

`claude` and `cpro` share a binary but are **not interchangeable**: different
config directories, credentials, providers, models, costs and rate limits.
They get separate adapters.

### Branch / worktree mapping

| Agent | Branch | Worktree |
|---|---|---|
| `cpro` | `agent/claude-backend-orchestration` | `~/meridian-worktrees/claude-backend-orchestration` |
| `gemini` | `agent/gemini-research-security-validation` | `~/meridian-worktrees/gemini-research-security-validation` |
| `antigravity` | `agent/antigravity-frontend-dashboard` | `~/meridian-worktrees/antigravity-frontend-dashboard` |

## 2. System overview

```
 Browser ── Next.js dashboard (Antigravity) ──REST/SSE──┐
                                                        ▼
 ┌─────────────────────────── Meridian backend (FastAPI) ───────────────────────────┐
 │  API layer ── Task service ── Planner (decompose) ── Router (assign by role)      │
 │                                     │                                            │
 │                               Scheduler (asyncio; per-agent concurrency limits)  │
 │                                     │                                            │
 │                          Run supervisor (spawn, stream, cancel, timeout)         │
 │              ┌──────────────────────┼──────────────────────┐                     │
 │   GeminiBackedClaudeAdapter   AntigravityAdapter    ClaudeProAdapter             │
 │              │                      │                      │                     │
 │      Event normalizer ─► Event bus ─► SQLite (runs, events, usage, reviews)      │
 │                                     └─► SSE fan-out to dashboard                 │
 │  MCP server: exposes Meridian tasks/context/reviews to the agents themselves     │
 └──────────────────────────────────────────────────────────────────────────────────┘
          │ subprocess, own env, cwd = agent worktree
          ▼
     claude (→ proxy → Gemini)        agy (Antigravity)        cpro (→ Anthropic)
```

## 3. Components

### 3.1 Adapters (`backend/meridian/adapters/`)
One class per environment implementing the `AgentAdapter` contract in
[`API_CONTRACTS.md §2`](API_CONTRACTS.md#2-agent-adapter-contract). An adapter
is responsible for exactly four things:

1. **Environment construction** — build the child's env from a minimal
   allow-list, never from the parent session wholesale (see §5).
2. **Command construction** — argv for non-interactive, streaming execution.
3. **Event normalization** — translate the CLI's NDJSON stream into Meridian
   `AgentEvent`s.
4. **Probe** — run the harmless verification prompt and report identity.

Adapters never write to the agents' config directories.

### 3.2 Run supervisor
Spawns the adapter's process with `asyncio.create_subprocess_exec`, reads
stdout line-by-line, hands each line to the adapter's normalizer, and enforces
timeouts and cancellation (terminate → grace period → kill the whole process
tree, since all three CLIs spawn children on Windows).

### 3.3 Planner, router, scheduler
- **Planner** turns a task into subtasks. V1: the lead agent (`cpro`) is asked
  for a JSON plan validated against a schema; a manual plan is also accepted.
- **Router** assigns each subtask an agent by `role` (backend → `cpro`,
  frontend → `antigravity`, research/security/review → `gemini`), overridable
  per subtask.
- **Scheduler** runs ready subtasks concurrently, honouring dependencies and a
  per-agent concurrency limit (default 1 — each agent owns a single worktree).

### 3.4 Cross-review
Every completed subtask that produced changes gets a review run by a
**different** agent (default reviewer map: `cpro`→`gemini`,
`antigravity`→`gemini`, `gemini`→`cpro`). Reviews are stored with a verdict
(`approve` / `request_changes` / `comment`). A subtask can't be accepted
without an `approve` from a non-author agent — enforced in the service layer,
not just the UI.

### 3.5 Shared context
- **Files:** `docs/` in the repo (contracts, decisions, status).
- **Runtime:** the MCP server exposes `get_task`, `get_context`,
  `post_note`, `submit_review` so agents can read/write shared state while running.
- **Prompt preamble:** every run includes the task, the agent's role, its
  worktree path and relevant contract excerpts.

### 3.6 Persistence
SQLite (via SQLAlchemy 2.x) at `~/.meridian/meridian.db`. Schema in
[`DATABASE_SCHEMA.md`](DATABASE_SCHEMA.md).

### 3.7 Usage accounting
Token counts come from each CLI's final `result` event. Cost needs care:

| Agent | Tokens | Cost |
|---|---|---|
| `cpro` | from `result.usage` | `total_cost_usd` is an API-price *estimate*; actual billing is the Pro subscription → recorded as `estimated`, plan = subscription |
| `gemini` | from `result.usage` | Claude Code's `total_cost_usd` uses **Anthropic** prices for a Gemini model → **wrong**; recorded as `unknown` unless LiteLLM spend data is available |
| `antigravity` | `input/output/thinking/cache_read` | not reported → `unknown` |

The dashboard must never present an estimated or unknown cost as exact.

## 4. Execution modes
`single`, `parallel`, `pipeline`, `cross_review`, `consensus` — defined in
[`API_CONTRACTS.md §4`](API_CONTRACTS.md#4-execution-modes).

## 5. Isolation & security
- **Child env allow-list.** Start from OS essentials (`PATH`, `SYSTEMROOT`,
  `USERPROFILE`, `APPDATA`, `LOCALAPPDATA`, `TEMP`, `TMP`, `HOME`,
  `COMSPEC`, `PATHEXT`), then add only what the adapter needs.
- **Strip parent-session leakage.** `CLAUDECODE`, `CLAUDE_CODE_*`,
  `CLAUDE_CONFIG_DIR`, `CLAUDE_PID` and `ANTHROPIC_*` are never inherited —
  verified necessary: launched from inside a `cpro` session, a plain `claude`
  would otherwise silently run as Claude Pro.
- **Per-agent routing**:
  - `gemini`: add `ANTHROPIC_BASE_URL` / `ANTHROPIC_API_KEY` read from the
    **User-scope** environment at launch (the same source a fresh shell uses).
    Values are never logged or stored.
  - `cpro`: set `CLAUDE_CONFIG_DIR=%USERPROFILE%\.claude-pro`; no
    `ANTHROPIC_*` (mirrors the user's `claude-pro.cmd` wrapper).
  - `antigravity`: no additions.
- **cwd = the agent's own worktree.** An agent is never launched in another
  agent's worktree.
- **Meridian state** lives only in `~/.meridian/`.
- **Secrets** never appear in the DB, event stream, logs or Git — the
  event normalizer redacts known secret patterns before persisting.
- **Permissions.** Agents run without blanket permission bypass by default;
  per-run tool permissions are an explicit, recorded setting.

## 6. Repository layout
```
backend/meridian/{api,adapters,orchestration,mcp,db,events}/
backend/tests/
frontend/            # Next.js (Antigravity)
docs/                # shared contracts & records
scripts/             # repo tooling (secret scan, probes)
```
