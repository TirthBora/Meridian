# Meridian API Contracts (v1)

> **Status:** PROPOSAL — examples and behaviour updated by Claude Pro (`cpro`) on
> `recovery/claude-backend` to match the implemented backend. Dashboard field
> differences are resolved in [`API_COMPAT.md`](API_COMPAT.md). Pending review.

Base URL: `http://localhost:8000` (configurable via `NEXT_PUBLIC_API_URL`)  
All timestamps are ISO-8601 UTC strings. All IDs are UUIDv4 strings.  
Paths are never returned as absolute local paths; the home directory is shown as `~`.  
**Authentication (SEC-02):** every endpoint except `GET /health` requires
`Authorization: Bearer <token>` (token file `~/.meridian/auth/api_token`; never
returned by the API). Missing/invalid → `401` with `WWW-Authenticate: Bearer`.
Requests with a non-allow-listed `Origin` or `Sec-Fetch-Site: cross-site` → `403`;
unknown `Host` → `400`. Browsers must go through the dashboard's server side
(see `SECURITY.md` §5).

### `POST /api/v1/executions/{execution_id}/ws-ticket`
Bearer-protected. Returns `{ "ticket", "expires_in": 60, "subprotocols":
["meridian.v1", "meridian.ticket.<ticket>"], "url": "/ws/executions/{id}" }`.
The ticket is single-use and bound to this execution. `404` if unknown.

## Enums

- `AgentId`: `"claude" | "gemini" | "antigravity"`
- `AgentHealth`: `"ready" | "busy" | "unavailable" | "degraded"`
- `ExecutionMode`: `"single" | "parallel" | "pipeline" | "cross_review" | "consensus"`
- `ExecutionStatus`: `"pending" | "running" | "paused" | "completed" | "failed" | "cancelled"`
- `StepStatus`: `"pending" | "running" | "completed" | "failed" | "skipped" | "cancelled"`
- `ReviewDecision`: `"pending" | "approved" | "changes_requested" | "rejected"`

---

## 1. Health

### `GET /health`
Response `200`:
```json
{
  "status": "ok",
  "service": "meridian-backend",
  "version": "0.1.0",
  "meridian_home": "~/.meridian",
  "database": "connected"
}
```

---

## 2. Agents

### `GET /api/v1/agents`
Response `200`:
```json
{
  "agents": [
    {
      "id": "claude",
      "name": "Claude Pro",
      "role": "Lead architect, backend, orchestration, MCP, integration",
      "cli_command": "cpro",
      "cli_version": "2.1.332 (Claude Code)",
      "available": true,
      "health": "ready",
      "branch": "agent/claude-backend-orchestration",
      "worktree_path": "~/meridian-worktrees/claude-backend-orchestration",
      "capabilities": ["backend", "orchestration", "code", "database", "mcp", "integration"],
      "last_probed_at": "2026-11-28T17:30:00Z",
      "provider": "anthropic",
      "model": "claude-opus-5-5",
      "model_verified": true,
      "auth_profile": "claude-pro profile (~/.claude-pro)",
      "health_detail": null
    }
  ]
}
```
Agent ids map to environments: `claude` → `cpro`, `gemini` → `claude` (Gemini-backed via LiteLLM), `antigravity` → `agy`.

### `POST /api/v1/agents/{agent_id}/probe?deep=false`
Cheap probe (default): runs `--version` and the provider health check (for
`gemini`, the LiteLLM proxy's `/health/liveliness`). `deep=true` also runs the
harmless prompt `Reply with exactly the text MERIDIAN_ADAPTER_OK…` and **spends
tokens**; only a deep probe sets `model`, and `model_verified` is true only if
the CLI itself reported the model. Returns the updated `AgentSummary`.

---

## 3. Tasks & Executions

### `POST /api/v1/tasks`
Create and optionally start a task execution.
Request:
```json
{
  "title": "Implement health endpoint",
  "prompt": "Add GET /health with DB connectivity check",
  "mode": "cross_review",
  "primary_agent": "claude",
  "reviewer_agent": "gemini",
  "target_agents": ["claude", "gemini"],
  "auto_start": true,
  "metadata": {}
}
```
Response `201`:
```json
{
  "task": {
    "id": "uuid",
    "title": "Implement health endpoint",
    "prompt": "Add GET /health with DB connectivity check",
    "mode": "cross_review",
    "status": "running",
    "created_at": "2026-11-28T16:30:00Z"
  },
  "execution": {
    "id": "uuid",
    "task_id": "uuid",
    "mode": "cross_review",
    "status": "running",
    "started_at": "2026-11-28T16:30:00Z",
    "completed_at": null,
    "steps": []
  }
}
```

### `GET /api/v1/tasks`
Returns `{ "tasks": TaskSummary[], "total": number }`.

### `GET /api/v1/executions`
Query params: `status?`, `mode?`, `limit?`, `offset?`.  
Returns `{ "executions": ExecutionSummary[], "total": number }`.

### `GET /api/v1/executions/{execution_id}`
Returns `ExecutionDetail` including `steps[]`, `reviews[]`, and `usage_summary`.

### Execution Lifecycle Controls
- `POST /api/v1/executions/{execution_id}/start` -> `200 ExecutionDetail` (only `pending`)
- `POST /api/v1/executions/{execution_id}/pause` -> `200 ExecutionDetail` (only `running`; stops dispatch of further steps — a step already running is **not** suspended and runs to completion; use `cancel` for immediate termination. While paused, `active_step_ids` lists still-running steps and `lifecycle_note` states this in plain language)
- `POST /api/v1/executions/{execution_id}/resume` -> `200 ExecutionDetail` (only `paused`)
- `POST /api/v1/executions/{execution_id}/cancel` -> `200 ExecutionDetail` (kills running agent process trees; remaining steps `cancelled`)
- `POST /api/v1/executions/{execution_id}/retry` -> `200 ExecutionDetail` of a **new** execution of the same task (only `failed`/`cancelled`)

Invalid transitions return `409`; unknown ids `404`. `POST /api/v1/tasks` returns
`422` when the mode cannot be planned (e.g. cross_review with reviewer = author,
or the same agent twice in parallel/consensus).

`ExecutionDetail.usage_summary` contains `cost_bases`; `estimated_cost_usd`
sums only `estimated` records (see §5).

### `GET /api/v1/executions/{execution_id}/logs`
Query params: `after_seq?`, `limit?`.  
Returns `{ "logs": ExecutionLogEntry[] }`.

### Live Streaming
- `WS /ws/executions/{execution_id}?after_seq=N` — requires an allow-listed
  `Origin` (else close `4403`) and subprotocols `["meridian.v1",
  "meridian.ticket.<ticket>"]` with a valid ticket (else `4401`); accepted
  connections negotiate `meridian.v1`. Streams JSON frames:
  `{ "type": "log" | "step_update" | "execution_status" | "heartbeat", "payload": { ... }, "timestamp": "..." }`
- `GET /api/v1/executions/{execution_id}/stream?after_seq=N` — Server-Sent Events (`text/event-stream`) with identical frames; log frames carry `id: <seq>` and `Last-Event-ID` is honoured.

Both first replay persisted log frames after `after_seq`, then the current
`execution_status`, then live frames; both close after a terminal
`execution_status`. Every payload contains `execution_id`; log payloads contain
`seq, step_id, agent_id, level, source, stream, message, timestamp`. Heartbeats
are sent every 15 s of silence. Unknown executions: SSE `404`, WS close `4404`.

---

## 4. Cross-Reviews

### `GET /api/v1/reviews`
Query params: `decision?`, `reviewer_agent?`.  
Returns `{ "reviews": ReviewRecord[], "total": number }`.

### `POST /api/v1/reviews`
Create or submit a cross-review. **Invariant:** `reviewer_agent` MUST NOT equal `author_agent` (`422` if violated).
`step_id` is optional and nullable everywhere (`string | null`): `null` means an
execution-level review. If `step_id` is given it must belong to `execution_id` and have been executed by
`author_agent` (`422` otherwise). Findings use `{severity: info|warning|error,
message, file?, line?, category?, suggestion?}`; `description`/`file_path`/`line_number`
are accepted as input aliases. Automated cross_review executions create their
review row themselves; the verdict is `pending` unless the reviewer's first line
is exactly `APPROVED`, `CHANGES_REQUESTED` or `REJECTED`.
Request:
```json
{
  "execution_id": "uuid",
  "step_id": "uuid",
  "author_agent": "claude",
  "reviewer_agent": "gemini",
  "decision": "approved",
  "summary": "Verified env isolation and schema validation.",
  "findings": []
}
```
Response `201`: `ReviewRecord`.

### `PATCH /api/v1/reviews/{review_id}`
Update review decision/findings.

---

## 5. Analytics & Usage Accounting

Only figures the CLIs actually report are stored; Meridian estimates nothing.
Each usage record has a `cost_basis`:
`estimated` (Claude Pro: Claude Code's API-list-price figure; real billing is the
subscription), `unreliable` (Gemini-backed: Claude Code prices Gemini at
Anthropic rates, so the figure is discarded and stored as 0), `unavailable`
(agy reports no cost). Cost totals include `estimated` records only, and the
response adds `cost_is_partial` and per-agent `cost_bases`.

### `GET /api/v1/analytics/summary`
Response `200`:
```json
{
  "total_executions": 12,
  "completed_executions": 10,
  "failed_executions": 1,
  "total_input_tokens": 24500,
  "total_output_tokens": 11200,
  "total_estimated_cost_usd": 0.142,
  "avg_duration_ms": 1840.5,
  "by_agent": [
    {
      "agent_id": "claude",
      "executions": 6,
      "input_tokens": 14000,
      "output_tokens": 6000,
      "estimated_cost_usd": 0.084,
      "avg_duration_ms": 1950.0,
      "success_rate": 1.0
    }
  ]
}
```

---

## 6. Shared Context Bus

### `GET /api/v1/context`
Query params: `execution_id?`, `author_agent?`, `limit?`.  
Returns `{ "entries": SharedContextEntry[] }`.

### `POST /api/v1/context`
Request:
```json
{
  "execution_id": "uuid-or-null",
  "author_agent": "claude",
  "topic": "api-contract",
  "content": "FastAPI /api/v1/executions router ready for frontend integration."
}
```
Response `201`: `SharedContextEntry`.

## Phase 4–6 additions (0.2.0)

All routes need the bearer token (the BFF adds it server-side). Mutations are rate-limited (429 + Retry-After).

| Method | Path | Notes |
|---|---|---|
| POST | `/api/v1/tasks/plan` | Dry run of `POST /tasks` (body identical): `{mode, primary_agent, analysis, approval_reasons, relevant_files, steps[]}`. Nothing stored. |
| POST | `/api/v1/tasks` | New fields: `mode: "auto"`, `review_rounds` (1–3), `verify_tests`. 429 if `max_active_executions` reached (task kept, not started). |
| GET | `/api/v1/approvals?status&execution_id&task_id` | Persistent requests; expired ones are swept first. |
| POST | `/api/v1/approvals` | Agent/orchestrator request (`requested_by_agent` ∈ claude, gemini, antigravity, meridian). Grants nothing. |
| POST | `/api/v1/approvals/{id}/decision` | `{decision: approved|rejected, note}`. Human only (403 otherwise), final (409 on repeat/expired). Approving an execution's request starts it. |
| POST | `/api/v1/executions/{id}/approve` · `/reject` | Same decision path. Reject only while `waiting_for_approval`. |
| POST | `/api/v1/executions/{id}/follow-up` | New `require_approval`; inherits the parent's forced approval; sensitive follow-ups wait. |
| POST | `/api/v1/agents/{id}/instruction` | Now a scheduled single-mode task: 201 `{agent_id, task_id, execution_id, status, resumed_session}`; `resume_session` continues the agent's last CLI session. 422 for paused agents, 404 unknown. |
| GET | `/api/v1/messages/{id}/thread` | Message, ancestors and replies. |
| GET | `/api/v1/messages/context/{task_id}` | Grouped open questions/escalations, decisions, findings, results, files. |
| POST | `/api/v1/messages` | `sender` must be `user`; optional `parent_message_id` (marks the parent `read`). |
| GET/POST | `/api/v1/memory` | Search (`q, kind, status, include_superseded, limit`) → `{entries, total, returned}`; create (`status` fact/proposal). Entries carry `freshness`. |
| GET/PATCH | `/api/v1/memory/{id}` | Status fact/proposal/outdated; superseded entries are read-only (409). |
| POST | `/api/v1/memory/{id}/supersede` · GET `/history` | New version / version chain. |
| GET | `/api/v1/git/diff?agent&path` | Read-only, redacted, ≤200 KB; path must be worktree-relative. |
| GET | `/api/v1/diagnostics/health` · `/logs` · `/export` | Component health (no agent invoked) · structured log tail · redacted bundle. |

Review findings now carry `severity` ∈ critical/high/medium/low/info (legacy warning→medium, error→high), `evidence`, `impact`, `reproduction`, `recommendation`, `resolution`, `resolution_note`.
