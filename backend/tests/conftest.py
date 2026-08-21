"""Общие фикстуры.

Environment выставляется ДО импорта app-модулей (conftest грузится первым).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Secrets/env для тестов (до кэширования Settings)
os.environ.setdefault("BOT_TOKEN", "123456:TESTBOTTOKEN")
os.environ.setdefault("APP_ENCRYPTION_KEY", "hsK6uExNifuBIn8mlcs3tmAxUkDk034D1BdfwnzwLhU=")
os.environ.setdefault("ADMIN_IDS", "[1]")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("PROVIDER_FX_RATES", '{"USD": 90.0}')

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.database.base import Base  # noqa: E402
from app.integrations.providers.mock import MockProvider  # noqa: E402
from app.integrations.providers.registry import reset_providers, set_provider  # noqa: E402
from app.payments.mock import MockPaymentProvider  # noqa: E402
from app.payments.registry import reset_payment_provider, set_payment_provider  # noqa: E402
from app.services.catalog import sync_catalog  # noqa: E402
from app.services.notifications import LogNotifier  # noqa: E402
from app.services.users import get_or_create_user  # noqa: E402


@pytest_asyncio.fixture
async def session():
    """SQLite (in-memory, один connection) сессия для сервисных тестов.

    Дополнительно регистрирует sessionmaker в глобальном модуле, чтобы
    get_sessionmaker() (используется worker'ами/webhook) указывал на тестовую БД —
    это нужно для тестов race conditions.
    """
    import app.database.session as session_module

    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessionmaker = async_sessionmaker(engine, expire_on_commit=False)

    session_module._engine = engine
    session_module._sessionmaker = sessionmaker

    async with sessionmaker() as s:
        yield s
    session_module._engine = None
    session_module._sessionmaker = None
    await engine.dispose()


@pytest_asyncio.fixture
async def provider():
    p = MockProvider()
    set_provider("mock", p)
    yield p
    reset_providers()


@pytest_asyncio.fixture
async def payment_provider():
    p = MockPaymentProvider()
    set_payment_provider(p)
    yield p
    reset_payment_provider()


@pytest_asyncio.fixture
async def seeded(session, provider):
    await sync_catalog(session, provider)
    await session.commit()
    return provider


@pytest_asyncio.fixture
async def user(session):
    u, _ = await get_or_create_user(
        session, telegram_id=111, username="tester", first_name="T", language_code="ru"
    )
    await session.commit()
    return u


@pytest_asyncio.fixture
async def referrer(session):
    u, _ = await get_or_create_user(
        session, telegram_id=222, username="referrer", language_code="ru"
    )
    await session.commit()
    return u


@pytest.fixture
def notifier():
    return LogNotifier()


@pytest.fixture
def settings_mock():
    from app.core.config import Settings

    return Settings(provider_name="mock", payment_provider="mock", app_env="test")
