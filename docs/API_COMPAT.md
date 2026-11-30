# API ⇄ Dashboard Compatibility

> **Status:** PROPOSAL — authored by Claude Pro (`cpro`) on `recovery/claude-backend`.
> Needs review by Antigravity (frontend integration) and the Gemini-backed agent (security).

The dashboard's types (`frontend/src/lib/types.ts`, branch
`agent/antigravity-frontend-dashboard` at `0579fd0`) diverge from
`API_CONTRACTS.md` in a few places. The backend resolves each one
**explicitly and additively**: contract fields stay, and the dashboard's
fields are added, derived from them. Nothing is renamed silently.
`backend/tests/test_frontend_compat.py` asserts every required dashboard field
on every endpoint and stream frame.

| Dashboard type | Dashboard expects | Contract field(s) | Backend resolution |
|---|---|---|---|
| `ExecutionStep` | `step_index` | `step_order` | both returned; `step_index == step_order` |
| `ExecutionStep` | `name` | — | derived: `"<StepType> - <agent display name>"` |
| `ExecutionStep` | `output_summary` | `output_text` | both; summary = first 280 chars |
| `ExecutionStep` | `input_tokens`, `output_tokens`, `estimated_cost_usd`, `error_message` | (usage table) | added per step from that step's usage records; cost counts only `estimated` basis |
| `ExecutionLogEntry` | `stream: stdout\|stderr\|system` | `source: scheduler\|stdout\|stderr\|review` | both; `scheduler`/`review` → `system` |
| `ExecutionLogEntry` | `timestamp` | `created_at` | both, same value |
| `ExecutionLogEntry` | `agent_id` | — | derived from the log's step |
| `ReviewFinding` | `message`, `file`, `line`, severity `info\|warning\|error` | earlier backend: `description`, `file_path`, `line_number`, `critical` | canonical output is the dashboard shape; legacy names still **accepted on input**; `critical` dropped |
| `ReviewRecord` | `step_id: string` (non-null) | nullable | **API-01: the contract is `step_id: string \| null`.** Automated reviews set it to the authored step; manual execution-level reviews return `null`. The field is always present. OpenAPI marks it nullable and not required; `test_review_step_id_is_nullable_everywhere` checks create, list, detail and the schema. **Required dashboard change (Antigravity):** `ReviewRecord.step_id` and `CreateReviewRequest.step_id` become `string \| null`, and the reviews UI must render a review without a step as execution-level. |
| `CreateTaskResponse` | `execution: ExecutionDetail` | contract showed a summary | full `ExecutionDetail` returned |
| `HealthResponse` | `meridian_home` | example showed an absolute path | returned as a display path (`~/.meridian`) |
| `AgentSummary` | `worktree_path` | example showed an absolute path | returned as a display path (`~/meridian-worktrees/...`) |

## Additions the dashboard may adopt (not required by its types)

- `AgentSummary`: `provider`, `model`, `model_verified`, `auth_profile`,
  `health_detail`, `last_probed_at`. `model` is null unless a *deep* probe saw
  the CLI report it; agy never reports a model.
- `ExecutionUsageSummary.cost_bases` and `AnalyticsSummary.cost_is_partial`:
  costs are summed only for the `estimated` basis (Claude Pro API-price
  estimate). Gemini-backed (`unreliable`) and agy (`unavailable`) costs are
  stored as 0 — the UI must not present totals as exact or complete.
- `POST /api/v1/agents/{id}/probe?deep=true` runs a harmless prompt and spends tokens.
- `POST /executions/{id}/retry` returns a **new** execution (different `id`).
- Lifecycle calls return `409` for invalid transitions (e.g. pausing a completed run).
- ORC-01: `ExecutionSummary/Detail` add `active_step_ids: string[]` and `lifecycle_note: string | null`. When paused with steps still running, the note says they continue and that cancel stops them. **Dashboard:** show the note next to the Pause control and offer Cancel; don't present Pause as "stop now".
- Stream log frames carry `seq`; on reconnect pass `after_seq` (WS query) or
  `Last-Event-ID` (SSE) to avoid duplicates.

## Dashboard changes after the security remediation

**Status: implemented on `integration/meridian-stable`** (Antigravity's BFF plus integration hardening; see `docs/INTEGRATION.md`). Contract alignment is checked mechanically by `backend/tests/test_frontend_contract.py`.

### Original requirements

1. **Backend-for-frontend.** Browser code must not call `http://127.0.0.1:8000`
   directly (CORS never allows `Authorization`). Add same-origin Next.js route
   handlers that read `~/.meridian/auth/api_token` server-side per request
   (respect `MERIDIAN_HOME`) and forward with `Authorization: Bearer <token>`.
   Never send the token to the client bundle or `NEXT_PUBLIC_*` variables.
2. **Live streams.** Get a ticket through a same-origin server route that calls
   `POST /api/v1/executions/{id}/ws-ticket`, then
   `new WebSocket("ws://127.0.0.1:8000/ws/executions/{id}", ["meridian.v1", "meridian.ticket." + ticket])`.
   Tickets are single-use and expire in 60 s: fetch a new one per (re)connect,
   and pass `?after_seq=<last seq>` to resume.
3. SSE (`/stream`) is bearer-protected, so it is only usable through the server route.
4. `ReviewRecord.step_id: string | null` (API-01) and `lifecycle_note` /
   `active_step_ids` (ORC-01) as described above.

## 0.2.0 compatibility notes
- Review finding `severity` is normalised to the five-level scale; old inputs are accepted.
- `POST /agents/{id}/instruction` response changed (task/execution ids instead of the CLI output); the dashboard reads the run from the execution page.
- `POST /messages` rejects `sender` other than `user` (422).
- Approval records add `reasons, risk, requested_by, decided_by, decided_at, expires_at, task_id`; `requested_by_agent` and `resolved_at` are kept.
