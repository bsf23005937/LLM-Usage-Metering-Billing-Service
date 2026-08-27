from __future__ import annotations

from fastapi import FastAPI

from app.core.config import get_settings
from app.features.billing.router import router as billing_router
from app.features.billing.webhooks import router as stripe_webhook_router
from app.features.jobs.worker import router as jobs_router
from app.features.metering.router import router as metering_router


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name)

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(metering_router)
    app.include_router(billing_router)
    app.include_router(stripe_webhook_router)
    app.include_router(jobs_router)
    return app


app = create_app()
