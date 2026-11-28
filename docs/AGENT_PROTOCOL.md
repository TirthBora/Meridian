# Meridian Agent Collaboration Protocol

## 1. Branch & Worktree Ownership

| Agent | Branch | Worktree | Primary Scope |
|---|---|---|---|
| **Claude** | `agent/claude-backend-orchestration` | `C:/Users/tirth/meridian-worktrees/claude-backend-orchestration` | `backend/meridian/**`, `backend/tests/unit/**`, `backend/tests/api/**`, `docs/agents/claude.md` |
| **Gemini** | `agent/gemini-research-security-validation` | `C:/Users/tirth/meridian-worktrees/gemini-research-security-validation` | `backend/tests/security/**`, `backend/tests/integration/**`, `backend/tests/performance/**`, `scripts/probe_clis.py`, `docs/reviews/**`, `docs/agents/gemini.md` |
| **Antigravity** | `agent/antigravity-frontend-dashboard` | `C:/Users/tirth/meridian-worktrees/antigravity-frontend-dashboard` | `frontend/**`, `docs/agents/antigravity.md` |

## 2. Rules of Engagement

1. **Worktree Isolation**: Each agent edits only inside its own Git worktree and branch.
2. **Atomic Commits**: Every meaningful function, module, endpoint, component, or test suite gets its own Conventional Commit (`feat(scope): ...`, `fix(scope): ...`, `test(scope): ...`, `docs(scope): ...`).
3. **Pre-Push Verification**:
   - Run relevant tests before committing.
   - Pre-push hook (`scripts/secret-scan.mjs`) scans all tracked files for secrets.
4. **Cross-Review Mandate**:
   - No agent may approve its own implementation.
   - Gemini independently reviews Claude's backend & security and Antigravity's frontend.
   - Claude verifies backend integration & API contract conformance.
   - Antigravity verifies frontend integration & E2E behavior against the live backend.
5. **Shared Context**: Architectural updates and integration handoffs are recorded in `docs/INTEGRATION_STATUS.md`, `docs/DECISIONS.md`, and via Meridian's `/api/v1/context` bus.
