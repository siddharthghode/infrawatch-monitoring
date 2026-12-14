"""Explicit, non-destructive database schema initialization entrypoint."""

import logging
import sys

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.connection import init_db

logger = logging.getLogger(__name__)


def main() -> int:
    """Create any missing tables/indexes without modifying existing data."""
    settings = get_settings()
    configure_logging(settings.log_level)
    try:
        init_db()
        logger.info("Database schema initialization completed safely.")
        return 0
    except SQLAlchemyError as exc:
        logger.error("Database initialization failed (%s).", exc.__class__.__name__)
        return 1


if __name__ == "__main__":
    sys.exit(main())
