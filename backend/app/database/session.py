"""Async engine / sessionmaker (lazy-инициализация).

Поддержка PostgreSQL (production) и SQLite (локальный dev/demo без docker):
- SQLite: NullPool (соединение на сессию) + WAL + busy_timeout.
"""
from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def _sqlite_connect(dbapi_connection, _record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        url = settings.database_url
        kwargs: dict = {"pool_pre_ping": True, "echo": settings.debug}
        if url.startswith("sqlite"):
            kwargs.update(poolclass=NullPool, connect_args={"check_same_thread": False})
            _engine = create_async_engine(url, **kwargs)
            event.listens_for(_engine.sync_engine, "connect")(_sqlite_connect)
        else:
            _engine = create_async_engine(url, pool_size=10, max_overflow=20, **kwargs)
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _sessionmaker
    if _sessionmaker is None:
        _sessionmaker = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _sessionmaker


async def get_session() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session
