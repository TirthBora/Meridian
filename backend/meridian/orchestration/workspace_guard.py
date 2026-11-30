"""Before/after snapshots of an agent worktree around one step.

Detects which files a step changed and, critically, whether it touched a file
that already had uncommitted changes before the step started (work Meridian
must never silently overwrite). Read-only: only ``git status`` and file
hashing; nothing in the worktree is modified, staged or locked.
"""

from __future__ import annotations

import asyncio
import hashlib
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

MAX_TRACKED = 2_000  # dirty entries beyond this are not hashed (pathological trees)


@dataclass
class Snapshot:
    available: bool
    entries: dict[str, str] = field(default_factory=dict)  # path -> "XY:<sha256|missing>"


@dataclass
class WorkspaceDelta:
    changed: list[str]
    preexisting_touched: list[str]  # were dirty before the step and changed again

    @property
    def any(self) -> bool:
        return bool(self.changed)


def _git_status(root: Path) -> list[tuple[str, str]] | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain=v1", "-z", "--untracked-files=all"],
            capture_output=True, timeout=20, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    items: list[tuple[str, str]] = []
    parts = out.stdout.decode("utf-8", "replace").split("\0")
    i = 0
    while i < len(parts):
        entry = parts[i]
        i += 1
        if len(entry) < 4:
            continue
        code, path = entry[:2], entry[3:]
        if code[0] in "RC":  # rename/copy: the next field is the source path
            i += 1
        items.append((code, path))
    return items


def _digest(path: Path) -> str:
    try:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return "missing"


def _snapshot(root: Path) -> Snapshot:
    status = _git_status(root)
    if status is None:
        return Snapshot(available=False)
    entries = {path: f"{code}:{_digest(root / path)}" for code, path in status[:MAX_TRACKED]}
    return Snapshot(available=True, entries=entries)


async def snapshot(root: Path) -> Snapshot:
    return await asyncio.to_thread(_snapshot, root)


def compare(before: Snapshot, after: Snapshot) -> WorkspaceDelta:
    if not (before.available and after.available):
        return WorkspaceDelta([], [])
    paths = set(before.entries) | set(after.entries)
    changed = sorted(p for p in paths if before.entries.get(p) != after.entries.get(p))
    touched = sorted(p for p in changed if p in before.entries)
    return WorkspaceDelta(changed, touched)
