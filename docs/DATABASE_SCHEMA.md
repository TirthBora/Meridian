# Meridian Database Schema (SQLite / SQLAlchemy)

> **Status:** PROPOSAL — additions documented by Claude Pro (`cpro`) on
> `recovery/claude-backend`; implemented in Alembic revision `0001`. Pending review.

Database file: `~/.meridian/meridian.db` (configurable via `MERIDIAN_DB_PATH`).

Implementation rules:
- One declarative `Base` (`backend/meridian/db/base.py`) and one model package
  (`backend/meridian/db/models/`); async SQLAlchemy (`aiosqlite`) throughout.
- Schema changes only through versioned Alembic migrations (`backend/alembic/`);
  the app migrates to head on startup. `create_all` is not used at runtime.
- SQLite pragmas per connection: `foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=5000`.
- Datetimes are stored as UTC and returned timezone-aware.
- Log `message`, step `prompt`/`output_text`, error messages and shared-context
  `content` are stored **after** secret redaction.

## Documented additions to the original table definitions

| Table | Addition | Why |
|---|---|---|
| `agents` | `provider TEXT NULL`, `model TEXT NULL`, `model_verified BOOLEAN NOT NULL DEFAULT 0`, `auth_profile TEXT NULL`, `health_detail TEXT NULL` | Record identity per environment without secrets; `model` only when a CLI reported it |
| `execution_steps` | `error_message TEXT NULL`; `UNIQUE(execution_id, step_order)` | Per-step failure reason; stable ordering |
| `execution_logs` | `UNIQUE(execution_id, seq)`; `step_id ON DELETE SET NULL` | Gap-free, duplicate-free stream resume by `seq` |
| `usage_records` | `cache_read_tokens INTEGER`, `cache_write_tokens INTEGER`, `cost_basis TEXT NOT NULL DEFAULT 'unavailable'` (`estimated\|unreliable\|unavailable`), `provider TEXT NULL` | Honest accounting: costs are only trusted when basis is `estimated` |
| `shared_context_entries` | `execution_id` FK → `execution_runs.id ON DELETE SET NULL` | Context entries can't reference unknown executions |
| all child tables | FKs to `execution_runs.id ON DELETE CASCADE` | Deleting a run removes its steps, logs, reviews, usage |
| `reviews` | CHECK constraint `ck_reviews_independent_reviewer` (`reviewer_agent != author_agent`) | Self-review impossible at the DB level |

Agent rows are seeded idempotently on startup: `claude` → `cpro`,
`gemini` → `claude` (Gemini-backed), `antigravity` → `agy`.

## Tables

### 1. `agents`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `TEXT` | `PRIMARY KEY` | `"claude"`, `"gemini"`, `"antigravity"` |
| `name` | `TEXT` | `NOT NULL` | Display name |
| `role` | `TEXT` | `NOT NULL` | Assigned engineering role |
| `cli_command` | `TEXT` | `NOT NULL` | Executable name |
| `cli_version` | `TEXT` | `NULLABLE` | Detected CLI version |
| `available` | `BOOLEAN` | `NOT NULL DEFAULT 0` | Binary present & runnable |
| `health` | `TEXT` | `NOT NULL DEFAULT 'unavailable'` | `ready \| busy \| unavailable \| degraded` |
| `branch` | `TEXT` | `NOT NULL` | Assigned Git branch |
| `worktree_path` | `TEXT` | `NOT NULL` | Isolated Git worktree path |
| `capabilities_json` | `TEXT` | `NOT NULL DEFAULT '[]'` | JSON list of capability tags |
| `last_probed_at` | `DATETIME` | `NULLABLE` | Last probe timestamp (UTC) |

### 2. `tasks`
| Column | Type | Constraints |
|---|---|---|
| `id` | `TEXT` | `PRIMARY KEY` |
| `title` | `TEXT` | `NOT NULL` |
| `prompt` | `TEXT` | `NOT NULL` |
| `mode` | `TEXT` | `NOT NULL` |
| `primary_agent` | `TEXT` | `NULLABLE` |
| `reviewer_agent` | `TEXT` | `NULLABLE` |
| `target_agents_json` | `TEXT` | `NOT NULL DEFAULT '[]'` |
| `metadata_json` | `TEXT` | `NOT NULL DEFAULT '{}'` |
| `status` | `TEXT` | `NOT NULL DEFAULT 'pending'` |
| `created_at` | `DATETIME` | `NOT NULL` |

### 3. `execution_runs`
| Column | Type | Constraints |
|---|---|---|
| `id` | `TEXT` | `PRIMARY KEY` |
| `task_id` | `TEXT` | `FOREIGN KEY -> tasks.id, NOT NULL` |
| `mode` | `TEXT` | `NOT NULL` |
| `status` | `TEXT` | `NOT NULL DEFAULT 'pending'` |
| `error_message` | `TEXT` | `NULLABLE` |
| `started_at` | `DATETIME` | `NULLABLE` |
| `completed_at` | `DATETIME` | `NULLABLE` |
| `created_at` | `DATETIME` | `NOT NULL` |

### 4. `execution_steps`
| Column | Type | Constraints |
|---|---|---|
| `id` | `TEXT` | `PRIMARY KEY` |
| `execution_id` | `TEXT` | `FOREIGN KEY -> execution_runs.id, NOT NULL` |
| `step_order` | `INTEGER` | `NOT NULL` |
| `agent_id` | `TEXT` | `FOREIGN KEY -> agents.id, NOT NULL` |
| `step_type` | `TEXT` | `NOT NULL` (`execute \| review \| synthesize`) |
| `prompt` | `TEXT` | `NOT NULL` |
| `status` | `TEXT` | `NOT NULL DEFAULT 'pending'` |
| `output_text` | `TEXT` | `NULLABLE` |
| `exit_code` | `INTEGER` | `NULLABLE` |
| `duration_ms` | `INTEGER` | `NULLABLE` |
| `started_at` | `DATETIME` | `NULLABLE` |
| `completed_at` | `DATETIME` | `NULLABLE` |

### 5. `execution_logs`
| Column | Type | Constraints |
|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` |
| `execution_id` | `TEXT` | `FOREIGN KEY -> execution_runs.id, NOT NULL, INDEX` |
| `step_id` | `TEXT` | `FOREIGN KEY -> execution_steps.id, NULLABLE` |
| `seq` | `INTEGER` | `NOT NULL` |
| `level` | `TEXT` | `NOT NULL DEFAULT 'info'` |
| `source` | `TEXT` | `NOT NULL` (`scheduler \| stdout \| stderr \| review`) |
| `message` | `TEXT` | `NOT NULL` |
| `created_at` | `DATETIME` | `NOT NULL` |

### 6. `reviews`
| Column | Type | Constraints |
|---|---|---|
| `id` | `TEXT` | `PRIMARY KEY` |
| `execution_id` | `TEXT` | `FOREIGN KEY -> execution_runs.id, NOT NULL` |
| `step_id` | `TEXT` | `FOREIGN KEY -> execution_steps.id, NULLABLE` |
| `author_agent` | `TEXT` | `NOT NULL` |
| `reviewer_agent` | `TEXT` | `NOT NULL` (enforced `!= author_agent`) |
| `decision` | `TEXT` | `NOT NULL DEFAULT 'pending'` |
| `summary` | `TEXT` | `NOT NULL DEFAULT ''` |
| `findings_json` | `TEXT` | `NOT NULL DEFAULT '[]'` |
| `created_at` | `DATETIME` | `NOT NULL` |
| `updated_at` | `DATETIME` | `NOT NULL` |

### 7. `usage_records`
| Column | Type | Constraints |
|---|---|---|
| `id` | `TEXT` | `PRIMARY KEY` |
| `execution_id` | `TEXT` | `FOREIGN KEY -> execution_runs.id, NOT NULL` |
| `step_id` | `TEXT` | `FOREIGN KEY -> execution_steps.id, NULLABLE` |
| `agent_id` | `TEXT` | `NOT NULL` |
| `model` | `TEXT` | `NULLABLE` |
| `input_tokens` | `INTEGER` | `NOT NULL DEFAULT 0` |
| `output_tokens` | `INTEGER` | `NOT NULL DEFAULT 0` |
| `estimated_cost_usd` | `REAL` | `NOT NULL DEFAULT 0.0` |
| `duration_ms` | `INTEGER` | `NOT NULL DEFAULT 0` |
| `created_at` | `DATETIME` | `NOT NULL` |

### 8. `shared_context_entries`
| Column | Type | Constraints |
|---|---|---|
| `id` | `TEXT` | `PRIMARY KEY` |
| `execution_id` | `TEXT` | `NULLABLE` |
| `author_agent` | `TEXT` | `NOT NULL` |
| `topic` | `TEXT` | `NOT NULL` |
| `content` | `TEXT` | `NOT NULL` |
| `created_at` | `DATETIME` | `NOT NULL` |

## Revision 0003 (0.2.0)
- `approvals`: id, task_id (FK CASCADE), execution_id (FK CASCADE), operation_type, description, target_resource, reasons_json, risk, requested_by, status (pending|approved|rejected|expired|superseded), decided_by, decision_note, created_at, expires_at, decided_at. Rows are never deleted (audit history).
- `memory_entries`: id, kind, title, content, status (fact|proposal|outdated|superseded), source_files_json, tags_json, author, source_task_id, source_execution_id, git_commit, supersedes_id (self FK), created_at, updated_at.
- `agent_messages.parent_message_id` (self FK, SET NULL): threading.
- Integrity: `PRAGMA foreign_keys=ON`, WAL, busy_timeout 5 s; `meridian.db.integrity.check` runs integrity_check + foreign_key_check.
