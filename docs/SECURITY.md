# Meridian Security & Isolation Architecture

> **Status:** PROPOSAL — updated by Claude Pro (`cpro`) on `recovery/claude-backend`
> to describe the implemented controls. **Requires independent security review by
> the Gemini-backed agent**; nothing here is self-approved.

## 1. Core Principles

1. **Zero credential persistence.** Meridian never requests, stores, logs or
   transmits passwords or API keys. The only secret it handles is the
   Gemini-backed agent's routing key, read at launch from the user's own
   environment, passed only to that child process, and redacted everywhere.
2. **No inherited environment.** Agent processes never receive Meridian's
   environment wholesale (`meridian/security/env_sanitizer.py`).
3. **Redaction before exposure.** Every agent output line is redacted before it
   reaches a stream callback, the database, logs, WebSocket/SSE frames or API
   responses (`meridian/security/redactor.py`).
4. **Worktree containment.** Each agent runs with cwd = its own worktree, which
   must be on the agent's assigned branch; `PathGuard` rejects paths escaping a
   root (including sibling-prefix tricks like `root-evil`).
5. **No interference.** Meridian never writes to Catalyst, agent config
   directories, the user's environment variables, or global Git config.

## 2. Per-agent process environments

Base allow-list (case-insensitive, copied only if present): `PATH, PATHEXT,
SYSTEMROOT, WINDIR, SYSTEMDRIVE, COMSPEC, USERPROFILE, USERNAME, HOMEDRIVE,
HOMEPATH, HOME, APPDATA, LOCALAPPDATA, PROGRAMDATA, PROGRAMFILES,
PROGRAMFILES(X86), COMMONPROGRAMFILES, TEMP, TMP, OS, PROCESSOR_ARCHITECTURE,
NUMBER_OF_PROCESSORS, LANG, LC_ALL, TERM`.

Never copied from the parent even if allow-listed by mistake: `CLAUDECODE`,
`CLAUDE_CODE_*`, `CLAUDE_CONFIG_DIR`, `CLAUDE_PID`, `ANTHROPIC_*`, `OPENAI_*`,
`GEMINI_*`, `GOOGLE_*`, `VERTEX*`, `LITELLM_*`, `AWS_*`, `AZURE_*`, `GITHUB_*`,
`GH_*`, `NPM_*`, `PYPI_*`, `MERIDIAN_*`, and any name containing `TOKEN`,
`SECRET`, `PASSWORD`, `API_KEY`, `APIKEY` or `CREDENTIAL`.

| Agent | Explicit additions | Source |
|---|---|---|
| `claude` (cpro) | `CLAUDE_CONFIG_DIR=~/.claude-pro` | Mirrors the user's `claude-pro.cmd` wrapper |
| `gemini` (claude) | `ANTHROPIC_BASE_URL`, `ANTHROPIC_API_KEY` / `ANTHROPIC_AUTH_TOKEN` | Read from `HKCU\Environment` at launch (what a fresh shell sees), **not** from Meridian's process |
| `antigravity` (agy) | none | agy uses its own login |

Why this matters (verified): when Meridian runs inside a `cpro` session its
process has `CLAUDE_CONFIG_DIR=~/.claude-pro`; inheriting that would make the
Gemini-backed `claude` silently authenticate as Claude Pro.

## 3. Process launch & supervision (`meridian/adapters/process.py`)

- `asyncio.create_subprocess_exec` with an argv list — no shell.
- `.cmd`/`.bat` targets are refused: Windows routes them through `cmd.exe`,
  which would re-parse prompt text (e.g. `&`, `|`, `%VAR%`). The npm `claude`
  / `cpro` shims are therefore bypassed and the Claude Code binary is run directly.
- A prompt beginning with `-` is prefixed with a space so it can never be
  parsed as a CLI option (e.g. `--dangerously-skip-permissions`).
- Output is bounded (default 2 MB per step, 64k chars per line) while the pipe
  keeps draining.
- Timeout/cancel terminate the whole process tree (Toolhelp tree walk +
  Job Object; limits in `KNOWN_ISSUES.md`).
- Agents run without permission-bypass flags; in `-p` mode tool calls that need
  approval are denied by the CLI.

## 4. Redaction coverage

Patterns: private-key blocks, `github_pat_…`, `ghp_/gho_/ghu_/ghs_/ghr_…`,
`sk-ant-…`, `sk-…`/`sk-proj-…`, `AIza…`, `AKIA/ASIA…`, Slack `xox?-…`, JWTs,
`Bearer …`, `Authorization:`/`x-api-key:` headers, `*API_KEY|TOKEN|SECRET|PASSWORD=…`
assignments, and `scheme://user:password@` URLs; plus exact literals of any
secret an adapter loaded. Regex redaction is best-effort: an unknown secret
format in agent output would not be caught.

## 5. API exposure

- Binds to `127.0.0.1` by default; CORS limited to the local dashboard origins
  and `GET/POST/PATCH`.
- **No authentication** — any local process can call the API and therefore
  drive the agents. See `KNOWN_ISSUES.md` (KI-005).
- Responses never contain absolute local paths (home shown as `~`).

## 6. Pre-Push Secret Scanning

A pre-push Git hook (`scripts/secret-scan.mjs`) scans every commit being pushed
and all tracked files for GitHub tokens, AWS keys, OpenAI/Anthropic/Google keys,
private keys, credential URLs and hard-coded secret assignments, and blocks
`.env`/key files. Pushes are aborted on any finding.
