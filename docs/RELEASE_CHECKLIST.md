# Release Checklist (0.2.0)

Tick each item with evidence; unit tests alone do not make a release.

## Build and tests
- [x] `pytest -q`: 446 passed, 0 failed (2026-11-30, phase3/completion worktree)
- [x] `tsc --noEmit` clean; `vitest run`: 71 passed; `next build`: 13 routes compiled
- [x] Real-CLI permission matrix (13 cases) holds with Claude Code 2.1.332

## Database
- [x] Migration 0002 → 0003 on a copy of the live database: approval required, backup taken, row counts unchanged, integrity ok, 0 FK violations
- [ ] Upgrade the live database (`scripts\meridian.ps1 start -ApproveMigrations`) after approval of this release

## Operations (isolated stack: MERIDIAN_HOME in %TEMP%, ports 8100/3100)
- [x] `meridian.ps1 start`: backend and dashboard healthy; LiteLLM detected as already running and left untouched
- [x] `status` distinguishes launcher-started from user-started services
- [x] `stop` stops only launcher-started processes; restart → data persisted (11 runs, 1 approval, 36 messages)
- [x] Backup create/verify/preview; restore refused while running; restore after stop: integrity ok, revision 0003, safety backup
- [x] Dashboard serves CSP / security headers

## Real CLI (through the BFF, cheap read-only prompts)
- [x] Single Claude Pro (claude-opus-5-5, cost basis subscription); single Gemini (gemini-3.8-flash via LiteLLM)
- [x] Parallel (two PIDs), cross-review (approved → revise/verify skipped), consensus (Claude synthesis), collaborative (plan → 2 subtasks → synthesis), auto (security → Gemini, with rationale)
- [x] Cancellation (CLI process gone afterwards); follow-up resumes the same session and recalls context
- [x] Approval workflow: sensitive task waits, start refused (409), rejection by `user:dashboard` cancels without running a CLI
- [x] Antigravity refused while paused; never invoked

## Before tagging
- [ ] Your review of the diff and the proposed commit sequence
- [ ] Commit, then merge to `develop` via PR with an independent review (Meridian never merges itself)
- [ ] Deploy: stop the old services, start from the merged tree, approve the migration once
- [ ] Re-run the real-CLI permission matrix after any Claude Code upgrade
