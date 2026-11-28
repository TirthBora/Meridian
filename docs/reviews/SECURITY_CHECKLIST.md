# Meridian Security Verification Checklist

Pre-merge and pre-push security gate for all Meridian workstreams (`claude`, `gemini`, `antigravity`).

---

## 1. Secret & Credential Hygiene

- [ ] `node scripts/secret-scan.mjs` exits `0` on working tree
- [ ] `node scripts/secret-scan.mjs develop..HEAD` exits `0` on commit range
- [ ] No `.env`, `.pem`, `.key`, `id_rsa`, `id_ed25519`, or `credentials*.json` files tracked
- [ ] No hardcoded API keys, PATs, JWTs, or userinfo credentials in URLs
- [ ] Synthetic secret tests write fixtures to ephemeral `tmp_path` directories only (never committed)

---

## 2. Subprocess & Command Execution (ADR-003)

- [ ] All `subprocess.run`, `subprocess.Popen`, and `asyncio.create_subprocess_exec` calls use `shell=False`
- [ ] No `os.system`, `subprocess.getoutput`, or `asyncio.create_subprocess_shell` usage
- [ ] Commands passed as explicit `list[str]` / `Sequence[str]` argument vectors
- [ ] CLI executable names validated and resolved via `shutil.which` before execution
- [ ] Timeouts configured on all blocking subprocess probes

---

## 3. Environment & Host Isolation

- [ ] Subprocesses receive only the explicit environment allowlist (`PATH`, `SYSTEMROOT`, `TEMP`, `USERPROFILE`, etc.)
- [ ] Sensitive host variables (`GITHUB_PAT`, `AWS_SECRET_ACCESS_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`) stripped from child environments
- [ ] No writes to `~/.claude`, `~/.gemini`, `~/.config`, or Catalyst directories
- [ ] Database and runtime state strictly isolated to `MERIDIAN_HOME` (`~/.meridian` or test temp dir)

---

## 4. Filesystem & Worktree Containment

- [ ] All file operations resolve paths with `Path.resolve()` and verify `is_relative_to(worktree_root)`
- [ ] Relative traversal (`../`, `..\\`), null bytes, and cross-drive/UNC escapes rejected
- [ ] Symlinks pointing outside the assigned worktree rejected

---

## 5. Output Redaction & API Invariants

- [ ] Subprocess `stdout` / `stderr` passed through `SecretRedactor` before DB persistence or WebSocket/SSE broadcast
- [ ] Cross-review endpoint and DB constraint enforce `reviewer_agent != author_agent`
- [ ] Error responses do not leak stack traces or internal host environment variables
