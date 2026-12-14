"""FastAPI application entrypoint and lifecycle management for InfraWatch."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
import logging
import time

from fastapi import FastAPI, Request, Response
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes import router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.metrics import (
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
    get_route_template,
)
from app.database.connection import get_engine, init_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    """Validate configuration, initialize database schema, and clean up on exit."""
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info(
        "Starting %s (env=%s)",
        settings.app_name,
        settings.app_env,
    )

    try:
        init_db()
        logger.info("Database schema verified.")
    except SQLAlchemyError as exc:
        logger.error(
            "Database initialization deferred; database unavailable at startup (%s).",
            exc.__class__.__name__,
        )

    try:
        yield
    finally:
        get_engine().dispose()
        logger.info("Database engine disposed; %s shutdown complete.", settings.app_name)


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    application = FastAPI(
        title="InfraWatch URL Shortener",
        description="Lightweight URL Shortener REST API with PostgreSQL and Prometheus metrics.",
        version="1.0.0",
        lifespan=lifespan,
    )

    @application.middleware("http")
    async def track_http_metrics(request: Request, call_next) -> Response:
        start_time = time.perf_counter()
        status_code = "500"
        try:
            response = await call_next(request)
            status_code = str(response.status_code)
            return response
        finally:
            duration = time.perf_counter() - start_time
            endpoint = get_route_template(request)
            HTTP_REQUESTS_TOTAL.labels(
                method=request.method,
                endpoint=endpoint,
                status=status_code,
            ).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(
                method=request.method,
                endpoint=endpoint,
            ).observe(duration)

    application.include_router(router)
    return application


app = create_app()
