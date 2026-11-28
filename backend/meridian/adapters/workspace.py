"""Pre-launch workspace validation.

Before an agent process starts, its cwd must be an existing Git worktree whose
top level *is* that directory and whose checked-out branch is the agent's
assigned branch. This is what stops an agent from being launched in another
agent's worktree, or in a worktree that someone switched to the wrong branch.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from meridian.security.env_sanitizer import EnvSanitizer


class WorkspaceError(RuntimeError):
    pass


async def _git(cwd: Path, *args: str) -> str:
    proc = await asyncio.create_subprocess_exec(
        "git", *args,
        cwd=str(cwd),
        env=EnvSanitizer().build_env(),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await asyncio.wait_for(proc.communicate(), timeout=15)
    if proc.returncode != 0:
        raise WorkspaceError(f"git {' '.join(args)} failed in {cwd.name}: {err.decode(errors='replace').strip()}")
    return out.decode(errors="replace").strip()


async def validate_workspace(path: Path, expected_branch: str) -> None:
    path = Path(path)
    if not path.is_dir():
        raise WorkspaceError(f"workspace does not exist: {path.name}")
    top = Path(await _git(path, "rev-parse", "--show-toplevel"))
    if os.path.normcase(str(top.resolve())) != os.path.normcase(str(path.resolve())):
        raise WorkspaceError(f"{path.name} is not the top level of its git worktree")
    branch = await _git(path, "rev-parse", "--abbrev-ref", "HEAD")
    if branch != expected_branch:
        raise WorkspaceError(
            f"{path.name} is on branch '{branch}', expected '{expected_branch}'; refusing to launch"
        )
