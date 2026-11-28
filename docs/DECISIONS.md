# Meridian Architectural Decision Records (ADRs)

This document tracks all formal architectural and engineering decisions made across the Meridian project.

---

## ADR-001: Backend Framework Selection
- **Status:** Accepted
- **Context:** Meridian coordinates multiple long-running asynchronous CLI tasks, requires high-throughput WebSocket/SSE streaming, and needs strict type safety.
- **Decision:** FastAPI with Pydantic v2 and Python asyncio.
- **Consequences:** Native async support for subprocess streaming and WebSocket connections; automatic OpenAPI docs; strong schema validation.

---

## ADR-002: Persistence Layer
- **Status:** Accepted
- **Context:** Meridian needs a zero-friction, self-contained local storage engine that requires no external service installation.
- **Decision:** SQLite via SQLAlchemy 2.0 with `aiosqlite` async driver. Default path: `~/.meridian/meridian.db`.
- **Consequences:** Eliminates external DB dependencies; enables easy teardown and backup; path configurable via `MERIDIAN_HOME` for testing.

---

## ADR-003: Subprocess and Environment Isolation
- **Status:** Accepted
- **Context:** Running AI agent CLIs must not leak host secrets, modify host configurations, or interfere with other agent sessions (e.g., Catalyst).
- **Decision:** All CLI adapters execute via `subprocess.Popen` with `shell=False`, clean environment variable allowlists, dedicated working directories (isolated worktrees), and standard stream redirection.
- **Consequences:** Eliminates shell injection risks; guarantees zero secret inheritance; enforces filesystem boundaries.

---

## ADR-004: Frontend Architecture & Monochrome Design System
- **Status:** Accepted
- **Context:** The dashboard requires high readability, low cognitive load, real-time log streaming, and responsive execution controls.
- **Decision:** Next.js (App Router, TypeScript) with Tailwind CSS implementing a strict high-contrast monochrome design system (black, white, grays, and precise status indicators).
- **Consequences:** Modern React Server Components architecture; lightweight client bundles; clean, professional engineering aesthetic.

---

## ADR-005: Inter-Agent Cross-Review Protocol
- **Status:** Accepted
- **Context:** Multi-agent outputs require validation before integration; no agent may approve its own code or plan.
- **Decision:** Invariant enforcement: `reviewer_agent != author_agent` at both the API schema level and database constraint level.
- **Consequences:** Guarantees independent evaluation of all code, plans, and architectural proposals.
