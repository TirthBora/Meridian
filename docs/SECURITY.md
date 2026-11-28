# Meridian Security & Isolation Architecture

## 1. Core Principles

Meridian is built around strict isolation between agents, isolation from host secrets, and non-destructive operations.

1. **Zero Credential Persistence:** Meridian never requests, stores, logs, or transmits user passwords or raw API keys.
2. **Environment Allowlisting:** When spawning agent processes, only an explicit list of non-sensitive system environment variables is forwarded (`PATH`, `SYSTEMROOT`, `TEMP`, `USERPROFILE`). Dangerous variables (`GITHUB_PAT`, `AWS_SECRET_ACCESS_KEY`, etc.) are stripped.
3. **Secret Redaction:** All stdout/stderr streams from agent subprocesses pass through a regex-based `SecretRedactor` before being stored in the database or broadcast to WebSockets.
4. **Path Traversal Guards:** File and workspace operations are strictly bounded to the assigned agent worktree (`C:\Users\tirth\meridian-worktrees\<agent>`). Attempts to escape via `..` or absolute paths outside the worktree are rejected.
5. **No Interference:** Meridian maintains complete isolation from other projects (such as Catalyst) and never alters external configurations.

---

## 2. Pre-Push Secret Scanning

A pre-push Git hook (`scripts/secret-scan.mjs`) automatically scans all staged commits and tracked files for:
- GitHub PATs and OAuth tokens (`ghp_`, `gho_`, `github_pat_`)
- AWS Access Keys (`AKIA...`)
- OpenAI / Anthropic / Google AI API keys
- Private key blocks (`BEGIN PRIVATE KEY`, `BEGIN RSA PRIVATE KEY`)
- Generic credential-embedded URLs (userinfo `@` syntax in `https://` URLs)

Pushes are aborted if any signature is detected.
