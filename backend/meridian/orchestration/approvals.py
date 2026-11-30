"""Human approval gate: classification of sensitive work and the persistent ApprovalManager.

Rules (docs/SECURITY.md §Approvals):
- A sensitive execution cannot start until a human approves it. Its
  approval request is a row in ``approvals``; the decision is written once,
  with who decided, when and why, and is final (audit history).
- Only a human actor (``user:*``) can decide. Agents never hold the API token
  (the child environment is sanitised and the token file is a denied read),
  and a request can never be decided by the party that requested it.
- Pending requests expire (``approval_ttl_hours``). An expired request can no
  longer be approved; its execution is cancelled, never started.
- There is one enforcement path. ``/executions/{id}/approve`` and
  ``/approvals/{id}/decision`` both go through ``ExecutionScheduler.decide``;
  ``start``, ``retry``, ``follow_up`` and direct agent instructions all
  classify the work and gate it the same way.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models import ApprovalModel
from meridian.db.session import Database
from meridian.schemas.enums import ApprovalStatus, PermissionProfile

logger = logging.getLogger("meridian.approvals")

# (label, operation type, pattern). Matched case-insensitively against title + prompt.
SENSITIVE_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = tuple(
    (label, op, re.compile(rx, re.IGNORECASE))
    for label, op, rx in (
        ("git commit / merge / push", "git", r"\bgit\s+(?:commit|merge|push|rebase|reset|cherry-pick|tag)\b|\b(?:commit|merge|push)\b.{0,40}\b(?:branch|main|master|develop|changes)\b"),
        ("file deletion", "delete", r"\b(?:delete|remove|rm\s|rmdir|unlink|erase|wipe|purge)\b"),
        ("destructive modification", "destructive", r"\b(?:drop\s+table|truncate|overwrite|force[- ]push|reset\s+--hard|clean\s+-f)\b"),
        ("database migration", "migration", r"\b(?:alembic|migration|migrate|schema\s+change)\b"),
        ("authentication change", "auth", r"\b(?:auth(?:entication|orization)?|credential|password|api[-_ ]?key|token|oauth|login)\b"),
        ("security configuration", "security", r"\b(?:cors|csp|allow-?list|firewall|permission(?:s)?\s+(?:model|profile)|security\s+(?:config|setting|policy))\b"),
        ("production configuration", "config", r"\b(?:production|prod)\s+(?:config|configuration|settings|env)\b|\.env\b"),
        ("dependency installation", "dependency", r"\b(?:pip|npm|pnpm|yarn|poetry|uv)\s+(?:install|add|remove|uninstall|upgrade)\b|\b(?:add|upgrade|bump)\s+(?:a\s+)?dependenc"),
        ("change outside the assigned worktree", "outside_worktree", r"(?:[A-Za-z]:[\\/]|~[\\/]|\.\.[\\/])"),
    )
)

HUMAN_PREFIX = "user"
AGENT_PARTIES = frozenset({"claude", "gemini", "antigravity", "meridian"})


def sensitive_reasons(text: str) -> list[str]:
    return [label for label, _op, rx in SENSITIVE_PATTERNS if rx.search(text or "")]


def approval_reasons(
    title: str,
    prompt: str,
    permission_profile: PermissionProfile,
    require_approval: bool = False,
) -> list[str]:
    """Why this work needs a human decision before it runs ([] = no gate).

    Read-only work cannot change anything (edit/write tools and every mutating
    shell command are denied by the CLI flags), so only workspace-edit work is
    classified by content. ``require_approval`` forces a gate for any profile.
    """
    reasons = ["approval requested"] if require_approval else []
    if permission_profile == PermissionProfile.WORKSPACE_EDIT:
        reasons += sensitive_reasons(f"{title}\n{prompt}")
    return reasons


def risk_for(reasons: list[str]) -> str:
    high = {"git commit / merge / push", "file deletion", "destructive modification", "database migration",
            "authentication change", "security configuration", "production configuration",
            "change outside the assigned worktree"}
    if any(r in high for r in reasons):
        return "high"
    return "medium" if reasons else "low"


def is_human(actor: str) -> bool:
    return actor == HUMAN_PREFIX or actor.startswith(HUMAN_PREFIX + ":")


class ApprovalError(Exception):
    """An approval decision that is not allowed (HTTP 409 / 403)."""

    def __init__(self, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.status_code = status_code


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class ApprovalManager:
    """Persistent approval requests (table ``approvals``)."""

    def __init__(self, db: Database, ttl_hours: float = 24.0) -> None:
        self.db = db
        self.ttl = timedelta(hours=ttl_hours)

    def new_request(
        self,
        s: AsyncSession,
        *,
        operation_type: str,
        description: str,
        requested_by: str,
        reasons: list[str] | None = None,
        task_id: str | None = None,
        execution_id: str | None = None,
        target_resource: str = "",
        risk: str | None = None,
    ) -> ApprovalModel:
        """Adds a pending request to the caller's session (committed with the caller's work)."""
        now = datetime.now(timezone.utc)
        row = ApprovalModel(
            task_id=task_id,
            execution_id=execution_id,
            operation_type=operation_type[:32],
            description=description[:2000],
            target_resource=target_resource[:1000],
            requested_by=requested_by[:32],
            risk=risk or risk_for(reasons or []),
            status=ApprovalStatus.PENDING.value,
            created_at=now,
            expires_at=now + self.ttl,
        )
        row.reasons = list(reasons or [])
        s.add(row)
        logger.info("approval requested op=%s by=%s execution=%s", operation_type, requested_by, execution_id)
        return row

    async def get(self, approval_id: str) -> ApprovalModel | None:
        async with self.db.session() as s:
            return await s.get(ApprovalModel, approval_id)

    async def pending_for_execution(self, s: AsyncSession, execution_id: str) -> ApprovalModel | None:
        return (await s.scalars(select(ApprovalModel).where(
            ApprovalModel.execution_id == execution_id,
            ApprovalModel.status == ApprovalStatus.PENDING.value,
        ).order_by(ApprovalModel.created_at.desc()))).first()

    def check_decidable(self, row: ApprovalModel, actor: str) -> None:
        if not is_human(actor) or actor in AGENT_PARTIES:
            raise ApprovalError("only a human operator can decide an approval request", 403)
        if row.requested_by == actor:
            raise ApprovalError("a request cannot be decided by the party that requested it", 403)
        if row.status != ApprovalStatus.PENDING.value:
            raise ApprovalError(f"approval request is already {row.status}")
        expires = _utc(row.expires_at)
        if expires is not None and expires <= datetime.now(timezone.utc):
            raise ApprovalError("approval request has expired")

    def apply_decision(self, row: ApprovalModel, decision: ApprovalStatus, actor: str, note: str | None) -> None:
        """Validates and records a decision on ``row`` (in the caller's session)."""
        if decision not in (ApprovalStatus.APPROVED, ApprovalStatus.REJECTED):
            raise ApprovalError("decision must be approved or rejected", 422)
        self.check_decidable(row, actor)
        row.status = decision.value
        row.decided_by = actor[:64]
        row.decision_note = (note or "")[:1000] or None
        row.decided_at = datetime.now(timezone.utc)
        logger.info("approval %s %s by %s", row.id, decision.value, actor)

    async def decide_standalone(self, approval_id: str, decision: ApprovalStatus, actor: str,
                                note: str | None) -> ApprovalModel:
        async with self.db.session() as s:
            row = await s.get(ApprovalModel, approval_id)
            if row is None:
                raise KeyError(approval_id)
            self.apply_decision(row, decision, actor, note)  # validates; values below are what it set
            values = {"status": row.status, "decided_by": row.decided_by, "decision_note": row.decision_note,
                      "decided_at": row.decided_at}
            await s.rollback()
            res = await s.execute(update(ApprovalModel).where(
                ApprovalModel.id == approval_id, ApprovalModel.status == ApprovalStatus.PENDING.value,
            ).values(**values))
            if res.rowcount != 1:
                await s.rollback()
                raise ApprovalError("approval request was decided concurrently")
            await s.commit()
            return await s.get(ApprovalModel, approval_id, populate_existing=True)

    async def expire_stale(self) -> list[ApprovalModel]:
        """Marks pending requests past their deadline as expired; returns them."""
        now = datetime.now(timezone.utc)
        async with self.db.session() as s:
            rows = (await s.scalars(select(ApprovalModel).where(
                ApprovalModel.status == ApprovalStatus.PENDING.value,
                ApprovalModel.expires_at.is_not(None),
                ApprovalModel.expires_at <= now,
            ))).all()
            for row in rows:
                row.status = ApprovalStatus.EXPIRED.value
                row.decided_at = now
                row.decided_by = "meridian:expiry"
            await s.commit()
            return list(rows)

    async def supersede_pending(self, s: AsyncSession, execution_id: str, reason: str) -> None:
        await s.execute(update(ApprovalModel).where(
            ApprovalModel.execution_id == execution_id,
            ApprovalModel.status == ApprovalStatus.PENDING.value,
        ).values(status=ApprovalStatus.SUPERSEDED.value, decided_at=datetime.now(timezone.utc),
                 decided_by="meridian", decision_note=reason[:1000]))

    async def list(self, status: str | None = None, execution_id: str | None = None,
                   task_id: str | None = None, limit: int = 200) -> list[ApprovalModel]:
        async with self.db.session() as s:
            q = select(ApprovalModel)
            if status:
                q = q.where(ApprovalModel.status == status)
            if execution_id:
                q = q.where(ApprovalModel.execution_id == execution_id)
            if task_id:
                q = q.where(ApprovalModel.task_id == task_id)
            return list((await s.scalars(q.order_by(ApprovalModel.created_at.desc()).limit(limit))).all())

    async def pending_count(self) -> int:
        async with self.db.session() as s:
            return int(await s.scalar(select(func.count()).select_from(ApprovalModel).where(
                ApprovalModel.status == ApprovalStatus.PENDING.value)) or 0)
