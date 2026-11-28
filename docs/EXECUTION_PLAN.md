# Meridian Execution Plan & Modes

> **Status:** PROPOSAL — updated by Claude Pro (`cpro`) on `recovery/claude-backend`
> to match `meridian/orchestration/`. Pending review.

## 1. Execution Modes → step graphs (`decomposer.plan`)

| Mode | Steps (agent ids) | Dependencies |
|---|---|---|
| `single` | 1 × execute on `primary_agent` (routed if omitted) | — |
| `parallel` | 1 execute per target (default all three) | none — run concurrently |
| `pipeline` | 1 execute per target, in order (default claude → gemini → antigravity) | each on the previous; prior output (clipped) is in the next prompt |
| `cross_review` | execute on author, review on reviewer | review on execute; reviewer ≠ author (default reviewer: claude→gemini, antigravity→gemini, gemini→claude) |
| `consensus` | 1 execute per target, then synthesize on primary (default claude) | synthesize on all executes |

An agent appears at most once in `parallel`/`consensus` (one worktree per
agent). Steps of the same agent never run concurrently.

## 2. Lifecycle State Machine

```
pending ──start──▶ running ──pause──▶ paused ──resume──▶ running
   │                  │                  │
   │                  ├── all steps ok ─────▶ completed
   │                  ├── any step failed ──▶ failed ──retry──▶ (new execution) pending → running
   └──cancel──┐       └──cancel─┐  ┌─cancel─┘
              ▼                 ▼  ▼
          cancelled ◀───────────────  ──retry──▶ (new execution)
```

- Pause stops dispatch of further steps; a running step continues (it is not
  suspended) and the API reports it in `active_step_ids` / `lifecycle_note`.
  Cancel kills running agent process trees immediately. Invalid transitions return 409.
- A failed step marks its dependants `skipped`; independent steps still run.
- Executions left running/paused by a crash are marked `failed` on startup.
- A completed `cross_review` means the review ran, not that it approved — the
  verdict lives in the review record.

## 3. Task Routing (`router.route`)

Used when `primary_agent` is omitted (single, cross_review, consensus without
targets). Scores agents by role keywords in the task title + prompt, skips
agents whose last probe was `unavailable`, prefers `claude` on ties.

- `claude`: backend, api, fastapi, database, schema, migration, orchestration, scheduler, mcp, adapter, server, endpoint, integration, python
- `gemini`: security, review, audit, research, vulnerability, validate/validation, test(s), performance, benchmark, token, optimize, threat
- `antigravity`: frontend, ui, ux, dashboard, nextjs/next.js, react, component, css, tailwind, page, layout, chart, design

Explicit `primary_agent` always wins.

## 4. Prompts & token budget (`orchestration/prompts.py`)

Each step prompt = one-line role preamble + task + up to 2,000 chars of
shared-context notes for the execution + dependency outputs clipped to 6,000
chars total (+ review/synthesis instructions). No repository dumps, no full
transcripts.
