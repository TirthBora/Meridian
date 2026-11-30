"""Project memory API (API_CONTRACTS.md §Memory).

Agents and Meridian write ``proposal`` entries only; promoting to ``fact``,
marking ``outdated`` and superseding are operator actions through this API.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from meridian.api.state import AppState, get_state
from meridian.db.models import MemoryEntryModel
from meridian.orchestration import memory

router = APIRouter(prefix="/api/v1/memory", tags=["memory"])
Kind = Literal["adr", "decision", "architecture", "repository_structure", "known_bug", "resolved_bug",
               "api_contract", "convention", "test_instructions", "worktree_ownership", "tech_debt",
               "review_finding", "implementation_note"]
FILE = Field(default_factory=list, max_length=50)


class MemoryEntry(BaseModel):
    id: str
    kind: str
    title: str
    content: str
    status: str
    freshness: str
    source_files: list[str]
    tags: list[str]
    author: str
    source_task_id: str | None = None
    source_execution_id: str | None = None
    git_commit: str | None = None
    supersedes_id: str | None = None
    created_at: datetime
    updated_at: datetime


class MemoryCreate(BaseModel):
    kind: Kind
    title: str = Field(..., min_length=1, max_length=300)
    content: str = Field(..., min_length=1, max_length=8000)
    status: Literal["fact", "proposal"] = "proposal"
    source_files: list[str] = FILE
    tags: list[str] = Field(default_factory=list, max_length=20)
    git_commit: str | None = Field(None, pattern=r"^[0-9a-f]{7,64}$")


class MemoryUpdate(BaseModel):
    status: Literal["fact", "proposal", "outdated"] | None = None
    tags: list[str] | None = Field(None, max_length=20)


class MemorySupersede(BaseModel):
    title: str | None = Field(None, max_length=300)
    content: str = Field(..., min_length=1, max_length=8000)
    status: Literal["fact", "proposal"] = "proposal"
    source_files: list[str] | None = Field(None, max_length=50)


async def _out(state: AppState, rows: list[MemoryEntryModel]) -> list[MemoryEntry]:
    root = memory.project_root(state.settings)
    head = await asyncio.to_thread(memory.head_commit, root) if root.is_dir() else None
    result = []
    for r, fresh in zip(rows, await asyncio.to_thread(memory.freshness_many, rows, root, head)):
        result.append(MemoryEntry(id=r.id, kind=r.kind, title=r.title, content=r.content, status=r.status,
                                  freshness=fresh, source_files=r.source_files, tags=r.tags, author=r.author,
                                  source_task_id=r.source_task_id, source_execution_id=r.source_execution_id,
                                  git_commit=r.git_commit, supersedes_id=r.supersedes_id,
                                  created_at=r.created_at, updated_at=r.updated_at))
    return result


@router.get("")
async def list_memory(q: str = Query("", max_length=500), kind: Kind | None = None,
                      status: Literal["fact", "proposal", "outdated", "superseded"] | None = None,
                      include_superseded: bool = False, limit: int = Query(50, ge=1, le=500),
                      state: AppState = Depends(get_state)) -> dict:
    async with state.db.session() as s:
        rows = await memory.search(s, q, kind=kind, status=status, include_superseded=include_superseded, limit=limit)
        everything = await memory.search(s, q, kind=kind, status=status, include_superseded=include_superseded,
                                         limit=100_000)
    return {"entries": await _out(state, rows), "total": len(everything), "returned": len(rows)}


@router.post("", response_model=MemoryEntry, status_code=201)
async def create_memory(req: MemoryCreate, state: AppState = Depends(get_state)) -> MemoryEntry:
    root = memory.project_root(state.settings)
    commit = req.git_commit or (await asyncio.to_thread(memory.head_commit, root) if root.is_dir() else None)
    async with state.db.session() as s:
        row = memory.new_entry(
            s, state.settings, kind=req.kind, title=req.title, content=req.content, status=req.status,
            author="user", source_files=req.source_files, tags=req.tags, git_commit=commit)
        await s.commit()
    return (await _out(state, [row]))[0]


@router.get("/{entry_id}", response_model=MemoryEntry)
async def get_memory(entry_id: str, state: AppState = Depends(get_state)) -> MemoryEntry:
    async with state.db.session() as s:
        row = await s.get(MemoryEntryModel, entry_id)
    if row is None:
        raise HTTPException(404, "memory entry not found")
    return (await _out(state, [row]))[0]


@router.get("/{entry_id}/history")
async def memory_history(entry_id: str, state: AppState = Depends(get_state)) -> dict:
    """The version chain: this entry and every entry it superseded (newest first)."""
    chain = []
    async with state.db.session() as s:
        row = await s.get(MemoryEntryModel, entry_id)
        if row is None:
            raise HTTPException(404, "memory entry not found")
        newer = (await s.scalars(select(MemoryEntryModel).where(MemoryEntryModel.supersedes_id == entry_id))).first()
        while row is not None and len(chain) < 50:
            chain.append(row)
            row = await s.get(MemoryEntryModel, row.supersedes_id) if row.supersedes_id else None
    return {"entries": await _out(state, chain), "superseded_by": newer.id if newer else None}


@router.patch("/{entry_id}", response_model=MemoryEntry)
async def update_memory(entry_id: str, req: MemoryUpdate, state: AppState = Depends(get_state)) -> MemoryEntry:
    async with state.db.session() as s:
        row = await s.get(MemoryEntryModel, entry_id)
        if row is None:
            raise HTTPException(404, "memory entry not found")
        if row.status == "superseded":
            raise HTTPException(409, "a superseded entry is read-only; edit its newest version")
        if req.status:
            row.status = req.status
        if req.tags is not None:
            row.tags = req.tags
        await s.commit()
    return (await _out(state, [row]))[0]


@router.post("/{entry_id}/supersede", response_model=MemoryEntry, status_code=201)
async def supersede_memory(entry_id: str, req: MemorySupersede, state: AppState = Depends(get_state)) -> MemoryEntry:
    async with state.db.session() as s:
        old = await s.get(MemoryEntryModel, entry_id)
        if old is None:
            raise HTTPException(404, "memory entry not found")
        if old.status == "superseded":
            raise HTTPException(409, "entry already superseded")
        new = memory.new_entry(s, state.settings, kind=old.kind, title=req.title or old.title, content=req.content,
                               status=req.status, author="user",
                               source_files=req.source_files if req.source_files is not None else old.source_files,
                               tags=old.tags, supersedes_id=old.id)
        old.status = "superseded"
        await s.commit()
    return (await _out(state, [new]))[0]
