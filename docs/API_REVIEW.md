# Independent Security & Contract Review: API Contracts & Database Schema

**Reviewer:** `gemini`  
**Targets:** `docs/API_CONTRACTS.md`, `docs/DATABASE_SCHEMA.md`  
**Reference ADRs:** ADR-001, ADR-002, ADR-003, ADR-005  

---

## 1. Executive Summary

Both `docs/API_CONTRACTS.md` and `docs/DATABASE_SCHEMA.md` are well-structured, consistent on core entity names and enums, and align with ADR-001 through ADR-005. However, independent review identifies **6 concrete contract and security gaps** that should be addressed in the backend implementation (`backend/meridian/`) before production use.

---

## 2. API Contract Findings (`docs/API_CONTRACTS.md`)

| ID | Severity | Endpoint / Section | Finding | Recommendation |
|---|---|---|---|---|
| API-01 | **High** | `GET /health` | Response includes `"meridian_home": "C:\\Users\\tirth\\.meridian"`, exposing an internal filesystem user path on an unauthenticated endpoint. | Redact or omit absolute host paths in `GET /health`, or return a boolean `home_writable: true` instead. |
| API-02 | **High** | `POST /api/v1/tasks` | No validation rule documented for `target_agents` vs `primary_agent`/`reviewer_agent`, nor max length bounds on `title`, `prompt`, or `metadata` JSON size. | Enforce `len(prompt) <= 64_000`, `len(title) <= 200`, non-empty `target_agents`, and `primary_agent != reviewer_agent` when `mode == "cross_review"`. |
| API-03 | **Medium** | `WS /ws/executions/{execution_id}` & `SSE /stream` | No heartbeat interval, max message size, or backpressure/disconnect cleanup contract specified. | Document heartbeat interval (e.g., 15s), bounded log line length, and `SecretRedactor` enforcement prior to frame emission. |
| API-04 | **Medium** | `GET /api/v1/executions` & `GET /api/v1/executions/{id}/logs` | `limit` and `offset` lack upper bounds; unbounded `limit` could cause memory/SQLite contention. | Cap `limit` at `100` for executions and `500` for logs (`ge=1, le=500`). |
| API-05 | **Low** | `POST /api/v1/reviews` & `PATCH /api/v1/reviews/{review_id}` | `PATCH` does not explicitly restate that `reviewer_agent` cannot be mutated to equal `author_agent`. | Make `author_agent` and `reviewer_agent` immutable on `PATCH`, or re-run the `!=` invariant check. |
