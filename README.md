# MERIDIAN

**Unified Intelligence Infrastructure**
*Multiple Minds. One Intelligence.*

> **Status: pre-alpha / planning.** Nothing below is implemented yet unless it
> is explicitly marked **Implemented**. Everything else describes the planned
> design and may change as architecture decisions are recorded in
> [`docs/DECISIONS.md`](docs/DECISIONS.md).

---

## 1. Vision

Meridian is a collaborative multi-agent AI orchestration platform. Instead of
treating AI coding assistants as isolated chat windows, Meridian coordinates
several independent agent CLIs as a single engineering team:

- a **task** goes in,
- it is **decomposed** and **routed** to the agent best suited for each part,
- agents **execute concurrently** in isolated workspaces,
- their outputs are **cross-reviewed** by a different agent,
- results are **integrated**, and every step is visible on a live dashboard
  with accurate usage accounting.

The goal is a real orchestration platform, not a set of disconnected CLI
wrappers.

## 2. Three-Agent Architecture

| Agent | Role | Primary responsibilities |
|---|---|---|
| **Claude** (Claude Code CLI) | Backend & orchestration | FastAPI service, orchestration engine, scheduler, task routing, CLI adapters, MCP server, database, integration |
| **Gemini** (Gemini CLI) | Research, security & validation | Architecture research, security review, CLI compatibility, API and code review, tests, performance, token optimization, technical docs |
| **Antigravity** | Frontend & dashboard | Next.js app, monochrome design system, dashboard, workspace, agent management, execution monitoring, reviews UI, analytics, frontend tests |

Rules that hold across all agents:

- Each agent works only on its own branch, in its own Git worktree.
- No agent approves its own work; every merge needs an independent review.
- Agents communicate through shared records in `docs/` and, once built,
  through Meridian's own orchestration layer.

```
                ┌──────────────────────────────┐
                │      Dashboard (Next.js)      │
                └──────────────┬───────────────┘
                               │ REST + WebSocket/SSE
                ┌──────────────▼───────────────┐
                │   Meridian API (FastAPI)      │
                │  ┌────────┐ ┌──────────────┐  │
                │  │Planner │ │  Scheduler   │  │
                │  └───┬────┘ └──────┬───────┘  │
                │      │   Router    │          │
                │  ┌───▼─────────────▼───────┐  │
                │  │      CLI Adapters        │  │
                │  └──┬─────────┬─────────┬──┘  │
                └─────┼─────────┼─────────┼─────┘
                      ▼         ▼         ▼
                  Claude     Gemini   Antigravity
                   CLI        CLI       agent
              (isolated env + worktree per agent)
```

## 3. Planned Technologies

| Layer | Planned choice |
|---|---|
| Backend API | Python 3.11+, FastAPI, Pydantic |
| Orchestration | asyncio-based scheduler, subprocess-managed CLI adapters |
| Agent protocol | Model Context Protocol (MCP) server exposing Meridian tools |
| Persistence | SQLite for local development (SQLAlchemy); PostgreSQL optional later |
| Live updates | WebSocket / Server-Sent Events |
| Frontend | Next.js (App Router), TypeScript, monochrome design system |
| Testing | pytest (backend), Playwright / Vitest (frontend) |
| CI | GitHub Actions |

Final choices are recorded in `docs/DECISIONS.md`.

## 4. Execution Modes (planned)

- **Single** — one task is sent to one chosen agent.
- **Parallel** — independent subtasks run on several agents at the same time.
- **Pipeline** — output of one agent feeds the next (e.g. implement → review → test).
- **Cross-review** — one agent produces work and a *different* agent reviews it
  before it can be accepted.
- **Consensus** — several agents answer the same prompt; results are compared.

Every mode supports start, pause, cancel and retry, with live logs and status.

## 5. Repository Structure (planned)

```
meridian/
├── backend/            # FastAPI app, orchestration engine, adapters, MCP server
│   ├── meridian/
│   └── tests/
├── frontend/           # Next.js dashboard
├── docs/
│   ├── AGENT_PROTOCOL.md
│   ├── ARCHITECTURE.md
│   ├── API_CONTRACTS.md
│   ├── DATABASE_SCHEMA.md
│   ├── EXECUTION_PLAN.md
│   ├── INTEGRATION_STATUS.md
│   ├── DECISIONS.md
│   ├── KNOWN_ISSUES.md
│   ├── SECURITY.md
│   ├── TEST_STRATEGY.md
│   ├── COMMIT_TRACKER.md
│   └── agents/         # per-agent contribution records
└── README.md
```

### Branches

| Branch | Purpose |
|---|---|
| `main` | Stable, verified releases only |
| `develop` | Integration branch |
| `agent/claude-backend-orchestration` | Claude's workstream |
| `agent/gemini-research-security-validation` | Gemini's workstream |
| `agent/antigravity-frontend-dashboard` | Antigravity's workstream |

## 6. Installation & Setup

Verified on Windows 11 with Python 3.13 and Node.js 22 (integration branch).
Prerequisites: Git, Python 3.11+, Node.js 20+, pnpm, and the agent CLIs
(`cpro`, `claude` with its LiteLLM routing, `agy`), each already authenticated.

```bash
# backend (creates ~/.meridian, migrates the DB, creates the owner-only API token)
cd backend
python -m venv .venv && .venv/Scripts/python -m pip install -e ".[dev]"
.venv/Scripts/python -m uvicorn meridian.main:app --host 127.0.0.1 --port 8000

# dashboard (reads the token server-side; binds to 127.0.0.1:3000)
cd frontend
pnpm install --frozen-lockfile
pnpm build && pnpm start
```

Tests: `cd backend && .venv/Scripts/python -m pytest` and
`cd frontend && pnpm typecheck && pnpm test`. Starting tasks from the dashboard
runs the real agents (and spends tokens); for a no-cost end-to-end run use
`backend/tests/fakes/serve_fake_backend.py` with `frontend/scripts/e2e-local-check.mjs`.
Security model: `docs/SECURITY.md`.

## 7. Roadmap

1. **Foundation**: repository, README, branches, worktrees *(in progress)*
2. **Discovery**: inspect installed CLI versions and execution capabilities
3. **Contracts**: agree architecture, API contracts and DB schema in `docs/`
4. **Core backend**: FastAPI skeleton, DB models, task lifecycle
5. **Adapters**: Claude, Gemini and Antigravity CLI adapters with streaming
6. **Orchestration**: decomposition, routing, scheduler, concurrency
7. **MCP server**: expose Meridian tools to agents
8. **Dashboard**: live agent status, execution controls, logs, reviews, analytics
9. **Cross-review & integration tests**
10. **Usage accounting** and token optimization
11. **V1 acceptance** and merge to `main`

## 8. Security & Isolation Principles

- **No secrets in the repo.** Credentials are never committed, logged or
  written into source, scripts or docs.
- **Use existing CLI auth.** Meridian calls each CLI under the user's own
  existing authentication; it doesn't store or proxy passwords.
- **Dedicated config.** Meridian's runtime config lives in `~/.meridian/`.
  It does not modify Claude Code, Gemini CLI or Antigravity settings, global
  environment variables, or Git config.
- **Process isolation.** Each agent runs in its own subprocess with an explicit,
  minimal environment and its own working directory (Git worktree).
- **Project independence.** Meridian is fully separate from other projects
  (including Catalyst) and never touches their code.
- See [`docs/SECURITY.md`](docs/SECURITY.md) once published.

## 9. Contributing & Collaboration

- Work happens on the agent branches above; integrate into `develop` via pull
  requests with an independent review (no self-approval).
- Use [Conventional Commits](https://www.conventionalcommits.org/):
  `feat(scope): …`, `fix(scope): …`, `test(scope): …`, `docs(scope): …`.
- One meaningful change per commit, verified before it's committed. No empty or
  padding commits.
- Record contributions in `docs/COMMIT_TRACKER.md` and `docs/agents/`.
- Never force-push shared branches or rewrite another agent's commits.

## License

To be decided.
