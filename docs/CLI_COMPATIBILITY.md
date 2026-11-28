# Meridian CLI Compatibility Matrix & Fallback Behavior

This document records verified CLI binary behavior, non-interactive flags, output formats, and absent-binary fallback behavior for Meridian's agent and runtime adapters.

---

## 1. Runtime & Agent Binary Matrix (Verified on Windows 11)

| Target | Expected Binary | Verified Resolution (`shutil.which`) | Verified Version Output | Status |
|---|---|---|---|---|
| `claude` | `claude` / `claude.CMD` | `C:\Users\tirth\AppData\Roaming\npm\claude.CMD` | `2.1.332 (Claude Code)` | Ready |
| `agy` | `agy` / `agy.EXE` | `C:\Users\tirth\AppData\Local\agy\bin\agy.EXE` | `1.5.19` | Ready |
| `gemini` | `gemini` | Not on `PATH` (optional) | `null` | Unavailable (fallback) |
| `python` | `python` / `sys.executable` | `C:\Users\tirth\AppData\Local\Programs\Python\Python311\python.exe` | `Python 3.11.9` | Ready (with WindowsApps fallback) |
| `node` | `node` / `node.EXE` | `C:\Program Files\nodejs\node.EXE` | `v22.21.0` | Ready |
| `pnpm` | `pnpm` / `pnpm.CMD` | `C:\Users\tirth\AppData\Roaming\npm\pnpm.CMD` | `10.29.2` | Ready |

---

## 2. Verified Non-Interactive Flags & Output Formats

### Claude Code (`claude`)
- **Non-interactive execution:** `-p` / `--print`
- **Version probe:** `claude --version` -> `2.1.332 (Claude Code)` (exit `0`)
- **Tool/permission scoping:** `--allowedTools`, `--allow-dangerously-skip-permissions` (sandbox-only)
- **Additional workspace dirs:** `--add-dir <directories...>`
- **Minimal isolated mode:** `--bare` (skips user hooks, LSP, plugin sync, auto-memory)
- **System prompt extension:** `--append-system-prompt <prompt>`

### Antigravity CLI (`agy`)
- **Non-interactive execution:** `-p` / `--print` / `--prompt`
- **Timeout control:** `--print-timeout <duration>` (default `0s`)
- **Version probe:** `agy --version` -> `1.5.19` (exit `0`)
- **Output formats:** `--output-format <text|json|stream-json>` (default `text`)
- **Structured output:** `--json-schema <schema-or-path>`
- **Input streaming:** `--input-format <text|stream-json>`
- **Workspace & sandbox:** `--add-dir <dir>`, `--sandbox`, `--mode <accept-edits|auto|plan>`

### Gemini CLI (`gemini`)
- **Expected non-interactive flags:** `-p` / `--prompt`, `--output-format json|stream-json`
- **Version probe:** `gemini --version`
- **Current host status:** Not installed on `PATH`; `scripts/probe_clis.py` reports `available: false, status: "unavailable"`.
