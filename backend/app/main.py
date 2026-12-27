"""FastAPI application entrypoint.

Execution flow:
1. Load environment configuration via cached `get_settings()`.
2. Seed the initial Admin account during lifespan startup when the DB has zero users.
3. Configure CORS middleware and global `IntegrityError` -> HTTP 409 Conflict handler.
4. Mount health, auth, dashboard, containers, agents, review queue, alerts, and system routers.
"""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError

from app.config import get_settings
from app.database import Base, create_session_factory, get_engine
from app.logging_config import configure_logging
from app.middleware import RequestContextAndRateLimitMiddleware
from app.routers import (
    agents,
    alerts,
    auth,
    containers,
    cron,
    dashboard,
    health,
    inbound,
    outbound,
    review_queue,
    system,
)
from app.services.auth import ensure_seed_admin_user
from app.services.demo_seed import seed_demo_dataset_if_empty

logger = logging.getLogger(__name__)


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize ephemeral SQLite schema on Vercel and seed admin (+ demo data if enabled)."""
    settings = get_settings()
    try:
        engine = get_engine()
        if settings.database_url.startswith("sqlite") and os.getenv("VERCEL"):
            Base.metadata.create_all(engine)
        session_factory = create_session_factory(engine)
        with session_factory() as session:
            ensure_seed_admin_user(session, settings)
            if settings.seed_demo_data:
                seed_demo_dataset_if_empty(session, settings)
    except OperationalError:
        # WHY: Skip seeding gracefully during tests/startup before migrations are applied.
        logger.debug("Skipping initial admin seed (database not ready)")
    yield


def _handle_integrity_error(_request: Request, exc: IntegrityError) -> JSONResponse:
    """Return a consistent 409 Conflict JSON body for unique/FK constraint violations."""
    logger.warning("Database integrity error", extra={"error": str(exc.orig)})
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={"detail": "A record with the same unique identifier already exists."},
    )


def create_app(*, rate_limit_per_minute: int | None = None) -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    settings = get_settings()
    configure_logging(settings.log_level, json_format=settings.log_json)
    app = FastAPI(
        title="Shipment Status Automation System",
        version="1.0.0",
        debug=settings.debug,
        lifespan=_lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(
        RequestContextAndRateLimitMiddleware,
        max_requests_per_minute=(
            rate_limit_per_minute
            if rate_limit_per_minute is not None
            else settings.api_rate_limit_per_minute
        ),
    )
    app.add_exception_handler(IntegrityError, _handle_integrity_error)  # type: ignore[arg-type]
    for router in (
        health.router,
        auth.router,
        dashboard.router,
        containers.router,
        agents.router,
        outbound.router,
        inbound.router,
        review_queue.router,
        alerts.router,
        system.router,
        cron.router,
    ):
        app.include_router(router)
    return app


app = create_app()
