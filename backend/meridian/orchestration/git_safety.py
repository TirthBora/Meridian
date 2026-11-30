"""Read-only git inspection of the agents' worktrees.

- status: branch (and whether it is the expected one), HEAD, ahead/behind the
  integration branch, uncommitted files.
- conflicts: for every pair of agent branches, and each agent branch against
  the integration target, ``git merge-tree --write-tree`` computes the merge
  in memory (no checkout, no ref or index change) and lists conflicted files;
  overlapping uncommitted paths across worktrees are reported too.

Nothing here merges, commits, checks out or writes to any worktree. Merging
remains a human decision.
"""

from __future__ import annotations

import asyncio
import subprocess
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

from meridian.config import MeridianSettings, display_path
from meridian.db.seed import AGENT_DEFINITIONS, worktree_for

GIT_TIMEOUT = 30


@dataclass
class WorktreeStatus:
    agent_id: str
    path: str
    expected_branch: str
    is_git: bool = False
    branch: str | None = None
    head: str | None = None
    branch_ok: bool = False
    ahead: int | None = None
    behind: int | None = None
    dirty_files: list[str] = field(default_factory=list)
    dirty_count: int = 0
    error: str | None = None


@dataclass
class ConflictReport:
    left: str
    right: str
    conflicted_files: list[str]
    clean: bool
    error: str | None = None


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=GIT_TIMEOUT,
                          check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                          encoding="utf-8", errors="replace")


def _status(agent_id: str, path: Path, expected: str, target: str) -> WorktreeStatus:
    st = WorktreeStatus(agent_id=agent_id, path=display_path(path), expected_branch=expected)
    if not path.is_dir():
        st.error = "worktree directory does not exist"
        return st
    try:
        top = _git(path, "rev-parse", "--is-inside-work-tree")
        if top.returncode != 0 or top.stdout.strip() != "true":
            st.error = "not a git worktree"
            return st
        st.is_git = True
        st.branch = _git(path, "branch", "--show-current").stdout.strip() or None
        st.head = _git(path, "rev-parse", "--short", "HEAD").stdout.strip() or None
        st.branch_ok = st.branch == expected
        counts = _git(path, "rev-list", "--left-right", "--count", f"{target}...HEAD")
        if counts.returncode == 0 and len(counts.stdout.split()) == 2:
            st.behind, st.ahead = (int(x) for x in counts.stdout.split())
        porcelain = _git(path, "status", "--porcelain=v1", "--untracked-files=normal")
        files = [ln[3:] for ln in porcelain.stdout.splitlines() if len(ln) > 3]
        st.dirty_count = len(files)
        st.dirty_files = files[:100]
    except (OSError, subprocess.TimeoutExpired) as exc:
        st.error = f"git failed: {type(exc).__name__}"
    return st


def _merge_check(repo: Path, left: str, right: str) -> ConflictReport:
    try:
        out = _git(repo, "merge-tree", "--write-tree", "--name-only", "--no-messages", left, right)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return ConflictReport(left, right, [], False, f"git failed: {type(exc).__name__}")
    if out.returncode == 0:
        return ConflictReport(left, right, [], True)
    if out.returncode == 1:  # conflicts: first line is the tree id, then file names
        files = [ln.strip() for ln in out.stdout.splitlines()[1:] if ln.strip()]
        return ConflictReport(left, right, files[:200], False)
    return ConflictReport(left, right, [], False, (out.stderr or out.stdout).strip()[:300])


def worktree_statuses(settings: MeridianSettings, target: str) -> list[WorktreeStatus]:
    return [_status(d.id.value, worktree_for(d, settings), d.branch, target) for d in AGENT_DEFINITIONS]


def conflict_reports(settings: MeridianSettings, target: str) -> tuple[list[ConflictReport], dict[str, list[str]]]:
    statuses = worktree_statuses(settings, target)
    repo = next((worktree_for(d, settings) for d, s in zip(AGENT_DEFINITIONS, statuses) if s.is_git), None)
    reports: list[ConflictReport] = []
    if repo is not None:
        branches = [s.expected_branch for s in statuses if s.is_git]
        for left, right in combinations(branches, 2):
            reports.append(_merge_check(repo, left, right))
        for branch in branches:
            reports.append(_merge_check(repo, target, branch))
    owners: dict[str, list[str]] = {}
    for s in statuses:
        for f in s.dirty_files:
            owners.setdefault(f, []).append(s.agent_id)
    overlapping = {f: agents for f, agents in owners.items() if len(agents) > 1}
    return reports, overlapping


async def worktree_statuses_async(settings: MeridianSettings, target: str) -> list[WorktreeStatus]:
    return await asyncio.to_thread(worktree_statuses, settings, target)


async def conflict_reports_async(settings: MeridianSettings, target: str):
    return await asyncio.to_thread(conflict_reports, settings, target)
