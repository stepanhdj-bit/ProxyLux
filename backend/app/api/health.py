"""Health / readiness checks."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import get_settings
from app.database.redis import get_redis
from app.database.session import get_engine

router = APIRouter()


@router.get("/health")
async def health() -> dict:
    return {"status": "ok", "app": get_settings().app_name}


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    checks: dict[str, str] = {}

    # PostgreSQL
    try:
        async with get_engine().connect() as conn:
            await asyncio.wait_for(conn.execute(text("SELECT 1")), timeout=5)
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["database"] = f"error: {type(exc).__name__}"

    # Redis
    try:
        await asyncio.wait_for(get_redis().ping(), timeout=3)
        checks["redis"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["redis"] = f"error: {type(exc).__name__}"

    # Поставщик (баланс)
    settings = get_settings()
    provider = request.app.state.provider
    try:
        if settings.provider_name == "proxymania" and not settings.proxymania_api_key:
            checks["provider"] = "skipped (no API key)"
        else:
            await asyncio.wait_for(provider.get_balance(), timeout=10)
            checks["provider"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["provider"] = f"error: {type(exc).__name__}"

    critical = checks.get("database") != "ok" or checks.get("redis") != "ok"
    status_code = 503 if critical else 200
    return JSONResponse(status_code=status_code, content={"status": "ok" if not critical else "degraded", "checks": checks})
