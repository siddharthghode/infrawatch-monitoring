"""FastAPI REST endpoints for InfraWatch URL Shortener."""

import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.metrics import (
    URL_REDIRECTS_TOTAL,
    URLS_SHORTENED_TOTAL,
    render_metrics_response,
)
from app.database.connection import check_db_connection, get_db
from app.schemas.url import (
    HealthResponse,
    URLCreateRequest,
    URLCreateResponse,
    URLListItem,
    URLListResponse,
)
from app.services.url_service import (
    ShortCodeGenerationError,
    create_shortened_url,
    list_shortened_urls,
    resolve_and_increment_url,
)

logger = logging.getLogger(__name__)

router = APIRouter()
INDEX_HTML_PATH = Path(__file__).resolve().parent.parent / "static" / "index.html"


@router.get(
    "/",
    include_in_schema=False,
)
def home_ui() -> FileResponse:
    """Serve the InfraWatch URL shortener web UI."""
    return FileResponse(INDEX_HTML_PATH, media_type="text/html")


@router.get(
    "/favicon.ico",
    include_in_schema=False,
)
def favicon() -> Response:
    """Return 204 so browser favicon requests do not trigger short-code lookups."""
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/health",
    response_model=HealthResponse,
    tags=["Monitoring"],
    summary="Check application and PostgreSQL health",
)
def health_check(db: Session = Depends(get_db)) -> Response:
    """Return service health and PostgreSQL connectivity status."""
    if check_db_connection(db):
        payload = HealthResponse(status="healthy", database="connected")
        return JSONResponse(status_code=status.HTTP_200_OK, content=payload.model_dump())

    payload = HealthResponse(status="unhealthy", database="disconnected")
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content=payload.model_dump(),
    )


@router.get(
    "/metrics",
    tags=["Monitoring"],
    summary="Expose Prometheus metrics",
)
def metrics() -> Response:
    """Return Prometheus metrics in text exposition format."""
    return render_metrics_response()


@router.post(
    "/api/v1/urls",
    response_model=URLCreateResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["URLs"],
    summary="Shorten a long URL",
)
def create_url(
    payload: URLCreateRequest,
    db: Session = Depends(get_db),
) -> URLCreateResponse:
    """Validate a URL, generate a unique short code, and persist it."""
    settings = get_settings()
    try:
        record = create_shortened_url(
            db=db,
            original_url=str(payload.original_url),
            code_length=settings.short_code_length,
            max_attempts=settings.max_code_generation_attempts,
        )
    except ShortCodeGenerationError as exc:
        logger.error("Short code generation exhausted: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to generate a unique short code. Please try again.",
        ) from exc
    except SQLAlchemyError as exc:
        logger.error("Database error while creating short URL: %s", exc.__class__.__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        ) from exc

    URLS_SHORTENED_TOTAL.inc()
    return URLCreateResponse(
        short_code=record.short_code,
        short_url=f"/{record.short_code}",
        original_url=record.original_url,
    )


@router.get(
    "/api/v1/urls",
    response_model=URLListResponse,
    tags=["URLs"],
    summary="List shortened URLs with pagination",
)
def list_urls(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> URLListResponse:
    """Return paginated shortened URL records and their click counts."""
    try:
        records, total = list_shortened_urls(db=db, limit=limit, offset=offset)
    except SQLAlchemyError as exc:
        logger.error("Database error while listing short URLs: %s", exc.__class__.__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        ) from exc

    items = [
        URLListItem(
            id=record.id,
            short_code=record.short_code,
            short_url=f"/{record.short_code}",
            original_url=record.original_url,
            click_count=record.click_count,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
        for record in records
    ]
    return URLListResponse(items=items, total=total, limit=limit, offset=offset)


# Registered after static routes (/health, /metrics, /api/v1/urls) so root-level
# monitoring endpoints are never shadowed by the short-code path parameter.
@router.get(
    "/{short_code}",
    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    tags=["URLs"],
    summary="Redirect to the original URL",
)
def redirect_to_url(
    short_code: str,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Resolve short_code, atomically increment click count, and redirect."""
    try:
        original_url = resolve_and_increment_url(db=db, short_code=short_code)
    except SQLAlchemyError as exc:
        logger.error("Database error while resolving short URL: %s", exc.__class__.__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        ) from exc

    if original_url is None:
        URL_REDIRECTS_TOTAL.labels(status="not_found").inc()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Short URL not found.",
        )

    URL_REDIRECTS_TOTAL.labels(status="found").inc()
    return RedirectResponse(
        url=original_url,
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    )
