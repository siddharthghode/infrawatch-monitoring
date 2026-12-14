"""Structured logging setup for InfraWatch."""

import logging
import sys


def configure_logging(log_level: str = "INFO") -> None:
    """Configure root and application logging with a consistent format."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
        stream=sys.stdout,
        force=True,
    )
    # Reduce noise from third-party libraries while preserving warnings/errors.
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
