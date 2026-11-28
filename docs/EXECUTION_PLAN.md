# Meridian Execution Plan & Modes

## 1. Execution Modes

| Mode | Behavior |
|---|---|
| `single` | Routes the task to `primary_agent` (or auto-selected best-fit agent). |
| `parallel` | Fans out identical or decomposed subtasks across `target_agents` concurrently via `asyncio.gather` bounded by scheduler semaphore. |
| `pipeline` | Executes steps sequentially; each step receives the previous step's output as context. |
| `cross_review` | Step 1: `primary_agent` executes the task. Step 2: `reviewer_agent` (`!= primary_agent`) reviews Step 1's output and emits a `ReviewRecord`. |
| `consensus` | Sends the prompt to multiple `target_agents` concurrently and records a synthesis/comparison step. |

## 2. Lifecycle State Machine

```
pending ──start──▶ running ──pause──▶ paused ──resume──▶ running
                      │                 │
                      ├──complete──▶ completed
                      ├──error─────▶ failed ──retry──▶ pending/running
                      └──cancel────▶ cancelled
```

## 3. Task Routing Heuristics

- Keywords matching `api`, `fastapi`, `database`, `sql`, `scheduler`, `mcp`, `backend` -> `claude`
- Keywords matching `security`, `audit`, `review`, `test`, `benchmark`, `token`, `docs` -> `gemini`
- Keywords matching `ui`, `dashboard`, `nextjs`, `frontend`, `css`, `component`, `chart` -> `antigravity`
- Explicit `primary_agent` in the request always overrides automatic routing.
