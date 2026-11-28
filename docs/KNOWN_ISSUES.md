# Meridian Known Issues & Operational Constraints

This document tracks known constraints, workarounds, and resolved engineering issues.

---

## 1. Active Constraints & Mitigations

### KI-001: Windows Process Group Termination
- **Component:** Backend CLI Adapters (`subprocess`)
- **Description:** On Windows, terminating a parent CLI process does not automatically kill its spawned child processes unless created with `CREATE_NEW_PROCESS_GROUP`.
- **Mitigation:** In `ProcessManager`, spawn Windows subprocesses with `creationflags=subprocess.CREATE_NEW_PROCESS_GROUP` and use `taskkill /F /T /PID <pid>` on forced termination.

### KI-002: GitHub Fine-Grained Personal Access Token Scoping
- **Component:** Git / GitHub CLI
- **Description:** Fine-grained PATs require explicit repository inclusion or "All repositories" with "Contents: Read and write" to push commits and manage branches.
- **Resolution:** Token scopes verified and confirmed active with repository-level write permissions.

### KI-003: Subprocess Standard Output Buffering
- **Component:** CLI Adapters streaming handler
- **Description:** Some CLI tools buffer stdout when piped, causing delayed log updates in real-time monitors.
- **Mitigation:** Force unbuffered execution where supported (e.g. `PYTHONUNBUFFERED=1`) and use non-blocking asynchronous line readers.
