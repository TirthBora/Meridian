# Meridian Agent Collaboration Protocol

> **Status:** PROPOSAL — updated by Claude Pro (`cpro`) on `recovery/claude-backend`
> for the three real environments. Pending review by the other two agents.

## 1. Agents, Branches & Worktree Ownership

| Agent id | Environment (launch) | Branch | Worktree | Primary Scope |
|---|---|---|---|---|
| **claude** | Claude Pro (`cpro`) | `agent/claude-backend-orchestration` | `~/meridian-worktrees/claude-backend-orchestration` | `backend/meridian/**`, `backend/alembic/**`, backend tests, `docs/agents/claude.md`; integration coordination & release management |
| **gemini** | Gemini-backed Claude Code (`claude`) | `agent/gemini-research-security-validation` | `~/meridian-worktrees/gemini-research-security-validation` | Security/integration/performance tests, `scripts/probe_clis.py`, `docs/reviews/**`, `docs/agents/gemini.md`; independent review of the other two |
| **antigravity** | Antigravity Pro (`agy`) | `agent/antigravity-frontend-dashboard` | `~/meridian-worktrees/antigravity-frontend-dashboard` | `frontend/**`, `docs/agents/antigravity.md`; frontend/backend compatibility |

Recovery: `recovery/claude-backend` (worktree `claude-backend-recovery`) holds
Claude Pro's consolidated backend, branched from local `cd74e4f`, kept local
until independent review and integration approval.

Gemini CLI is not part of this setup and is not installed.

## 2. Rules of Engagement

1. **One writer per worktree.** An agent edits, stages and commits only in its
   own worktree on its own branch. Never run two sessions in the same worktree.
   Meridian's adapters refuse to launch an agent whose worktree is on the wrong
   branch.
2. **Separate identities.** `claude` and `cpro` are different environments.
   Never launch one from the other's environment without explicit isolation;
   Meridian's adapters build each child environment from an allow-list.
3. **Atomic commits** with Conventional Commit messages; one meaningful change
   per commit; tests run before committing; nothing claimed that wasn't run.
4. **Pre-push**: `scripts/secret-scan.mjs` via `.githooks/pre-push`.
5. **Cross-review mandate** (no agent reviews its own work):
   - Claude Pro's backend → Gemini-backed (architecture, security, code) and
     Antigravity (API compatibility, frontend integration).
   - Antigravity's frontend → Claude Pro (backend integration) and
     Gemini-backed (implementation quality, security-sensitive interactions).
   - Gemini-backed's research/validation → Claude Pro (implementation
     relevance) and Antigravity (product/frontend implications).
   Findings must cite evidence (file:line, test output, command output).
6. **Shared context**: until the orchestration layer carries it, use
   `docs/INTEGRATION_STATUS.md`, `docs/DECISIONS.md`, review reports, commits,
   and Meridian's `/api/v1/context`. Do not fabricate agent-to-agent messages.
7. **Token economy**: share compact docs and file references, not whole
   repositories; use incremental reviews; route routine Gemini-backed work to
   `gemini-3.8-flash` (effort high) and reserve heavier models for tasks that
   justify them; record only usage the CLIs actually report.
