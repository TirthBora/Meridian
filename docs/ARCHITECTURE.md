# Meridian Architecture

**Project:** MERIDIAN — Unified Intelligence Infrastructure  
**Tagline:** Multiple Minds. One Intelligence.

## 1. System Overview

Meridian coordinates three specialized AI engineering agents (`claude`, `gemini`, `antigravity`) through a unified FastAPI orchestration backend, an MCP server, a SQLite persistence layer, and a monochrome Next.js dashboard.

```
+-------------------------------------------------------------------+
|                 Next.js Monochrome Dashboard (3000)                |
|  Overview | Workspace | Agents | Executions | Reviews | Analytics  |
+---------------------------------+---------------------------------+
                                  | REST (/api/v1/*) + WS/SSE
+---------------------------------v---------------------------------+
|                    Meridian FastAPI Backend (8000)                 |
|  +--------------+  +--------------+  +-------------------------+   |
|  | Task Planner |  | Task Router  |  | Asyncio Scheduler       |   |
|  +------+-------+  +------+-------+  +------------+------------+   |
|         |                 |                       |                |
|  +------v-----------------v-----------------------v------------+   |
|  |                  Execution & Review Engine                  |   |
|  |   Modes: single | parallel | pipeline | cross_review |      |
|  |          consensus                                          |   |
|  +------+-----------------+-----------------------+------------+   |
|         |                 |                       |                |
|  +------v-------+  +------v-------+  +------------v------------+   |
|  | Claude       |  | Gemini       |  | Antigravity             |   |
|  | CLI Adapter  |  | CLI Adapter  |  | CLI Adapter             |   |
|  +------+-------+  +------+-------+  +------------+------------+   |
|         |                 |                       |                |
|  +------v-----------------v-----------------------v------------+   |
|  |  SQLite (~/.meridian/meridian.db)  |  MCP Server (stdio)    |   |
|  +-------------------------------------------------------------+   |
+-------------------------------------------------------------------+
```

## 2. Repository Layout

```text
meridian/
├── backend/
│   ├── pyproject.toml
│   ├── meridian/
│   │   ├── __init__.py
│   │   ├── main.py              # FastAPI app factory & lifespan
│   │   ├── config.py            # MeridianSettings (~/.meridian/)
│   │   ├── db/                  # SQLAlchemy models & session
│   │   ├── schemas/             # Pydantic v2 API contracts
│   │   ├── adapters/            # Base, Claude, Gemini, Antigravity CLI adapters
│   │   ├── orchestration/       # Decomposer, router, scheduler, modes, reviews
│   │   ├── security/            # Env sanitizer, secret redactor, path guard
│   │   ├── mcp/                 # MCP server exposing Meridian tools
│   │   └── api/                 # FastAPI routers & WebSocket/SSE handlers
│   └── tests/
│       ├── unit/
│       ├── api/
│       ├── security/
│       ├── integration/
│       └── performance/
├── frontend/
│   ├── package.json
│   └── src/
│       ├── app/                 # Next.js App Router pages
│       ├── components/          # Monochrome UI primitives & feature views
│       ├── hooks/               # Live WebSocket/SSE hooks
│       └── lib/                 # Typed API client & formatters
├── docs/                        # Shared architecture, contracts & trackers
└── scripts/                     # Secret scanner & CLI probes
```

## 3. Isolation Boundaries

- **Config & State**: Stored exclusively under `~/.meridian/` (`MERIDIAN_HOME` override for tests).
- **Subprocess Environment**: Each CLI adapter spawns subprocesses with `shell=False`, an explicit environment allowlist, and the agent's assigned working directory.
- **No Cross-Contamination**: Meridian never reads or modifies Catalyst, `~/.claude/`, `~/.gemini/`, or global Git config.
