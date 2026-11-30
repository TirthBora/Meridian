"""Environment and prerequisite checks: ``python -m meridian.ops.doctor [--json]``.

Read-only. It never invokes an agent CLI with a prompt, never logs in, never
switches accounts, never writes configuration, and never prints credential
values (routing variables are reported by name only). Antigravity is checked
for presence only while it is paused.

Each check reports ``ok | warn | fail`` with a remediation hint. Exit code 1
if any check fails.
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import socket
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from meridian.config import MeridianSettings, display_path, get_settings
from meridian.db import integrity
from meridian.db.seed import AGENT_DEFINITIONS, worktree_for

REPO_ROOT = Path(__file__).resolve().parents[3]
MIN_PYTHON = (3, 11)
MIN_NODE = 18


@dataclass
class Check:
    name: str
    status: str  # ok | warn | fail
    detail: str
    remediation: str | None = None


def _version(argv: list[str]) -> str | None:
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    text = (out.stdout or out.stderr).strip().splitlines()
    return text[0].strip() if out.returncode == 0 and text else None


def _port_in_use(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def _http_ok(url: str, timeout: float = 2.0) -> bool:
    try:
        with urlopen(Request(url, headers={"User-Agent": "meridian-doctor"}), timeout=timeout) as resp:  # noqa: S310 - loopback only
            return 200 <= resp.status < 300
    except Exception:  # noqa: BLE001 - any failure means "not healthy"
        return False


def run_checks(settings: MeridianSettings) -> list[Check]:
    checks: list[Check] = []
    add = checks.append

    add(Check("os", "ok" if sys.platform == "win32" else "warn", f"{platform.system()} {platform.release()}",
              None if sys.platform == "win32" else "Meridian is developed and verified on Windows; other OSes are untested"))
    py_ok = sys.version_info[:2] >= MIN_PYTHON
    add(Check("python", "ok" if py_ok else "fail", f"{platform.python_version()} at {display_path(sys.executable)}",
              None if py_ok else f"Install Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+"))

    node = _version(["node", "--version"]) if shutil.which("node") else None
    major = int(node.lstrip("v").split(".")[0]) if node and node.lstrip("v").split(".")[0].isdigit() else 0
    add(Check("node", "ok" if major >= MIN_NODE else "fail", node or "not found",
              None if major >= MIN_NODE else f"Install Node.js {MIN_NODE}+ (https://nodejs.org)"))
    pm = next((p for p in ("pnpm", "npm") if shutil.which(p)), None)
    add(Check("package manager", "ok" if pm else "fail", pm or "neither pnpm nor npm found",
              None if pm else "Install pnpm (npm i -g pnpm) or use npm"))
    fe = REPO_ROOT / "frontend"
    has_nm = (fe / "node_modules").is_dir()
    add(Check("frontend dependencies", "ok" if has_nm else "fail", "installed" if has_nm else "node_modules missing",
              None if has_nm else "cd frontend; pnpm install --frozen-lockfile"))
    built = (fe / ".next" / "BUILD_ID").is_file()
    add(Check("frontend build", "ok" if built else "warn", "production build present" if built else "not built",
              None if built else "scripts/meridian.ps1 start builds it once (or: cd frontend; pnpm build)"))

    # Agent CLIs: resolution only.
    try:
        from meridian.adapters.executables import resolve_claude_code

        exe = resolve_claude_code(settings.claude_code_executable)
        ver = _version([str(exe), "--version"])
        add(Check("claude code CLI", "ok", f"{ver or 'version unknown'} at {display_path(exe)}"))
    except Exception as exc:  # noqa: BLE001
        add(Check("claude code CLI", "fail", f"not resolvable: {exc}", "npm i -g @anthropic-ai/claude-code"))
    cpro = Path(settings.cpro_config_dir)
    add(Check("claude pro profile", "ok" if cpro.is_dir() else "fail", display_path(cpro),
              None if cpro.is_dir() else "Log in once with your cpro alias (CLAUDE_CONFIG_DIR=~/.claude-pro); Meridian never logs in for you"))
    gem = Path.home() / ".claude"
    add(Check("gemini-backed profile", "ok" if gem.is_dir() else "fail", display_path(gem),
              None if gem.is_dir() else "Run claude once to create the default profile"))

    from meridian.adapters.executables import resolve_routing

    try:
        routing = resolve_routing(("ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"))
        names = sorted(routing.values)
        base = routing.values.get("ANTHROPIC_BASE_URL")
        add(Check("gemini routing", "ok" if base else "fail",
                  f"set from {routing.source}: {', '.join(names) or 'nothing'} (values not shown)",
                  None if base else "Set ANTHROPIC_BASE_URL (and key) in your user environment for the Gemini-backed claude"))
    except ValueError as exc:
        base = None
        add(Check("gemini routing", "fail", f"invalid: {exc}", "Fix ANTHROPIC_BASE_URL in your user environment"))
    if base:
        u = urlparse(base)
        alive = _http_ok(base.rstrip("/") + "/health/liveliness")
        add(Check("litellm proxy", "ok" if alive else "fail", f"{u.hostname}:{u.port} {'reachable' if alive else 'not reachable'}",
                  None if alive else "scripts/meridian.ps1 start launches it from your existing config (never modified)"))

    agy = shutil.which(settings.agy_executable) if settings.agy_executable else None
    if settings.is_paused("antigravity"):
        add(Check("antigravity", "ok", f"PAUSED ({settings.paused_reason}); CLI {'present' if agy else 'not found'}; not invoked",
                  "Reactivate manually: docs/OPERATIONS.md section Antigravity"))
    else:
        add(Check("antigravity", "ok" if agy else "fail", f"active; CLI {'present' if agy else 'not found'}",
                  None if agy else "Install agy or pause it again (MERIDIAN_PAUSED_AGENTS)"))

    for defn in AGENT_DEFINITIONS:
        wt = worktree_for(defn, settings)
        ok = wt.is_dir()
        add(Check(f"worktree {defn.id.value}", "ok" if ok else "warn", display_path(wt),
                  None if ok else f"git worktree add {display_path(wt)} {defn.branch}"))

    for name, port in (("backend port", settings.port), ("frontend port", 3000)):
        used = _port_in_use("127.0.0.1", port)
        add(Check(name, "ok", f"{port} {'in use (a running service, or another program)' if used else 'free'}"))

    db = Path(settings.resolved_db_path)
    if db.is_file():
        rep = integrity.check(db, quick=True)
        status = "ok" if rep.ok else ("warn" if rep.integrity == "ok" and not rep.foreign_key_violations else "fail")
        add(Check("database", status, f"revision {rep.revision} (head {rep.head}), integrity {rep.integrity}",
                  None if rep.ok else ("Back up, then: python -m meridian.db.migrate --approve"
                                       if rep.integrity == "ok" else "Restore a verified backup (python -m meridian.ops.backup)")))
    else:
        add(Check("database", "ok", "not created yet (created on first start)"))
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m meridian.ops.doctor")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    checks = run_checks(get_settings())
    if args.json:
        print(json.dumps([asdict(c) for c in checks], indent=2))
    else:
        for c in checks:
            print(f"[{c.status.upper():4}] {c.name:24} {c.detail}")
            if c.remediation and c.status != "ok":
                print(f"       -> {c.remediation}")
    return 1 if any(c.status == "fail" for c in checks) else 0


if __name__ == "__main__":
    raise SystemExit(main())
