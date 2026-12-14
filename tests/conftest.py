"""Pytest fixtures providing an isolated PostgreSQL test database."""

from collections.abc import Generator
import os
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

DEFAULT_TEST_DATABASE_URL = (
    "postgresql+psycopg://infrawatch:infrawatch_dev_pass@localhost:5432/infrawatch_test"
)
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)

parsed_db = urlparse(TEST_DATABASE_URL)
if "test" not in parsed_db.path.lower():
    raise RuntimeError(
        f"Refusing to run tests against non-test database '{parsed_db.path}'. "
        "Set TEST_DATABASE_URL to a dedicated test database."
    )

# Configure test environment before importing the application modules.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["APP_ENV"] = "test"
os.environ["LOG_LEVEL"] = "WARNING"

from app.core.config import get_settings  # noqa: E402
from app.database.connection import Base, get_db, get_engine, get_session_factory  # noqa: E402
from app.database.models import ShortenedURL  # noqa: E402, F401
from app.main import create_app  # noqa: E402

get_settings.cache_clear()
get_engine.cache_clear()
get_session_factory.cache_clear()

test_engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
TestingSessionLocal = sessionmaker(
    bind=test_engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    class_=Session,
)


@pytest.fixture(scope="session", autouse=True)
def setup_test_database() -> Generator[None, None, None]:
    """Create a fresh schema in the isolated test database for the test session."""
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    try:
        yield
    finally:
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


@pytest.fixture(autouse=True)
def clean_tables() -> Generator[None, None, None]:
    """Ensure every test starts with empty tables."""
    with test_engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE shortened_urls RESTART IDENTITY"))
    yield


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    """Provide a standalone SQLAlchemy session connected to the test database."""
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the isolated test database."""
    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
