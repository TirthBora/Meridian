# MERIDIAN

**Unified Intelligence Infrastructure**
*Multiple Minds. One Intelligence.*

Meridian is a local workstation platform that coordinates independently
authenticated **real agent CLIs** as one engineering team. A task goes in; it is
analysed, routed by role, executed in isolated git worktrees, cross-reviewed by
a different agent, verified, and every step (plans, messages, findings, diffs,
tests, approvals, decisions) is visible on a live dashboard. Meridian never calls
model APIs directly and never merges, commits or pushes on its own.

Version **0.2.0** (see [`CHANGELOG.md`](CHANGELOG.md)). Verified on Windows 11,
Python 3.13, Node.js 22, Claude Code 2.1.332.

## 1. Agents

| Agent id | CLI / profile | Provider | Role |
|---|---|---|---|
| `claude` | Claude Code as `cpro`, `CLAUDE_CONFIG_DIR=~/.claude-pro` | Anthropic (Claude Pro subscription) | Architecture, backend, integration, main implementation, final synthesis |
| `gemini` | Claude Code as `claude`, default `~/.claude`, routed through a local LiteLLM proxy | Vertex AI (Gemini) | Research, security analysis, independent review, debugging, performance, validation |
| `antigravity` | `agy` | Antigravity | **Paused** (quota unavailable); adapter, worktree and panel preserved, never invoked until you reactivate it |

Each agent id is bound to exactly one CLI profile and provider; routing chooses
an agent, it can never change the account or provider behind it. The child
environment of every agent is built from an allow-list, so Claude Pro never
inherits the proxy settings and the Gemini-backed agent never sees the Claude
Pro profile.

## 2. Features

- **Execution modes:** Individual, Parallel, Cross-Review (implement → review →
  revise → reviewer verifies, at most 3 rounds, escalation if unresolved),
  Collaborative (lead plans and assigns file ownership → agents execute
  subtasks → lead integrates), Consensus (independent answers; agreements,
  disagreements and risks kept visible), Pipeline, and **Auto** (Meridian
  analyses the task and picks the mode and agents, recording why).
- **Plan preview** before anything runs; **approval gate** for sensitive work
  (commits, merges, pushes, deletions, migrations, auth/security/production
  config, dependency changes, paths outside the worktree): persistent, expiring,
  audited, never self-approvable.
- **Permission profiles** enforced by the CLI: read-only (default) and
  workspace-edit; destructive commands and credential reads always denied.
- **Structured agent messages** (assignment, plan, finding, question, response,
  review, decision, test result, integration result, escalation), threaded.
- **Project memory:** searchable facts vs proposals, versioned, flagged when the
  source files changed since it was written.
- **Verification:** Meridian itself runs the tests affected by an agent's
  changes; a failing check fails the run.
- **Process reliability:** PID tracking, Job-Object tree kill, timeouts,
  bounded concurrency, crash isolation, duplicate-start protection, restart
  recovery (runs marked interrupted, never silently re-run), native CLI session
  resume for follow-ups.
- **Git safety:** worktree/branch checks, merge-conflict preview, diff preview,
  detection of agent changes to files you had already modified.
- **Honest usage:** Claude Pro is a subscription (no invented per-token cost);
  Claude Code's dollar figure for Gemini is not trusted; tokens, cache tokens,
  requests, duration and retries are reported; missing data is marked.
- **Operations:** one launcher, doctor checks, unified health view, structured
  redacted logs, diagnostic export, verified backup/restore.

## 3. Architecture

```
 Browser ──► Next.js dashboard + BFF (127.0.0.1:3000; holds no token in the browser)
                │ REST (server-side bearer token)        ▲ WebSocket (single-use ticket)
                ▼                                        │
         FastAPI backend (127.0.0.1:8000) ── SQLite (WAL) in ~/.meridian
          analyzer → decomposer → scheduler → adapters ─┬─► cpro   (worktree claude-backend-orchestration)
          approvals · messages · memory · verification  ├─► claude ─► LiteLLM :4000 ─► Vertex AI
                                                         └─► agy    (paused)
```

Details: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md),
[`docs/API_CONTRACTS.md`](docs/API_CONTRACTS.md),
[`docs/DATABASE_SCHEMA.md`](docs/DATABASE_SCHEMA.md),
[`docs/SECURITY.md`](docs/SECURITY.md).

## 4. Requirements

Git; Python 3.11+; Node.js 18+ and pnpm (or npm); Claude Code
(`npm i -g @anthropic-ai/claude-code`) with a logged-in `~/.claude-pro`
profile for `cpro` and a `~/.claude` profile routed through LiteLLM
(`ANTHROPIC_BASE_URL` in your user environment); LiteLLM with your own config.
Meridian never logs in, switches accounts, or edits CLI/LiteLLM configuration.

## 5. Installation

```powershell
git clone https://github.com/TirthBora/Meridian.git meridian; cd meridian
cd backend;  python -m venv .venv; .venv\Scripts\python -m pip install -e ".[dev]"; cd ..
cd frontend; pnpm install --frozen-lockfile; cd ..
scripts\meridian.ps1 doctor        # explains anything missing; changes nothing
```

## 6. Start, stop, status

```powershell
scripts\meridian.ps1 start             # LiteLLM (if down) -> backend -> dashboard, health-checked, opens the browser
scripts\meridian.ps1 start -ApproveMigrations   # once, when the doctor says the database is behind (backup taken first)
scripts\meridian.ps1 status
scripts\meridian.ps1 stop              # stops only what the launcher started
```

Nothing already running is started twice; a service that fails to become
healthy is reported, never restarted in a loop.

## 7. Configuration

Environment variables (prefix `MERIDIAN_`, all optional): `HOME`
(`~/.meridian`), `PORT`, `PAUSED_AGENTS` (default `["antigravity"]`),
`MAX_CONCURRENT_EXECUTIONS` (3), `MAX_ACTIVE_EXECUTIONS` (20),
`DEFAULT_STEP_TIMEOUT_SEC` (900), `APPROVAL_TTL_HOURS` (24),
`RATE_LIMIT_PER_MINUTE` (240), `GEMINI_MODEL` (`gemini-3.8-flash`),
`CPRO_CONFIG_DIR`, `*_ACCOUNT_LABEL` (panel labels), `APPROVE_MIGRATIONS`.
Dashboard: `MERIDIAN_BACKEND_URL`, `MERIDIAN_DASHBOARD_ORIGINS`. Launcher:
`MERIDIAN_PYTHON`, `MERIDIAN_LITELLM_EXE`, `MERIDIAN_LITELLM_CONFIG`.
Full reference: [`docs/OPERATIONS.md`](docs/OPERATIONS.md).

## 8. Troubleshooting

Start with `scripts\meridian.ps1 doctor` and the dashboard **Health** page; each
problem comes with a remediation. Common cases (Gemini agent offline → LiteLLM
down; backend refuses to start → migration approval needed; `--resume` fails →
the CLI session was removed) are in [`docs/OPERATIONS.md`](docs/OPERATIONS.md).
Known limitations: [`docs/KNOWN_ISSUES.md`](docs/KNOWN_ISSUES.md).

## 9. Development

Tests: `cd backend; .venv\Scripts\python -m pytest` (uses fake CLIs, spends
nothing) and `cd frontend; pnpm typecheck; pnpm test; pnpm build`. Adding
agents, adapters, modes and migrations: [`docs/DEVELOPER.md`](docs/DEVELOPER.md).
Contributions use Conventional Commits; no agent approves its own work; never
force-push shared branches.

## License

To be decided.
