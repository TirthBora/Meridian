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


class WorkspaceBusy(WorkspaceError):
    """Another process (e.g. a second Meridian backend) is running this agent's worktree."""


async def lock_path_for(path: Path, *, use_git: bool, fallback_dir: Path) -> Path:
    """Where the cross-process lock for an agent worktree lives.

    For a real worktree: its git admin dir (``<repo>/.git/worktrees/<name>/``),
    which is outside the working tree and shared by every process using that
    worktree regardless of MERIDIAN_HOME. Otherwise a hashed file under
    ``fallback_dir`` (used when workspace validation is disabled, e.g. tests).
    """
    if use_git:
        return Path(await _git(path, "rev-parse", "--absolute-git-dir")) / "meridian-agent.lock"
    import hashlib

    digest = hashlib.sha256(os.path.normcase(str(Path(path).resolve())).encode()).hexdigest()[:24]
    return fallback_dir / f"{digest}.lock"


class WorktreeLock:
    """Exclusive, non-blocking OS file lock (released by the OS if the holder dies)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._fd: int | None = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            if os.name == "nt":
                import msvcrt

                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            os.close(fd)
            raise WorkspaceBusy(
                "agent worktree is busy: another Meridian process is running this agent"
            ) from exc
        self._fd = fd

    def release(self) -> None:
        if self._fd is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                os.lseek(self._fd, 0, os.SEEK_SET)
                msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fd, fcntl.LOCK_UN)
        finally:
            os.close(self._fd)
            self._fd = None
