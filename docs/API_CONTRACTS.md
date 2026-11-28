# Meridian API Contracts (v1)

Base URL: `http://localhost:8000` (configurable via `NEXT_PUBLIC_API_URL`)  
All timestamps are ISO-8601 UTC strings. All IDs are UUIDv4 strings.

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
  "meridian_home": "C:\\Users\\tirth\\.meridian",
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
      "name": "Claude Code",
      "role": "Backend & Orchestration",
      "cli_command": "claude",
      "cli_version": "2.1.332 (Claude Code)",
      "available": true,
      "health": "ready",
      "branch": "agent/claude-backend-orchestration",
      "worktree_path": "C:\\Users\\tirth\\meridian-worktrees\\claude-backend-orchestration",
      "capabilities": ["backend", "orchestration", "code", "refactor"]
    }
  ]
}
```

### `POST /api/v1/agents/{agent_id}/probe`
Triggers a live CLI capability & version check. Returns updated `AgentSummary`.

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
- `POST /api/v1/executions/{execution_id}/start` -> `200 ExecutionDetail`
- `POST /api/v1/executions/{execution_id}/pause` -> `200 ExecutionDetail`
- `POST /api/v1/executions/{execution_id}/resume` -> `200 ExecutionDetail`
- `POST /api/v1/executions/{execution_id}/cancel` -> `200 ExecutionDetail`
- `POST /api/v1/executions/{execution_id}/retry` -> `200 ExecutionDetail`

### `GET /api/v1/executions/{execution_id}/logs`
Query params: `after_seq?`, `limit?`.  
Returns `{ "logs": ExecutionLogEntry[] }`.

### Live Streaming
- `WS /ws/executions/{execution_id}` — streams JSON frames:
  `{ "type": "log" | "step_update" | "execution_status" | "heartbeat", "payload": { ... }, "timestamp": "..." }`
- `GET /api/v1/executions/{execution_id}/stream` — Server-Sent Events (`text/event-stream`) with identical event payloads.

---

## 4. Cross-Reviews

### `GET /api/v1/reviews`
Query params: `decision?`, `reviewer_agent?`.  
Returns `{ "reviews": ReviewRecord[], "total": number }`.

### `POST /api/v1/reviews`
Create or submit a cross-review. **Invariant:** `reviewer_agent` MUST NOT equal `author_agent` (`422` if violated).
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
