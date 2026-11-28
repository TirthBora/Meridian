# Meridian Database Schema (SQLite / SQLAlchemy)

Database file: `~/.meridian/meridian.db` (configurable via `MERIDIAN_DB_PATH`).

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
