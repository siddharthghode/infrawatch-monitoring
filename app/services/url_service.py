"""Business logic for creating, resolving, and listing shortened URLs."""

import logging
import secrets
import string

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import ShortenedURL

logger = logging.getLogger(__name__)

CODE_ALPHABET = string.ascii_letters + string.digits
RESERVED_CODES = frozenset(
    {"health", "metrics", "docs", "redoc", "openapi.json", "api", "favicon.ico"}
)


class ShortCodeGenerationError(Exception):
    """Raised when a unique short code cannot be generated after max retries."""


def generate_short_code(length: int = 7) -> str:
    """Generate a cryptographically random alphanumeric short code."""
    while True:
        candidate = "".join(secrets.choice(CODE_ALPHABET) for _ in range(length))
        if candidate.lower() not in RESERVED_CODES:
            return candidate


def create_shortened_url(
    db: Session,
    original_url: str,
    code_length: int = 7,
    max_attempts: int = 5,
) -> ShortenedURL:
    """Persist a new shortened URL, retrying safely on short-code collisions."""
    for attempt in range(1, max_attempts + 1):
        short_code = generate_short_code(length=code_length)
        record = ShortenedURL(
            original_url=original_url,
            short_code=short_code,
        )
        db.add(record)
        try:
            db.commit()
            db.refresh(record)
            logger.info("Created shortened URL record id=%s", record.id)
            return record
        except IntegrityError:
            db.rollback()
            logger.warning(
                "Short code collision on attempt %d/%d; retrying.",
                attempt,
                max_attempts,
            )

    raise ShortCodeGenerationError(
        f"Failed to generate a unique short code after {max_attempts} attempts."
    )


def resolve_and_increment_url(db: Session, short_code: str) -> str | None:
    """Atomically increment click_count for short_code and return original_url."""
    stmt = (
        update(ShortenedURL)
        .where(ShortenedURL.short_code == short_code)
        .values(
            click_count=ShortenedURL.click_count + 1,
            updated_at=func.now(),
        )
        .returning(ShortenedURL.original_url)
    )
    original_url = db.execute(stmt).scalar_one_or_none()
    if original_url is None:
        db.rollback()
        return None
    db.commit()
    return original_url


def list_shortened_urls(
    db: Session,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[ShortenedURL], int]:
    """Return a paginated list of shortened URLs ordered newest first and total count."""
    total = db.scalar(select(func.count()).select_from(ShortenedURL)) or 0
    stmt = (
        select(ShortenedURL)
        .order_by(ShortenedURL.created_at.desc(), ShortenedURL.id.desc())
        .offset(offset)
        .limit(limit)
    )
    items = list(db.scalars(stmt).all())
    return items, total
