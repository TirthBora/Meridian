# Meridian Test Strategy & Verification Plan

## 1. Objectives & Quality Gates

Every component in Meridian must be accompanied by automated tests before merging to `develop` and `main`. No agent may approve its own code without independent review and passing test runs.

---

## 2. Test Architecture

```
backend/tests/
├── unit/
│   ├── test_config.py           # Configuration loading & home directory resolution
│   ├── test_models.py           # SQLAlchemy model definitions and relationships
│   ├── test_schemas.py          # Pydantic schema validation & serialization
│   ├── test_adapters.py        # BaseAdapter, ClaudeAdapter, GeminiAdapter, AntigravityAdapter
│   ├── test_decomposer.py      # Task decomposition logic
│   ├── test_router.py          # Agent capability-based routing
│   └── test_scheduler.py       # Asyncio execution queue & concurrency limits
├── security/
│   ├── test_redactor.py        # Secret redaction from stdout/stderr streams
│   ├── test_env_sanitizer.py   # Environment allowlist enforcement
│   └── test_path_guard.py      # Path traversal attack detection
├── api/
│   ├── test_health.py          # Health check endpoint
│   ├── test_agents_api.py      # Agent management & capability probing
│   ├── test_tasks_api.py       # Task creation & retrieval
│   ├── test_executions_api.py  # Execution lifecycle controls (start, pause, cancel)
│   ├── test_reviews_api.py     # Cross-review submission & invariant enforcement
│   └── test_analytics_api.py   # Usage accounting & token metrics
└── integration/
    ├── test_cross_review_flow.py # End-to-end multi-agent execution with review
    └── test_websocket_stream.py  # Real-time event streaming validation
```

---

## 3. Mandatory Review Invariant

Tests explicitly enforce that:
- An author agent cannot review its own work.
- Reviews with `decision="approved"` or `decision="changes_requested"` update execution states correctly.
- Security tests verify that simulated leaked keys are redacted before hitting logs or persistent storage.
