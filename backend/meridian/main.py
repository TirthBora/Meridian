"""FastAPI application factory.

Startup: ensure ~/.meridian, run Alembic migrations to head, seed the agent
registry, mark executions interrupted by a previous crash as failed.
Shutdown: cancel running executions (killing agent process trees).

Run: ``uvicorn meridian.main:app --host 127.0.0.1 --port 8000`` from backend/.
The API has no authentication; it binds to localhost by default (see
docs/KNOWN_ISSUES.md).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from meridian.adapters.registry import AdapterRegistry
from meridian.api.routes import agents, analytics, context, executions, health, reviews, tasks, ws
from meridian.api.state import AppState
from meridian.config import MeridianSettings, get_settings
from meridian.db import migrate
from meridian.db.seed import seed_agents
from meridian.db.session import Database
from meridian.orchestration.event_bus import EventBus
from meridian.orchestration.scheduler import ExecutionScheduler


def create_app(settings: MeridianSettings | None = None, registry: AdapterRegistry | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings.ensure_directories()
        await migrate.upgrade_async(settings.database_url)
        db = Database(settings.database_url)
        async with db.session() as s:
            await seed_agents(s, settings)
            await s.commit()
        bus = EventBus()
        reg = registry or AdapterRegistry(settings)
        scheduler = ExecutionScheduler(db, reg, bus, settings)
        await scheduler.recover_interrupted()
        app.state.meridian = AppState(settings=settings, db=db, registry=reg, bus=bus, scheduler=scheduler)
        try:
            yield
        finally:
            await scheduler.shutdown()
            await db.dispose()

    app = FastAPI(title="Meridian", version=settings.version, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Content-Type", "Last-Event-ID"],
    )
    for module in (health, agents, tasks, executions, reviews, analytics, context, ws):
        app.include_router(module.router)
    return app


def __getattr__(name: str):  # lazy ``app`` so importing this module has no side effects
    if name == "app":
        return create_app()
    raise AttributeError(name)
