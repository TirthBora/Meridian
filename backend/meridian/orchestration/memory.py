"""Project engineering memory: curated, searchable, version-aware (Phase 5.5).

- Entries are short summaries (decisions, ADRs, bugs, conventions, review
  findings, ownership ...), never CLI transcripts.
- ``status``: ``fact`` (verified by a human), ``proposal`` (written by an agent
  or by Meridian after a task, unverified), ``outdated``, ``superseded``.
  Meridian only ever writes proposals; promoting to fact is a human action.
- Version awareness: an entry records the git commit it was written against.
  If any of its source files changed since that commit, retrieval labels it
  ``possibly_outdated`` so stale knowledge never silently overrides the code.
- Replacing an entry creates a new version (``supersedes_id``); the old one is
  kept and marked superseded.
"""

from __future__ import annotations

import asyncio
import re
import subprocess
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.config import MeridianSettings
from meridian.db.models import MemoryEntryModel
from meridian.db.seed import DEFINITIONS_BY_ID, worktree_for
from meridian.schemas.enums import AgentId

KINDS = ("adr", "decision", "architecture", "repository_structure", "known_bug", "resolved_bug", "api_contract",
         "convention", "test_instructions", "worktree_ownership", "tech_debt", "review_finding",
         "implementation_note")
STATUSES = ("fact", "proposal", "outdated", "superseded")
_WORD = re.compile(r"[a-z0-9_]{3,}")
STOP = frozenset("the and for with that this from into have will should would could when what which "
                 "about there their them they then than your you are was were been being not but all any "
                 "can its our out use using used also more most only other some such very task please".split())


def project_root(settings: MeridianSettings) -> Path:
    """The repository memory entries describe: the lead agent's worktree."""
    return worktree_for(DEFINITIONS_BY_ID[AgentId.CLAUDE], settings)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=15, check=False)


def head_commit(root: Path) -> str | None:
    try:
        out = _git(root, "rev-parse", "HEAD")
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


@lru_cache(maxsize=512)
def _changed_since(root: str, commit: str, head: str, files: tuple[str, ...]) -> bool:
    if not files or not re.fullmatch(r"[0-9a-f]{7,64}", commit):
        return False
    try:
        out = _git(Path(root), "diff", "--quiet", commit, head, "--", *files)
    except (OSError, subprocess.SubprocessError):
        return False
    return out.returncode == 1


@lru_cache(maxsize=256)
def _changed_files(root: str, commit: str, head: str) -> frozenset[str] | None:
    """Every path changed between ``commit`` and ``head`` (one git call per commit)."""
    if not re.fullmatch(r"[0-9a-f]{7,64}", commit or "") or not re.fullmatch(r"[0-9a-f]{7,64}", head or ""):
        return None
    try:
        out = _git(Path(root), "diff", "--name-only", commit, head)
    except (OSError, subprocess.SubprocessError):
        return None
    return frozenset(ln.strip() for ln in out.stdout.splitlines() if ln.strip()) if out.returncode == 0 else None


def freshness_many(entries: list[MemoryEntryModel], root: Path, head: str | None) -> list[str]:
    """Freshness for many entries with one ``git diff --name-only`` per distinct commit."""
    out = []
    for e in entries:
        if e.status in ("outdated", "superseded"):
            out.append(e.status)
        elif not e.git_commit or not e.source_files or not head:
            out.append("unknown")
        else:
            changed = _changed_files(str(root), e.git_commit, head)
            if changed is None:
                out.append("unknown")
            else:
                out.append("possibly_outdated" if changed & {f.replace("\\", "/") for f in e.source_files} else "current")
    return out


def freshness(entry: MemoryEntryModel, root: Path, head: str | None) -> str:
    """``current`` | ``possibly_outdated`` | ``unknown`` (no commit/files recorded)."""
    if entry.status in ("outdated", "superseded"):
        return entry.status
    if not entry.git_commit or not entry.source_files or not head:
        return "unknown"
    safe = tuple(f for f in entry.source_files if f and not f.startswith("-") and ".." not in f)
    return "possibly_outdated" if _changed_since(str(root), entry.git_commit, head, safe) else "current"


def terms(text: str) -> set[str]:
    return {w for w in _WORD.findall((text or "").lower()) if w not in STOP}


def score(entry: MemoryEntryModel, query_terms: set[str], files: set[str]) -> float:
    if not query_terms and not files:
        return 0.0
    hay_title = terms(entry.title)
    hay = hay_title | terms(entry.content) | {t.lower() for t in entry.tags}
    s = 2.0 * len(query_terms & hay_title) + len(query_terms & hay)
    s += 3.0 * len(files & set(entry.source_files))
    if entry.status == "fact":
        s *= 1.5
    return s


async def search(s: AsyncSession, query: str = "", *, kind: str | None = None, status: str | None = None,
                 include_superseded: bool = False, files: list[str] | None = None, limit: int = 20,
                 ) -> list[MemoryEntryModel]:
    q = select(MemoryEntryModel)
    if kind:
        q = q.where(MemoryEntryModel.kind == kind)
    if status:
        q = q.where(MemoryEntryModel.status == status)
    elif not include_superseded:
        q = q.where(MemoryEntryModel.status != "superseded")
    rows = list((await s.scalars(q.order_by(MemoryEntryModel.updated_at.desc()).limit(1000))).all())
    qt, fs = terms(query), set(files or [])
    if not qt and not fs:
        return rows[:limit]
    ranked = sorted(((score(r, qt, fs), r) for r in rows), key=lambda x: -x[0])
    return [r for sc, r in ranked if sc > 0][:limit]


async def for_prompt(s: AsyncSession, settings: MeridianSettings, text: str, files: list[str],
                     limit: int = 6) -> list[tuple[str, str, str, str]]:
    """Relevant entries as (kind, label, title, content); outdated ones are labelled, not hidden."""
    rows = await search(s, text, files=files, limit=limit)
    if not rows:
        return []
    root = project_root(settings)
    head = await asyncio.to_thread(head_commit, root) if root.is_dir() else None
    fresh = await asyncio.to_thread(freshness_many, rows, root, head)
    out = []
    for r, f in zip(rows, fresh):
        if r.status in ("outdated", "superseded"):
            continue
        label = "possibly_outdated" if f == "possibly_outdated" else r.status
        out.append((r.kind, label, r.title, r.content))
    return out


def new_entry(s: AsyncSession, settings: MeridianSettings, *, kind: str, title: str, content: str,
              status: str = "proposal", author: str = "meridian", source_files: list[str] | None = None,
              tags: list[str] | None = None, task_id: str | None = None, execution_id: str | None = None,
              supersedes_id: str | None = None, git_commit: str | None = None) -> MemoryEntryModel:
    if kind not in KINDS:
        raise ValueError(f"unknown memory kind {kind!r}")
    if status not in STATUSES:
        raise ValueError(f"unknown memory status {status!r}")
    from meridian.security.redactor import SecretRedactor

    redactor = SecretRedactor()  # memory is replayed into prompts: never store a secret in it
    title, content = redactor.redact(title), redactor.redact(content)
    root = project_root(settings)
    row = MemoryEntryModel(kind=kind, title=title[:300], content=content[:8000], status=status, author=author[:32],
                           source_task_id=task_id, source_execution_id=execution_id, supersedes_id=supersedes_id,
                           git_commit=git_commit or (head_commit(root) if root.is_dir() else None))
    row.source_files = [f for f in (source_files or []) if f][:50]
    row.tags = [t for t in (tags or []) if t][:20]
    s.add(row)
    return row
