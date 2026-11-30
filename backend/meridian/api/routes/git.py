"""Read-only git safety views: worktree ownership/status and merge-conflict preview."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, Query

import asyncio
import subprocess

from fastapi import HTTPException

from meridian.api.state import AppState, get_state
from meridian.db.seed import DEFINITIONS_BY_ID, worktree_for
from meridian.schemas.enums import AgentId
from meridian.security.redactor import SecretRedactor
from meridian.orchestration.git_safety import conflict_reports_async, worktree_statuses_async

router = APIRouter(prefix="/api/v1/git", tags=["git"])
BRANCH = r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$"
MAX_DIFF = 200_000


@router.get("/status")
async def git_status(target: str = Query("develop", pattern=BRANCH), state: AppState = Depends(get_state)) -> dict:
    statuses = await worktree_statuses_async(state.settings, target)
    return {"target": target, "worktrees": [asdict(s) for s in statuses]}


@router.get("/diff")
async def git_diff(agent: str = Query(..., pattern=r"^(claude|gemini|antigravity)$"),
                   path: str | None = Query(None, max_length=500), state: AppState = Depends(get_state)) -> dict:
    """Read-only diff preview of an agent worktree's uncommitted changes (redacted, size-limited)."""
    root = worktree_for(DEFINITIONS_BY_ID[AgentId(agent)], state.settings)
    if path is not None and (path.startswith(("-", "/", "\\")) or ".." in path.replace("\\", "/").split("/")
                             or ":" in path):
        raise HTTPException(422, "path must be relative to the worktree")
    if not root.is_dir():
        raise HTTPException(404, "worktree not found")

    def run() -> tuple[str, bool]:
        args = ["git", "-C", str(root), "diff", "--no-color", "--no-ext-diff", "HEAD"]
        if path:
            args += ["--", path]
        out = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=30, check=False)
        text = out.stdout
        untracked = subprocess.run(["git", "-C", str(root), "ls-files", "--others", "--exclude-standard",
                                    *(["--", path] if path else [])], capture_output=True, text=True, timeout=30,
                                   check=False).stdout.split()
        if untracked:
            text += "\n# untracked (not shown as diff): " + ", ".join(untracked[:200])
        return text[:MAX_DIFF], len(text) > MAX_DIFF

    text, truncated = await asyncio.to_thread(run)
    return {"agent": agent, "path": path, "diff": SecretRedactor().redact(text), "truncated": truncated,
            "note": "Read-only preview of uncommitted changes; Meridian never commits or merges automatically."}


@router.get("/conflicts")
async def git_conflicts(target: str = Query("develop", pattern=BRANCH), state: AppState = Depends(get_state)) -> dict:
    """Merge preview computed in memory (``git merge-tree``); nothing is merged."""
    reports, overlapping = await conflict_reports_async(state.settings, target)
    return {
        "target": target,
        "pairs": [asdict(r) for r in reports],
        "overlapping_uncommitted": overlapping,
        "has_conflicts": any(r.conflicted_files for r in reports) or bool(overlapping),
        "note": "Read-only preview. Meridian never merges automatically; integrate after review.",
    }
