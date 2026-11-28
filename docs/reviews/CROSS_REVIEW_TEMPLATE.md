# Cross-Agent Review Template

Use this template for all inter-agent reviews (`POST /api/v1/reviews`) and PR/branch evaluations.
Per **ADR-005**, `reviewer_agent` MUST NOT equal `author_agent`.

---

## Review Metadata

- **Execution ID:** `<uuid>`
- **Step ID:** `<uuid | null>`
- **Author Agent:** `<claude | gemini | antigravity>`
- **Reviewer Agent:** `<claude | gemini | antigravity>` *(must differ from Author Agent)*
- **Branch / Worktree:** `<branch-name>`
- **Decision:** `<approved | changes_requested | rejected>`

---

## 1. Summary

Provide a concise 2-4 sentence assessment of the implementation, focusing on correctness, contract adherence, and isolation guarantees.

---

## 2. Verification Evidence

- **Tests Executed:** `<exact command run>`
- **Test Results:** `<passed / failed / skipped counts>`
- **Secret Scan:** `node scripts/secret-scan.mjs` -> `<clean | findings>`
- **Files Inspected:**
  - `<path/to/file>`

---

## 3. Checklist

- [ ] Changes are scoped strictly to the author's assigned worktree/directories
- [ ] API payloads and status codes match `docs/API_CONTRACTS.md`
- [ ] Database constraints and migrations match `docs/DATABASE_SCHEMA.md`
- [ ] Subprocess calls use `shell=False` and argument lists (no shell string interpolation)
- [ ] Environment allowlist enforced; no host/Catalyst config interference
- [ ] Path operations enforce worktree containment
- [ ] No secrets, tokens, or credentialed URLs committed

---

## 4. Findings

| ID | Severity | File & Line | Category | Description | Recommended Fix |
|---|---|---|---|---|---|
| F-01 | `critical \| high \| medium \| low \| info` | `path:line` | `security \| contract \| correctness \| perf \| style` | ... | ... |

---

## 5. Follow-up Actions

- [ ] Action item 1 (Owner: `<agent>`)
