# CLI Verification Record

Results of probing each agent environment on **2026-11-28** (Windows 11,
PowerShell 7). Every probe used a harmless, tool-free prompt:

> Reply with exactly the text MERIDIAN_ADAPTER_OK and nothing else. Do not use any tools.

Each probe ran with cwd set to the agent's own worktree and an environment
with all parent-session variables (`CLAUDECODE`, `CLAUDE_CODE_*`,
`CLAUDE_CONFIG_DIR`, `CLAUDE_PID`, `ANTHROPIC_*`) removed. No configuration or
authentication was created or modified.

## Summary

| Agent | Version | Non-interactive | JSON | Stream (NDJSON) | Reply | Reported model | Upstream (verified) |
|---|---|---|---|---|---|---|---|
| `gemini` (`claude`) | Claude Code 2.1.332 | ✅ `-p` | ✅ | ✅ `stream-json --verbose` | `MERIDIAN_ADAPTER_OK` | `claude-sonnet-5-5` (alias) / `gemini-3.8-flash` (in stream) | `vertex_ai/gemini-3.8-flash` via LiteLLM at `localhost:4000` |
| `cpro` | Claude Code 2.1.332 | ✅ `-p` | ✅ | ✅ `stream-json --verbose` | `MERIDIAN_ADAPTER_OK` | `claude-opus-5-5` | Anthropic (Claude Pro subscription) |
| `antigravity` (`agy`) | 1.5.19 | ✅ `-p` | ✅ | ✅ `stream-json` | `MERIDIAN_ADAPTER_OK` | not reported | not verifiable from output |

Wall-clock times: `gemini` ≈ 6–7 s, `cpro` ≈ 5–8 s, `agy` ≈ 13 s.

## Agent 01 — Gemini-backed Claude Code (`claude`)

- `claude` → npm shim → `@anthropic-ai/claude-code/bin/claude.exe`.
- Config dir: `~/.claude` (`settings.json` sets `model=sonnet`).
- Routing: User-scope env `ANTHROPIC_BASE_URL=http://localhost:4000` and
  `ANTHROPIC_API_KEY` (set; value not recorded).
- Proxy on `:4000`: a Python process answering LiteLLM endpoints
  (`/health/liveliness` → `I'm alive!`). `/model/info` maps every Claude alias
  to Vertex AI Gemini, e.g. `claude-sonnet-5-5`/`claude-opus-5-5`/`claude-haiku-5-5`
  → `gemini-3.8-flash`, `claude-opus-5` → `gemini-3.1-pro-preview`,
  `claude-fable*` → `gemini-4-carbon`.
- **Dependency:** the agent only works while that proxy is running. The adapter
  probe must check `/health/liveliness` first.
- **Cost caveat:** `total_cost_usd` (0.0237 for the probe) is computed by
  Claude Code at Anthropic prices and does **not** reflect Gemini billing.
- Stream events: `system/init`, `system/thinking_tokens`, `assistant`
  (thinking, then text; `message.model = "gemini-3.8-flash"`), `result`.

## Agent 03 — Claude Pro (`cpro`)

- `cpro.cmd` → `claude-pro.cmd`, which sets
  `CLAUDE_CONFIG_DIR=%USERPROFILE%\.claude-pro`, clears all `ANTHROPIC_*`,
  Vertex/Bedrock/Foundry and `LITELLM_MASTER_KEY`, then runs the same
  `claude.exe`.
- **Launcher defect (not modified):** `cpro.ps1` forwards `$args` as a single
  array, so from PowerShell `cpro -p "x" --output-format json` fails with
  `error: unknown option '- x --output-format json'`. `cpro.cmd` works.
  The adapter therefore reproduces the `claude-pro.cmd` environment and calls
  `claude.exe` directly with an argv list (no shell, no quoting issues).
- Probe: `claude-opus-5-5`, `total_cost_usd` 0.108 (API-price estimate only;
  billed via subscription), result includes `credential_expires_at`.
- Stream events: `system`, `assistant`, `rate_limit_event`, `result`.
- Note: the Meridian lead-architect session itself runs as `cpro`.

## Agent 02 — Antigravity (`agy`)

- `%LOCALAPPDATA%\agy\bin\agy.exe` (native binary).
- Flags verified from `--help`: `-p/--print`, `--output-format text|json|stream-json`,
  `--input-format stream-json`, `--json-schema`, `--mode accept-edits|auto|plan`,
  `--model`, `--effort`, `--print-timeout`, `--add-dir`, `--conversation`.
- JSON result keys: `conversation_id, status, response, duration_seconds,
  num_turns, usage{input_tokens, output_tokens, thinking_tokens, cache_read_tokens, total_tokens}`.
- Stream events use an `event` field (not `type`): `init` (cwd, tools),
  `step_update` (`step_index`, `state` ACTIVE/DONE, `step_type`, `text_delta`,
  `usage` on completion), `result`.
- Does not report model identity or cost.

## Pitfalls found

1. **Env inheritance.** Launched from a `cpro` session, `claude` inherits
   `CLAUDE_CONFIG_DIR=~/.claude-pro` and would silently run as Claude Pro.
   Adapters must build env from an allow-list.
2. **PowerShell shims.** Passing an argument *array* to an npm `.ps1` shim
   flattens it into one string. Adapters must call executables directly with
   argv lists.
3. **agy's `-p` takes a value.** Unlike Claude Code (boolean `-p`, positional
   prompt), `agy -p --output-format stream-json "<prompt>"` fails with
   `Error: -p took "--output-format" as its prompt…`. The prompt must follow
   `-p` directly: `agy --output-format stream-json -p "<prompt>"`.
4. **Claude Code flags the Gemini model name.** With `--model gemini-3.8-flash`
   the Gemini-backed run prints `[claude-code:unrecognized_model]` on stderr
   but is served correctly by the proxy.

## Adapter re-verification (sanitized environments)

Re-run on 2026-11-28 through Meridian's own adapters (`recovery/claude-backend`),
each with its allow-listed environment, in an **empty temporary directory**
(not an agent worktree; branch validation disabled for this check only),
same harmless prompt:

| Adapter | `--version` | Reply | Model from stream | Tokens in/out | Cost basis | Dir left empty |
|---|---|---|---|---|---|---|
| `ClaudeProAdapter` | `2.1.332 (Claude Code)` | `MERIDIAN_ADAPTER_OK` | `claude-opus-5-5` | 2 / 19 | estimated (0.105) | yes |
| `GeminiBackedClaudeAdapter` | `2.1.332 (Claude Code)`, proxy alive | `MERIDIAN_ADAPTER_OK` | `gemini-3.8-flash` | 3965 / 74 | unreliable (stored 0) | yes |
| `AntigravityAdapter` | `1.5.19` | `MERIDIAN_ADAPTER_OK` | not reported | 14706 / 108 (+100 thinking) | unavailable | yes |

The first agy run failed (pitfall 3) and was fixed before this table was recorded.
