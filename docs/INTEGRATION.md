# Integration Record — `integration/meridian-stable`

Lead: Claude Pro (`cpro`). Date: 2026-11-29. Status: **ready for independent
final review; not merged into `main` or `develop`.**

## 1. Sources (verified before any change)

| Role | Branch | Commit |
|---|---|---|
| Baseline | `develop` | `5b821bc28e18d7c1450871067d02ade2c9f647fe` |
| Backend | `recovery/claude-backend` | `9486e7b9674a7771591a5a1a92479a1a2b4b1d2f` |
| Frontend | `agent/antigravity-frontend-dashboard` | `c5618027d05c5079e4d5ddcad9e6b0f4b6045ea0` |
| Stable (unchanged) | `main` | `e2eb66e4ae68949fd8f4b840bd88fe17a09e5a1c` |

Ancestry: `develop` is an ancestor of both sources. Backend and frontend share
merge base `5320f1b`; since then no file is changed on both sides
(`58ed5a2` on the frontend is an empty "sync" commit). The frontend branch
changes only `frontend/`.

## 2. Merges and conflicts

Integration worktree: `~/meridian-worktrees/integration-stable`, branch created
from `develop` at `5b821bc`.

1. `3a86142` — `--no-ff` merge of `recovery/claude-backend`: **no conflicts**.
2. `a7af812` — `--no-ff` merge of `agent/antigravity-frontend-dashboard`: **no conflicts**.

Original histories and authorship are preserved; no source branch was modified.
No conflict resolution was needed, so nothing was discarded.

## 3. Fixes made during integration

### Frontend security (BFF and browser client)
| Commit | Issue found | Fix |
|---|---|---|
| `753a2c7` | `MERIDIAN_BACKEND_URL` unrestricted: the proxy would attach the token to any URL | Loopback-only backend origin; token never sent on misconfiguration |
| `753a2c7` | `fetch` followed redirects with the bearer token | `redirect: "error"` |
| `753a2c7` | BFF had no CSRF/Origin/Host checks: any website could make the browser POST through it with the server's token | Host allow-list, Origin allow-list, `Sec-Fetch-Site`, required `X-Meridian-Client` + Origin for POST/PATCH |
| `753a2c7` | Env-var token override; DELETE allowed; token-like query params forwarded | File-only token, `server-only` guard, GET/POST/PATCH only, params stripped |
| `f4fe494` | `NEXT_PUBLIC_API_URL`/`NEXT_PUBLIC_WS_URL` let the browser bypass the BFF or send tickets anywhere; a browser token-provider hook existed | Overrides and hook removed; WS target = BFF-supplied `ws_origin`, re-validated as loopback |
| `796ad77` | `next dev/start` listened on all interfaces (token-holding BFF on the LAN) | Bound to `127.0.0.1` |
| `796ad77` | `pnpm test` ran a live suite that calls `/retry` (real, paid agent runs against a real backend) | Excluded by default; opt-in `MERIDIAN_LIVE_TESTS=1` + explicit backend URL |
| `9c34f7f` | One-click Deep Probe spent tokens without warning | Confirming second click |

### Frontend correctness and contract
| Commit | Issue | Fix |
|---|---|---|
| `6ac9847` | SSE fallback used `onmessage`, but the backend sends named events → nothing displayed | Listener per event type |
| `6ac9847` | After completion the hook reconnected every 3 s forever, fetching tickets | Stops on terminal status / normal close |
| `ee8a0a1` | `UsageSummary.cost_bases` typed as a record; backend returns a list | `CostBasis[]`; "Partial" cost label |
| `8877937` | Six fields the backend may return as `null` typed non-null | Typed nullable; mechanical contract test added |
| `0a6cdd4` | Live suite hard-coded `ws://127.0.0.1:8000` and Origin `localhost:3000` | Uses configured backend/dashboard |
| `69f99cc` | Test used `vi` without import → `tsc` failed | Import added |

### Backend
| Commit | Issue | Fix |
|---|---|---|
| `dcfafa6` | Job Object assignment race (child ran before being contained) | Created suspended → assigned → resumed |
| `20dcb1b` | Per-agent locks were per-process; two backends could run one worktree twice | OS file lock in the worktree's git admin dir |
| `841f06b` | Startup ran `alembic upgrade head` on any database | Policy: create / no-op / back up then upgrade / refuse legacy or unknown revisions |
| `30a2dbc` | Cancel immediately after retry missed a step still being prepared (run kept going) | Re-check after key registration; cancel loops until the run ends |
| `854f707` | Secret scanner flagged 11 synthetic test fixtures in history (push would fail) | Reviewed fingerprint allow-list; real tokens still caught |

## 4. Validation (this machine: Windows 11, Python 3.13.7, Node 22.21.0, pnpm 10.29.2)

| Suite | Result |
|---|---|
| Backend `pytest` (full) | **336 passed, 0 failed, 1 skipped** (non-Windows-only test) |
| — includes auth 46, WebSocket 26, stream redaction 105, adapters 20, process 11, worktree lock 4, migrations 3 + policy 7, frontend contract 29 | |
| Frontend `tsc --noEmit` | **0 errors** |
| Frontend `vitest` | **69 passed** (5 files; live suite excluded by design) |
| Frontend production build (`next build`, clean `.next`) | **succeeded** |
| Combined stack, `frontend/scripts/e2e-local-check.mjs` (dashboard :3100 → BFF → backend :8765, fake adapters) | **39/39 checks** |
| Frontend live suite against the same harness (`MERIDIAN_LIVE_TESTS=1`) | **15/15** |
| Secret scan: tracked files / 120 commits since `develop` | **clean** (after the reviewed allow-list); live and harness tokens appear in no commit |
| Real CLIs | `--version` only (no tokens) for cpro, Gemini-backed claude, agy (1.5.20) through the suspended-start path |

No paid agent executions were run during this integration.

The combined check covers: health, agents, cheap probe, all five modes,
cancel, 409 transitions, retry, pause/resume note, manual/self reviews and
update, analytics partial cost, shared context, ticketed WebSocket and SSE to
completion; and rejection of missing/invalid tokens, hostile Origins (with a
valid token), DNS-rebinding Hosts on both backend and BFF, cross-site POST,
missing client header, non-allow-listed paths, forged POST side effects,
WebSocket hostile origin / missing / reused / token-as-ticket; and the token's
absence from all pages, BFF responses and client bundles.

## 5. Observations outside this branch (not changed)

- A backend from `recovery/claude-backend` with the **real** adapters was
  running on `127.0.0.1:8000` (started 01:04, not by this integration) using
  `~/.meridian`. Its database records 10 real agent runs (5 Claude Pro, 5
  Gemini-backed) between 2026-11-28 19:55 and 2026-11-29 04:33 UTC from the
  frontend's live test; the original Claude worktree was verified unchanged
  afterwards. It was left running; `~/.meridian` was only read.
- `agy` reports version 1.5.20 (1.5.19 on 2026-11-28).

## 6. Remaining limitations

See `docs/KNOWN_ISSUES.md`: same-user trust boundary (KI-005), single-worker
WebSocket tickets (KI-015), paid live suite (KI-016), refusal of legacy
databases (KI-017), Store-packaged executables escaping jobs (KI-001),
best-effort redaction (KI-014), MCP not implemented (KI-010). Not
production-certified: validated locally on one Windows machine.
