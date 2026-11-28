"""Async SQLAlchemy 2.0 database engine and session factory."""

from __future__ import annotations

from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy import event

from meridian.config import get_settings


def create_meridian_engine() -> AsyncEngine:
    """Create configured async SQLAlchemy engine for SQLite."""
    settings = get_settings()
    engine_instance = create_async_engine(
        settings.db_url,
        echo=settings.echo_sql,
        future=True,
    )
    return engine_instance


engine: AsyncEngine = create_meridian_engine()

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db() -> None:
    """Initialize database tables from declarative base metadata."""
    from meridian.db.base import Base

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def close_db() -> None:
    """Dispose of engine connection pool on shutdown."""
    await engine.dispose()
