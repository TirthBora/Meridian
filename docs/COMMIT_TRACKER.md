# Meridian Master Contribution Tracker

Target: Minimum 100 genuine engineering commits across all three agents.

| Agent | Branch | Target Commits | Completed Commits | Verified |
|---|---|---:|---:|---:|
| **Baseline / Setup** | `main` / `develop` | N/A | 5 | Yes |
| **Claude** | `agent/claude-backend-orchestration` + local `recovery/claude-backend` | 40 | 68 local (unpushed) | 0 independently reviewed |
| **Gemini** | `agent/gemini-research-security-validation` | 25 | 0 | 0 |
| **Antigravity** | `agent/antigravity-frontend-dashboard` | 35 | 0 | 0 |
| **TOTAL** | | **100** | **5 / 100** | |

---

## 1. Baseline & Repository Setup Commits

| # | Agent | Branch | Commit Hash | Commit Message | Feature / Function | Task ID | Verification Status |
|---|---|---|---|---|---|---|---|
| B1 | Setup | `main` | `ce2e94c` | `Initial commit` | GitHub repo initialization | TASK-001 | Verified on GitHub |
| B2 | Setup | `main` | `59f7f90` | `docs(readme): initialize Meridian project documentation` | Core README & vision | TASK-002 | Verified on GitHub |
| B3 | Setup | `main` | `7206ab8` | `chore(repo): add comprehensive .gitignore for secrets, data and build output` | Repository gitignore | TASK-003 | Verified on GitHub |
| B4 | Setup | `main` | `e2eb66e` | `chore(security): add pre-push secret scanner and git hook` | Pre-push secret scanning hook | TASK-004 | Verified on GitHub |
| B5 | Setup | `develop` | Pending | `docs(architecture): establish shared contracts, schemas, and ADRs` | Complete shared architecture suite | TASK-005 | Pending push |

---

## 2. Claude Workstream (`agent/claude-backend-orchestration`)
Target: 40 commits. Focus: Backend, FastAPI, Orchestration, Adapters, MCP Server, SQLite DB.

*(Entries logged upon each dedicated commit)*

### 2a. Backend recovery (`recovery/claude-backend`, local only)

Authored in the Claude Pro (`cpro`) session. Branched from local `cd74e4f`.
**Not pushed, not merged, not independently reviewed.** Counts here are
*local* commits and must not be reported as GitHub commits until pushed.
This tracker commit itself is R55. Commits on `agent/claude-backend-orchestration`
by an unverified session (`44681dd` … `cd74e4f`) are excluded (see `docs/agents/claude.md`).

| # | Commit | Message | Task ID | Verification |
|---|---|---|---|---|
| R1 | `11818dc` | `build(backend): consolidate packaging and add alembic dependency` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R2 | `c01ac23` | `refactor(schemas): make enums.py the single owner of shared enums` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R3 | `8c7bfc4` | `fix(schemas): align API schemas with contracts and dashboard types` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R4 | `542a774` | `feat(config): unify settings with isolated paths and per-agent routing` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R5 | `06cb54f` | `refactor(db): single declarative Base and instance-based async Database` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R6 | `efd88ae` | `feat(db): align ORM models with DATABASE_SCHEMA.md and add AgentModel` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R7 | `138928a` | `feat(db): add versioned Alembic migrations with async env` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R8 | `02a350a` | `feat(db): add idempotent, transaction-neutral agent seeding` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R9 | `343b1dc` | `feat(security): add env sanitizer, secret redactor and path guard` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R10 | `5acb007` | `feat(adapters): add bounded, cancellable process runner with tree cleanup` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R11 | `8254602` | `feat(adapters): validate agent worktree and branch before launch` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R12 | `b2883cf` | `feat(adapters): define the single BaseAgentAdapter contract` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R13 | `0914fa9` | `feat(adapters): resolve real agent binaries and user-scope routing` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R14 | `a488800` | `feat(adapters): add shared Claude Code stream-json parser` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R15 | `5ed2ae5` | `feat(adapters): add ClaudeProAdapter for the cpro environment` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R16 | `a5a5a3b` | `feat(adapters): add GeminiBackedClaudeAdapter for the LiteLLM-routed claude` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R17 | `b123ac4` | `feat(adapters): rewrite AntigravityAdapter against verified agy flags` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R18 | `952ee94` | `feat(adapters): register the three environments with their own worktrees` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R19 | `acd179a` | `feat(orchestration): plan execution modes as step dependency graphs` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R20 | `65d986b` | `feat(orchestration): add compact prompts and strict review verdict parsing` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R21 | `5a83596` | `feat(orchestration): route unassigned tasks by role keywords and agent health` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R22 | `bf6a754` | `feat(orchestration): emit contract-shaped frames from the event bus` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R23 | `f210625` | `feat(orchestration): rewrite scheduler on the new models and adapter contract` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R24 | `67489a0` | `feat(api): add app state container and response serializers` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R25 | `155e7fa` | `feat(api): add health and agent listing/probe endpoints` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R26 | `3d2365b` | `feat(api): add task creation and listing` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R27 | `720d9f3` | `feat(api): add execution queries, lifecycle controls, logs and SSE stream` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R28 | `3ab7e93` | `feat(api): add WebSocket execution streaming` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R29 | `2ef5fc4` | `feat(api): add cross-review endpoints with independent-reviewer enforcement` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R30 | `238d5b2` | `feat(api): add usage analytics summary` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R31 | `a34bb30` | `feat(api): add shared context bus endpoints` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R32 | `276a6bb` | `feat(app): add FastAPI application factory with migrate-on-start` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R33 | `d73950d` | `fix(adapters): state process-tree cleanup guarantees accurately` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R34 | `088aaab` | `chore(db): set Alembic path_separator to silence deprecation` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R35 | `c23fb9d` | `test(backend): add isolated fixtures and fake CLIs replaying recorded streams` | RECOVERY-BACKEND | Tests pass (98/98); local, unpushed, awaiting independent review |
| R36 | `789c793` | `test(db): cover imports, single Base, async models, migrations and seeding` | RECOVERY-BACKEND | Tests pass (98/98); local, unpushed, awaiting independent review |
| R37 | `7fcb68b` | `test(security): cover env isolation, redaction patterns and path guard` | RECOVERY-BACKEND | Tests pass (98/98); local, unpushed, awaiting independent review |
| R38 | `e39171d` | `test(adapters): cover adapter contract, per-environment isolation and parsing` | RECOVERY-BACKEND | Tests pass (98/98); local, unpushed, awaiting independent review |
| R39 | `3f0abd2` | `test(process): verify tree cleanup with and without job objects` | RECOVERY-BACKEND | Tests pass (98/98); local, unpushed, awaiting independent review |
| R40 | `8801e0c` | `test(orchestration): cover planning, routing, prompt clipping and verdicts` | RECOVERY-BACKEND | Tests pass (98/98); local, unpushed, awaiting independent review |
| R41 | `449892f` | `test(api): cover REST contract, lifecycle, streaming and accounting end to end` | RECOVERY-BACKEND | Tests pass (98/98); local, unpushed, awaiting independent review |
| R42 | `5935fff` | `test(api): check responses satisfy the dashboard TypeScript types` | RECOVERY-BACKEND | Tests pass (98/98); local, unpushed, awaiting independent review |
| R43 | `9cdeb6a` | `fix(adapters): keep the prompt adjacent to agy's -p flag` | RECOVERY-BACKEND | Suite passes (98/98); local, unpushed, awaiting independent review |
| R44 | `33429bd` | `docs(api): document dashboard compatibility resolutions` | RECOVERY-BACKEND | Docs; reviewed by author only; local, unpushed, awaiting independent review |
| R45 | `0da2f44` | `docs(architecture): describe the three real agent environments (proposal)` | RECOVERY-BACKEND | Docs; reviewed by author only; local, unpushed, awaiting independent review |
| R46 | `a4c3ac0` | `docs(api): align contract examples and behaviour with the implementation` | RECOVERY-BACKEND | Docs; reviewed by author only; local, unpushed, awaiting independent review |
| R47 | `173c9e9` | `docs(db): document schema additions, constraints and migration rules` | RECOVERY-BACKEND | Docs; reviewed by author only; local, unpushed, awaiting independent review |
| R48 | `d568f8b` | `docs(security): document implemented isolation, launch and redaction controls` | RECOVERY-BACKEND | Docs; reviewed by author only; local, unpushed, awaiting independent review |
| R49 | `0e1a23d` | `docs(known-issues): record current constraints and resolved recovery issues` | RECOVERY-BACKEND | Docs; reviewed by author only; local, unpushed, awaiting independent review |
| R50 | `4a2685a` | `docs(protocol): define ownership and cross-review for the three real environments` | RECOVERY-BACKEND | Docs; reviewed by author only; local, unpushed, awaiting independent review |
| R51 | `1e98ec5` | `docs(plan): describe implemented mode graphs, lifecycle and routing` | RECOVERY-BACKEND | Docs; reviewed by author only; local, unpushed, awaiting independent review |
| R52 | `5302d1c` | `docs(agents): record agy -p finding and adapter re-verification` | RECOVERY-BACKEND | Docs; reviewed by author only; local, unpushed, awaiting independent review |
| R53 | `b53fef4` | `docs(agents): record Claude Pro recovery work, provenance and mistakes` | RECOVERY-BACKEND | Docs; reviewed by author only; local, unpushed, awaiting independent review |
| R54 | `4d31eff` | `docs(integration): add backend recovery checkpoint and review requests` | RECOVERY-BACKEND | Docs; reviewed by author only; local, unpushed, awaiting independent review || R55 | (this commit) | `docs(tracker): log Claude Pro recovery commits` | RECOVERY-BACKEND | local |

### 2b. Security remediation after the Gemini audit (APPROVE WITH CONDITIONS)

Same branch, local only, starting after `d3a36ed`.

| # | Commit | Message | Finding | Verification |
|---|---|---|---|---|
| R56 | `f68a610` | `feat(security): add strict Origin normalization and allow-list matching` | SEC-01/02 | Suite 293 passed / 1 skipped (non-Windows); local, unpushed, awaiting Gemini re-review |
| R57 | `0573c68` | `feat(security): generate and store the local API token owner-only` | SEC-02 | Suite 293 passed / 1 skipped (non-Windows); local, unpushed, awaiting Gemini re-review |
| R58 | `946be41` | `feat(api): add single-use, execution-bound WebSocket tickets` | SEC-01 | Suite 293 passed / 1 skipped (non-Windows); local, unpushed, awaiting Gemini re-review |
| R59 | `acff3cc` | `feat(api): require bearer authentication on all non-health endpoints (SEC-02)` | SEC-02 | Suite 293 passed / 1 skipped (non-Windows); local, unpushed, awaiting Gemini re-review |
| R60 | `4ee60b8` | `fix(api): validate Origin and require a ticket before accepting WebSockets (SEC-01)` | SEC-01 | Suite 293 passed / 1 skipped (non-Windows); local, unpushed, awaiting Gemini re-review |
| R61 | `5f150a0` | `fix(adapters): fall back to explicit process-level LiteLLM routing (ADP-01)` | ADP-01 | Suite 293 passed / 1 skipped (non-Windows); local, unpushed, awaiting Gemini re-review |
| R62 | `2e493e1` | `fix(api): make ReviewRecord.step_id nullable throughout the contract (API-01)` | API-01 | Suite 293 passed / 1 skipped (non-Windows); local, unpushed, awaiting Gemini re-review |
| R63 | `e4f8074` | `feat(api): make pause semantics explicit in execution responses (ORC-01)` | ORC-01 | Suite 293 passed / 1 skipped (non-Windows); local, unpushed, awaiting Gemini re-review |
| R64 | `d13554f` | `feat(security): add streaming-safe line and delta redactors (SEC-03)` | SEC-03 | Suite 293 passed / 1 skipped (non-Windows); local, unpushed, awaiting Gemini re-review |
| R65 | `9abb6a5` | `fix(adapters): truncate long lines without splitting tokens (SEC-03)` | SEC-03 | Suite 293 passed / 1 skipped (non-Windows); local, unpushed, awaiting Gemini re-review |
| R66 | `83f8096` | `fix(adapters): redact across chunk boundaries and multi-line blocks in agent streams (SEC-03)` | SEC-03 | Suite 293 passed / 1 skipped (non-Windows); local, unpushed, awaiting Gemini re-review |
| R67 | `0cde911` | `docs(security): document authentication, ticketed WebSockets and redaction limits` | all | Suite 293 passed / 1 skipped (non-Windows); local, unpushed, awaiting Gemini re-review |
| R68 | (this commit) | `docs(tracker): log security remediation commits` | - | local |

---

## 3. Gemini Workstream (`agent/gemini-research-security-validation`)
Target: 25 commits. Focus: Security, CLI compatibility, Tests, Code Review, Performance, Token Optimization.

*(Entries logged upon each dedicated commit)*

---

## 4. Antigravity Workstream (`agent/antigravity-frontend-dashboard`)
Target: 35 commits. Focus: Next.js Frontend, Monochrome Design System, Execution Monitoring, Reviews UI, Analytics.

*(Entries logged upon each dedicated commit)*
