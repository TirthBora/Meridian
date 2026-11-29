"""Containment checks keeping file paths inside an agent's own worktree.

Recovered from uncommitted work found in the claude-backend-orchestration
worktree (original author session unverified); adds case-normalised comparison.
"""

from __future__ import annotations

import os
from pathlib import Path


class PathTraversalError(ValueError):
    """A path resolved outside the permitted root."""


class PathGuard:
    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).resolve()

    def resolve_safe(self, candidate: Path | str) -> Path:
        path = Path(candidate)
        resolved = (path if path.is_absolute() else self.root / path).resolve()
        root_n = os.path.normcase(str(self.root))
        res_n = os.path.normcase(str(resolved))
        if res_n != root_n and not res_n.startswith(root_n.rstrip(os.sep + "/") + os.sep):
            raise PathTraversalError(f"path escapes permitted root: {candidate}")
        return resolved

    def is_safe(self, candidate: Path | str) -> bool:
        try:
            self.resolve_safe(candidate)
            return True
        except PathTraversalError:
            return False
