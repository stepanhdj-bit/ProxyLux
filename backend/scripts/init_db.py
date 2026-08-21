"""Создание таблиц БД (для локального dev/demo на SQLite; в production — Alembic).

Запуск:
    DATABASE_URL=sqlite+aiosqlite:////abs/path/dev.db .venv/bin/python scripts/init_db.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app.models  # noqa: F401 — регистрирует metadata
from app.database.base import Base
from app.database.session import get_engine


async def main() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()
    print("OK: tables created")


if __name__ == "__main__":
    asyncio.run(main())
