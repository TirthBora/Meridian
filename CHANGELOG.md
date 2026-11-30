# Changelog

## 0.2.0 (unreleased, pending approval)

Phases 4–6: security hardening, multi-agent intelligence, productization.
It builds on the Phase 3 two-agent platform; Antigravity stays paused.

### Security and stability (Phase 4)
- **Fixed (critical):** CLI permission rules were passed via
  `--allowedTools` and `--disallowedTools`, which split their values on
  spaces. Deny rules such as `Bash(rm *)` were silently ignored: a real
  workspace-edit run deleted a file, and `.env` files were readable. Rules
  now travel as one `--settings` JSON. A 13-case real-CLI matrix now holds.
  Read-only steps use `dontAsk`, with only read, search and read-only git
  commands allowed.
- **Fixed:** Antigravity was not actually paused by default in the merged
  Phase 3 config.
- Persistent approval gate (table `approvals`): reasons, risk, requester,
  expiry, decided_by/at, notes, and final decisions (audit history). One
  decision path; only humans decide; a requester can never decide its own
  request.
- Closed approval bypasses: retry lost the forced-approval flag, follow-up
  and direct agent instructions were ungated, client metadata could inject
  internal flags, and reject worked on finished runs.
- Atomic compare-and-set for start, pause, resume and decisions. Waiting
  runs survive restarts. Expired requests are cancelled at startup.
- Phase 3's test results were fabricated ("3 passed" whenever an agent
  mentioned tests). They are now parsed from real runner output only.
- Terminal launcher rewritten: no token literal, no e-mail addresses, no
  injected commands, no LiteLLM auto-start. Personal identifiers were removed
  from the code.
- Rate limit for mutations, a queue cap (429), bounded metadata, and CSP
  plus security headers on the dashboard.
- Structured, redacted, rotating JSON logs. Diagnostics health and export.
  DB integrity checks. Verified backup and restore.

### Multi-agent intelligence (Phase 5)
- `auto` mode with a deterministic, explainable analyzer (kind, complexity,
  role-aware routing; never a paused agent; rationale recorded). Plan preview
  endpoint and panel.
- Cross-review loop: implement → review → revise → reviewer verifies, at
  most 3 rounds. An approval ends it early. Unresolved findings escalate to
  the user.
- Review findings: CRITICAL to INFO severity, evidence, impact,
  reproduction, recommendation, and resolution status (accepted, rejected,
  fixed, verified, unresolved) across rounds.
- Context management: per-section budgets, duplicate removal, relevant-file
  hints, session-aware reuse, and other agents' messages framed as data,
  not instructions.
- Messages: threading, task context view, `escalation` type; the API can no
  longer post in an agent's name.
- Project memory (table `memory_entries`): facts vs proposals, search,
  versions (supersede/history), freshness from git, redaction. Agents and
  Meridian only propose.
- Meridian-run verification of affected tests after workspace-edit work; a
  failing check fails the run.
- Read-only diff preview. Approval Center, Memory and Health pages.
  Analytics shows requests and cache tokens.

### Productization (Phase 6)
- `scripts/meridian.ps1`: doctor, start, stop and status. No duplicates, no
  restart loops; it stops only what it started.
- `python -m meridian.ops.doctor` and `python -m meridian.ops.backup`.
- New README, OPERATIONS, DEVELOPER and RELEASE_CHECKLIST docs. The UI is
  monochrome only.

### Migration
- 0003 (additive): `approvals`, `memory_entries`,
  `agent_messages.parent_message_id`. An existing database needs approval to
  upgrade; it is backed up first.

### API changes
- Review finding severity is normalised: `warning` → `medium`, `error` →
  `high`. `POST /agents/{id}/instruction` now returns 201 with a task and an
  execution.
- `POST /messages` accepts `sender: "user"` only.
- New routes: `/tasks/plan`, `/memory/*`, `/diagnostics/*`, `/git/diff`,
  `/messages/{id}/thread`, `/messages/context/{task}`.

## 0.1.0
Phases 1–3: adapters, orchestration, dashboard, two-agent operation.
