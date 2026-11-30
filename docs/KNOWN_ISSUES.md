# Meridian Known Issues & Operational Constraints

This document tracks known constraints, workarounds, and resolved engineering issues.
Updated by Claude Pro (`cpro`) on `recovery/claude-backend`.

---

## 1. Active Constraints & Mitigations

### KI-015: WebSocket tickets are in-memory (single worker only)
- Tickets live in the backend process's memory. Run the backend as **one**
  process/worker (the default `uvicorn meridian.main:app`); with several
  workers a ticket issued by one would be rejected by another, and restarts
  invalidate outstanding tickets (clients simply request a new one).

### KI-016: Paid live test suite
- `frontend/src/test/live-integration.test.ts` calls `/retry`, which starts an
  execution. It is excluded from `pnpm test` and runs only with
  `MERIDIAN_LIVE_TESTS=1` and an explicit `MERIDIAN_BACKEND_URL`. Point it at
  `backend/tests/fakes/serve_fake_backend.py` unless paid runs are authorised.

### KI-017: Existing databases may refuse to start
- By policy (`meridian/db/migrate.py`), a database with tables but no Alembic
  version, or at an unknown revision, makes startup fail instead of being
  modified. Move the file aside to start fresh; older managed databases are
  backed up to `<MERIDIAN_HOME>/backups/db/` before upgrading.

### KI-001: Windows process-tree cleanup has one gap
- **Component:** `meridian/adapters/process.py`
- **Description:** Cancel/timeout kill the full tree via a Toolhelp tree walk
  (verified alone in tests) plus a Job Object. An orphan whose intermediate
  parent exits between two 0.5 s tree samples is caught **only** by the Job
  Object. Processes started by Microsoft Store-packaged executables are placed
  in their own package job and can escape it, so such fast orphans may survive.
  `claude.exe` and `agy.exe` are regular executables.
- **Mitigation:** Run the backend with a non-Store Python; leftover descendants
  that hold the output pipes are reaped after a grace period.

### KI-002: GitHub Fine-Grained Personal Access Token Scoping
- **Component:** Git / GitHub CLI
- **Description:** Fine-grained PATs require explicit repository inclusion or "All repositories" with "Contents: Read and write" to push commits and manage branches.
- **Resolution:** Token scopes verified and confirmed active with repository-level write permissions.

### KI-003: Pause does not suspend a running step
- **Description (ORC-01):** `pause` stops dispatch of further steps; a CLI step
  already running continues to completion. This is deliberate: suspending an
  agent process mid-step (e.g. freezing threads) is unsafe. It can hold file
  locks, half-written worktree changes and open network streams. Use `cancel` to
  stop immediately. The API exposes this via `active_step_ids` and
  `lifecycle_note` on executions.

### KI-004: Prompt length limit
- **Description:** Prompts are passed as argv; Windows limits command lines to
  ~32k chars, so prompts over `MERIDIAN_MAX_PROMPT_CHARS` (default 24,000) are
  rejected before launch. Dependency outputs are clipped to stay within it.

### KI-005: Local authentication trusts same-user processes (residual of SEC-02)
- **Description:** All non-health endpoints require the bearer token from the
  owner-only token file (SECURITY.md §5). Any process running as the same OS
  user can read that file, so the boundary is the user account, not the
  process. Administrators/SYSTEM can always take ownership of files.
- **Also:** the dashboard must adopt the backend-for-frontend flow (server-side
  token, browser gets only WS tickets) — a frontend change owned by Antigravity.
  Until it does, the current dashboard cannot call the API.

### KI-013: Public health endpoint
- `GET /health` stays unauthenticated for liveness checks; it returns status,
  service, version, `~/.meridian` (display path) and DB state only.

### KI-014: Streaming redaction is best-effort
- See SECURITY.md §4 "Residual limitations": unknown secret formats are missed
  unless loaded as literals; very long whitespace-free secrets may be redacted
  per window; an unterminated key block in deltas fails closed and hides the
  rest of that step's streamed text (final output is still redacted whole).

### KI-006: Model identity is not verifiable for agy
- **Description:** agy reports tokens but not its model, so the Antigravity
  agent's `model` stays null / `model_verified=false`. Claude Pro and
  Gemini-backed models are taken from the CLI's own stream (`message.model`).

### KI-007: Cost figures are partial by design
- **Description:** Claude Pro's `total_cost_usd` is an API-list-price estimate
  (billing is the subscription); the Gemini-backed figure is computed by Claude
  Code at Anthropic prices and is discarded; agy reports no cost. Totals cover
  `estimated` records only and responses flag `cost_is_partial`.

### KI-008: Claude Code warns about the Gemini model name
- **Description:** Running the Gemini-backed agent with `--model gemini-3.8-flash`
  prints `[claude-code:unrecognized_model] {"model":"gemini-3.8-flash",...}` on
  stderr (logged as a stderr line). The request is still served correctly by
  the LiteLLM proxy. Using a mapped alias such as `claude-sonnet-5-5` would
  avoid the warning but hides the real model in configuration.

### KI-009: Gemini-backed agent depends on the local proxy
- **Description:** If the LiteLLM proxy (default `localhost:4000`) is down, the
  `gemini` agent's probe reports `degraded` and its runs fail.

### KI-010: MCP server not implemented
- **Description:** The MCP server in the architecture is planned only;
  inter-agent context currently flows through `/api/v1/context` and prompts.

### KI-011: SQLite write concurrency
- **Description:** Each log line is its own short write transaction (WAL +
  5 s busy timeout). Very chatty parallel runs could contend; batching is a
  possible optimisation.

### KI-012: Dashboard types pending alignment (resolved in Phase 4)
- **Description:** The backend returns both contract and dashboard field names
  (see `API_COMPAT.md`); the dashboard should treat `ReviewRecord.step_id` as nullable.

### KI-015: Antigravity permission boundary cannot be enforced
agy has no equivalent of Claude Code's permission rules. Meridian refuses
`workspace_edit` work for Antigravity; read-only work relies on agy's own
defaults. Review this before reactivating Antigravity (docs/OPERATIONS.md).

### KI-016: Permission rules are enforced by Claude Code, not the OS
Agents run as the operator's OS user. The deny/allow rules (docs/SECURITY.md
§7.2) are enforced by the CLI and were verified against Claude Code 2.1.332
with a real-CLI matrix (scratchpad `real_perms.py`); a future CLI release could
change rule semantics. Re-run that matrix after upgrading Claude Code.

### KI-017: Session resumption depends on the CLI's local session store
`--resume` was verified (2026-11-29) to recall context across a fresh
backend/registry and a different working directory for both agents, and an
unknown session id fails explicitly ("No conversation found"). Sessions live
in the CLI profile directory; clearing it, or a CLI upgrade that changes the
store, makes old session ids fail. Meridian reports the failure, never starts
a new session silently.

### KI-018: Live integration-stable backend predates Phase 4
The running backend (integration-stable worktree) still uses the Phase 3
permission flags. The Phase 4 real-CLI matrix showed that, with those flags,
a workspace-edit agent could run `rm` and read `.env` files. Use read-only
tasks on it until the Phase 4 changes are approved and deployed.

## 2. Resolved

### R-005: Integration fixes (2026-11-29, `integration/meridian-stable`)
Job Object assignment race closed (suspended start); cross-process worktree
lock; safe migration policy; cancel/prepare race in the scheduler; BFF token
exfiltration, CSRF, redirect and bypass issues; SSE named events and endless
reconnects in the dashboard; `cost_bases` and six nullable fields aligned.
Details: `docs/INTEGRATION.md`.

### R-001: Duplicate models, Bases and enums (recovered 2026-11-28)
Two model layers (async package vs uncommitted sync module, each with its own
`Base`), two/three copies of each enum, and adapters importing names that did
not exist were consolidated on `recovery/claude-backend`.

### R-002: agy argument order (2026-11-28)
agy's `-p` takes the prompt as its value; the adapter now keeps them adjacent.
Found by a live run under the sanitized environment.

### R-004: Security audit remediations (2026-11-29)
SEC-01 (WebSocket Origin + single-use tickets), SEC-02 (local bearer
authentication, Origin/Host guards), ADP-01 (process-level routing fallback),
API-01 (nullable `step_id`), ORC-01 (explicit pause semantics) and SEC-03
(chunk-boundary/multi-line redaction) implemented on `recovery/claude-backend`;
pending independent re-review by the Gemini-backed agent.

### R-003: Windows `ProcessManager` (superseded)
The former `ProcessManager` (`taskkill` only after the root could already be
dead, thread-pool readline, `os.environ`-derived env) was replaced by
`ProcessRunner`.
