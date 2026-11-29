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
secret an adapter loaded.

Streaming (SEC-03, `security/stream_redactor.py`):
- JSON event lines are parsed first, then every event text is redacted (raw
  JSON is not regex-edited, which could corrupt it).
- Plain-text stdout/stderr lines are redacted per stream; every line of a
  multi-line PEM private-key block is suppressed (max 200 lines without END).
- Text deltas are coalesced; text is released only at whitespace ≥256 chars
  behind the end, never inside a key block, never right after a credential
  label, so a secret split across deltas is redacted whole. Buffer ≤16 KiB.
- Over-long lines are cut at whitespace (no partial-token prefixes); runaway
  lines deliver one truncated head and discard the rest up to the next newline.

**Residual limitations — redaction is not perfect:**
- Secrets in a format no pattern knows are missed unless an adapter loaded
  them as literals (only the Gemini routing key is loaded today).
- A secret longer than the 256-char holdback with no whitespace around it
  for 16 KiB may be redacted per window rather than whole.
- An unterminated `BEGIN … PRIVATE KEY` in streamed deltas fails closed: all
  further streamed text of that step is dropped until an END marker.
- The final step output is redacted as one string; the full raw transcript is
  never stored, but agents themselves (and their own CLI logs/config dirs)
  are outside Meridian's control.

## 5. API authentication & browser exposure (SEC-02, SEC-01)

**Token.** On first start the backend creates `<MERIDIAN_HOME>/auth/api_token`
(default `~/.meridian/auth/api_token`): 256 random bits, written only after the
file has a protected DACL with a single full-control ACE for the current user's
SID (the `auth/` directory likewise; POSIX: 0700/0600). Permissions are
re-applied on every start. The token is never logged, printed, or returned.

**Every endpoint except `GET /health` requires** `Authorization: Bearer <token>`
(compared with `hmac.compare_digest`; query-string tokens are ignored). This
includes sensitive GETs: agents, tasks, executions, logs, SSE stream, reviews,
analytics, context. `/health` returns only liveness, version and a display path.

**Browser defences** (localhost binding is *not* treated as authentication):
- `TrustedHostMiddleware` accepts only `127.0.0.1`, `localhost`, `[::1]`
  (blocks DNS rebinding).
- `RequestGuard` rejects any HTTP request whose `Origin` is present and not in
  the explicit allow-list (`MERIDIAN_CORS_ORIGINS`, default
  `http://localhost:3000`, `http://127.0.0.1:3000`; wildcards refused at
  startup) and any `Sec-Fetch-Site: cross-site` request → CSRF and
  cross-origin calls fail before any handler.
- CORS never allows the `Authorization` header, so a browser page cannot send
  the token to the backend at all.

**Frontend provisioning flow (backend-for-frontend).** The long-lived token
never reaches a browser:
1. The Next.js dashboard runs as the same OS user on the same machine. Its
   **server side** (route handlers / server actions) reads the token file
   (`MERIDIAN_HOME/auth/api_token`) at request time.
2. Browser code calls same-origin Next.js routes (e.g. `/api/meridian/...`);
   those server routes forward to `http://127.0.0.1:8000/api/v1/...` with the
   `Authorization` header added server-side. No `Origin` header is sent from
   the server, so `RequestGuard` does not apply; the bearer token does.
3. For live streams the browser asks a same-origin Next.js route, which calls
   `POST /api/v1/executions/{id}/ws-ticket` with the bearer token and returns
   **only the ticket** to the browser.
Arbitrary websites cannot obtain the token: they cannot read the file, cannot
read the dashboard's server responses cross-origin, and are rejected by the
Origin guard if they call the backend directly.

**WebSockets (SEC-01).** `WS /ws/executions/{id}` checks, *before accepting*:
1. `Origin` present, well-formed, in the allow-list → else close 4403.
2. Subprotocols include `meridian.v1` and exactly one `meridian.ticket.<ticket>`
   whose ticket is valid, unexpired (60 s), bound to this execution, and not yet
   used → else close 4401. Tickets are single-use (consumed even when invalid)
   and stored only as SHA-256 hashes.
3. Execution exists → else 4404.
The ticket rides in `Sec-WebSocket-Protocol`, not the URL, so it does not land
in access logs or history; the long-lived token is never accepted on a WebSocket.
Browser usage: `new WebSocket(url, ["meridian.v1", "meridian.ticket." + ticket])`.

**Token operations.**
- Initialize: automatic on first backend start, or
  `python -m meridian.security.token_store init` (prints only the file path).
- Rotate: `python -m meridian.security.token_store rotate` — atomic replace;
  the running backend picks it up on the next request (mtime check); the
  dashboard server reads the file per request, so no restart is needed. Do this
  if the token may have been exposed.
- Recover: if the file is lost or malformed (requests then fail closed with
  401), stop the backend, delete `auth/api_token`, start the backend.
- Responses never contain absolute local paths (home shown as `~`).

## 5a. Dashboard BFF hardening (integration)

The Next.js server is the only component that holds the token on behalf of the
browser, so it is hardened like an API gateway (`frontend/src/server/`):
- **Trusted backend only.** `MERIDIAN_BACKEND_URL` must be a loopback http(s)
  origin (`127.0.0.1`, `localhost`, `[::1]`) with no credentials, path or
  query; otherwise the proxy returns 500 and never attaches the token.
- **No redirects.** Backend fetches use `redirect: "error"`, so the bearer
  token can't be replayed to a redirect target.
- **CSRF / cross-origin / rebinding.** `Host` must be a configured dashboard
  host (`MERIDIAN_DASHBOARD_ORIGINS`, default `http://localhost:3000`,
  `http://127.0.0.1:3000`); a present `Origin` must be allow-listed;
  `Sec-Fetch-Site` other than `same-origin`/`none` is rejected; POST/PATCH also
  need an allowed `Origin` and `X-Meridian-Client: dashboard`. Only allow-listed
  API paths and GET/POST/PATCH pass; token-like query parameters are stripped.
- **No bypass.** The browser client always uses `/api/proxy`; there are no
  `NEXT_PUBLIC_*` backend URL overrides and no way to give the browser a token.
  Server modules import `server-only`, so a client import fails the build.
- **Tickets stay home.** The BFF adds `ws_origin` (computed from the validated
  backend origin) to ticket responses; the browser re-validates it as loopback
  before sending the ticket, and falls back to SSE via the BFF otherwise.
- **Loopback binding.** `next dev` / `next start` bind to `127.0.0.1`.
- The token is read from `MERIDIAN_HOME/auth/api_token` per request (no env-var
  override). Verified: absent from rendered pages, client bundles and all BFF
  responses (`frontend/scripts/e2e-local-check.mjs`).

## 5b. Process containment and coordination

- Agent processes are created **suspended**, assigned to a kill-on-close Job
  Object, then resumed: a child cannot spawn anything before it is contained.
- A non-blocking OS file lock in each worktree's git admin directory
  (`.git/worktrees/<name>/meridian-agent.lock`) allows **one agent run per
  worktree across all processes**; the lock never touches the checkout and is
  released by the OS if the holder dies.
- Trust boundary unchanged: any process running as the same OS user can read
  the token file and the agent worktrees (KNOWN_ISSUES KI-005).

## 6. Pre-Push Secret Scanning

A pre-push Git hook (`scripts/secret-scan.mjs`) scans every commit being pushed
and all tracked files for GitHub tokens, AWS keys, OpenAI/Anthropic/Google keys,
private keys, credential URLs and hard-coded secret assignments, and blocks
`.env`/key files. Pushes are aborted on any finding.
