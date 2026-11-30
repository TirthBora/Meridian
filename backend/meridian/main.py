"""FastAPI application factory.

Startup: ensure ~/.meridian, run Alembic migrations to head, seed the agent
registry, mark executions interrupted by a previous crash as failed.
Shutdown: cancel running executions (killing agent process trees).

Run: ``uvicorn meridian.main:app --host 127.0.0.1 --port 8000`` from backend/.
All endpoints except GET /health require the local bearer token; WebSockets
require an allow-listed Origin and a single-use ticket (docs/SECURITY.md §5).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from meridian.adapters.process_manager import AgentProcessManager
from meridian.adapters.registry import AdapterRegistry
from meridian.api.auth import ApiTokenAuth, RequestGuard, require_auth
from meridian.api.ratelimit import RateLimitMiddleware
from meridian.api.routes import (
    agents, analytics, approvals, context, diagnostics, executions, git, health, memory, messages, reviews, tasks, ws,
)
from meridian.api.state import AppState
from meridian.api.tickets import TicketStore
from meridian.security.origin import build_allowlist
from meridian.config import MeridianSettings, get_settings
from meridian.logging_setup import configure_logging
from meridian.db import migrate
from meridian.db.seed import seed_agents
from meridian.db.session import Database
from meridian.orchestration.approvals import ApprovalManager
from meridian.orchestration.event_bus import EventBus
from meridian.orchestration.scheduler import ExecutionScheduler


def create_app(settings: MeridianSettings | None = None, registry: AdapterRegistry | None = None) -> FastAPI:
    settings = settings or get_settings()
    allowlist = build_allowlist(settings.cors_origins)  # fails fast on wildcard/malformed config

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings.ensure_directories()
        configure_logging(settings.home)
        auth = ApiTokenAuth(settings.home)
        auth.initialize()  # creates the owner-only token file on first start; never logged
        # Safe policy for existing databases: back up before upgrading; refuse legacy/unknown ones.
        await migrate.prepare_database_async(
            settings.database_url,
            settings.home / "backups" / "db",
            approve=settings.approve_migrations,
        )
        db = Database(settings.database_url)
        async with db.session() as s:
            await seed_agents(s, settings)
            await s.commit()
        bus = EventBus()
        reg = registry or AdapterRegistry(settings)
        process_manager = AgentProcessManager(settings, reg)
        approval_manager = ApprovalManager(db, ttl_hours=settings.approval_ttl_hours)
        scheduler = ExecutionScheduler(db, reg, bus, settings, process_manager=process_manager,
                                       approval_manager=approval_manager)
        await scheduler.recover_interrupted()
        await scheduler.expire_approvals()
        app.state.meridian = AppState(
            settings=settings,
            db=db,
            registry=reg,
            process_manager=process_manager,
            approval_manager=approval_manager,
            bus=bus,
            scheduler=scheduler,
            auth=auth,
            tickets=TicketStore(ttl_sec=settings.ws_ticket_ttl_sec),
            origin_allowlist=allowlist,
        )
        try:
            yield
        finally:
            await scheduler.shutdown()
            await db.dispose()

    app = FastAPI(title="Meridian", version=settings.version, lifespan=lifespan)
    # Starlette applies the last-added middleware outermost:
    # TrustedHost -> RequestGuard (Origin / Sec-Fetch-Site) -> CORS -> routes.
    # CORS does not allow the Authorization header, so browsers cannot send the
    # bearer token cross-origin at all; REST goes through the dashboard's server.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(settings.cors_origins),
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Content-Type", "Last-Event-ID"],
    )
    app.add_middleware(RateLimitMiddleware, per_minute=settings.rate_limit_per_minute)
    app.add_middleware(RequestGuard, allowlist=allowlist)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

    app.include_router(health.router)  # public: liveness only
    protected = [Depends(require_auth)]
    for module in (agents, tasks, executions, reviews, analytics, context, approvals, messages, git, diagnostics,
                   memory):
        app.include_router(module.router, dependencies=protected)
    app.include_router(ws.router)  # authenticated by single-use ticket + Origin, see routes/ws.py
    return app


def __getattr__(name: str):  # lazy ``app`` so importing this module has no side effects
    if name == "app":
        return create_app()
    raise AttributeError(name)
