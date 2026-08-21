"""FastAPI application factory."""
from __future__ import annotations

from fastapi import FastAPI

from app.api.health import router as health_router
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.integrations.providers.registry import get_provider


def create_app() -> FastAPI:
    setup_logging()
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/api/docs" if settings.debug else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.provider = get_provider()

    app.include_router(health_router)

    from app.api.routes import router as api_router

    app.include_router(api_router)

    from app.api.admin import router as admin_router

    app.include_router(admin_router)

    @app.get("/")
    async def root() -> dict:
        return {"app": settings.app_name, "status": "running"}

    return app


app = create_app()
