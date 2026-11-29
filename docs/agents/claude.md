# Claude Workstream Contribution Record

**Agent:** `claude` — Claude Pro environment (`cpro`, `CLAUDE_CONFIG_DIR=~/.claude-pro`, Anthropic, Opus 5.5)  
**Branch:** `agent/claude-backend-orchestration` (worktree `~/meridian-worktrees/claude-backend-orchestration`)  
**Recovery branch:** `recovery/claude-backend` (worktree `~/meridian-worktrees/claude-backend-recovery`, local only)  
**Role:** Lead architect, backend, orchestration, scheduler, routing, MCP, process supervision, database, integration, release management  
**Commit Target:** Minimum 40 commits  

---

## Provenance note (read first)

Between 22:10 and 22:20 on 2026-11-28, a session other than this Claude Pro
session committed to `agent/claude-backend-orchestration` (`44681dd`, `b16d43f`,
`5892cdd`, `d283880`, `4313d05`, `1b40230`, `aa1e7bf`, `99301f2`, `cd74e4f`)
and left eight uncommitted paths in its worktree. This session did not author
them and has not verified which session did. They are **not** counted as Claude
Pro work. The uncommitted files were backed up (hash-verified) to
`~/.meridian/backups/claude-worktree-20261128-224055/` and left untouched in the
original worktree.

This session's own earlier commits: `59f7f90`, `7206ab8`, `e2eb66e` (main);
`68d66a7`, `b3b992d`, `e24cbe0` (claude branch: CLI verification record, an
architecture rewrite that overwrote another session's file, and its revert).

## Recovery implementation (recovery/claude-backend, from local cd74e4f)

52 commits, all authored in this session, all local (not pushed, not merged).
Consolidates the backend onto one Base, one async model package, Alembic,
one adapter contract and three environment-specific adapters, then rebuilds
orchestration and the full API on top. See `docs/COMMIT_TRACKER.md` for the list.

| Area | Result |
|---|---|
| Schemas | one enum owner; contract + explicit dashboard-compat fields |
| DB | single `Base`; 8 doc-aligned tables incl. `agents`; async; Alembic `0001`; idempotent transaction-neutral seed |
| Security | env allow-list (case-insensitive), redaction (patterns + loaded literals), path guard |
| Adapters | `ClaudeProAdapter` (cpro env, binary direct), `GeminiBackedClaudeAdapter` (User-scope LiteLLM routing, `gemini-3.8-flash`/high), `AntigravityAdapter` (verified agy flags) |
| Process | argv-only, `.cmd` refused, bounded output, timeout/cancel tree cleanup (tree walk + Job Object) |
| Orchestration | mode graphs, keyword/health routing, compact prompts, strict review verdicts, scheduler with pause/cancel/retry, crash recovery |
| API | health, agents/probe, tasks, executions + lifecycle, logs, SSE, WebSocket, reviews, analytics, context |
| Tests | 98 passed / 0 failed / 0 skipped (Windows 11, Python 3.13.7); mutation-checked |
| Live check | all three real CLIs answered through the adapters under sanitized envs |

### Process mistakes in this workstream (recorded, not hidden)
- `b3b992d` overwrote another session's `ARCHITECTURE.md` without reading it; reverted by `e24cbe0`.
- A "guard" command created a worktree inside the original Claude worktree;
  it was moved out with `git worktree move` (nothing deleted).
- The first backup patch was corrupted by line joining; regenerated and
  round-trip verified; the corrupt copy kept and labelled.
- Two commit messages describe file removals that landed in the neighbouring
  commit (`0914fa9` carries the `claude.py`/`gemini.py` deletions;
  `65d986b` carries the `modes/` deletion). Not amended.
- Commit `5acb007`'s message attributes orphan reaping to descendant tracking;
  mutation testing showed the Job Object did it. Corrected in code docs by `d73950d`.

## Awaiting
- Independent security/architecture/code review by the Gemini-backed agent.
- API compatibility review by Antigravity (`docs/API_COMPAT.md`).
- Explicit integration approval before anything is pushed or merged.
