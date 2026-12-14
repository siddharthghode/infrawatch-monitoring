"""Tests for application startup, configuration validation, and /health."""

from collections.abc import Generator

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.database.connection import get_db
from app.main import create_app


class _FailingSession:
    """Stub SQLAlchemy session simulating a PostgreSQL outage."""

    def add(self, *_args, **_kwargs):
        pass

    def execute(self, *_args, **_kwargs):
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    def scalar(self, *_args, **_kwargs):
        raise OperationalError("SELECT count", {}, Exception("connection refused"))

    def scalars(self, *_args, **_kwargs):
        raise OperationalError("SELECT rows", {}, Exception("connection refused"))

    def commit(self):
        raise OperationalError("COMMIT", {}, Exception("connection refused"))

    def rollback(self):
        pass

    def close(self):
        pass


def test_application_startup_and_lifespan(client: TestClient) -> None:
    """Application starts up cleanly and exposes OpenAPI metadata."""
    response = client.get("/openapi.json")
    assert response.status_code == 200
    assert response.json()["info"]["title"] == "InfraWatch URL Shortener"


def test_settings_validation_rejects_invalid_database_url() -> None:
    """Configuration validation rejects missing or non-PostgreSQL DATABASE_URL."""
    with pytest.raises(ValidationError):
        Settings(database_url="", _env_file=None)

    with pytest.raises(ValidationError):
        Settings(database_url="sqlite:///./local.db", _env_file=None)


def test_health_endpoint_returns_healthy_when_db_connected(client: TestClient) -> None:
    """GET /health returns 200 and connected database status."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "database": "connected",
    }


def test_health_endpoint_returns_503_when_db_unavailable() -> None:
    """GET /health returns 503 when PostgreSQL connectivity fails."""
    app = create_app()

    def override_failing_db() -> Generator[_FailingSession, None, None]:
        yield _FailingSession()

    app.dependency_overrides[get_db] = override_failing_db
    with TestClient(app) as failing_client:
        response = failing_client.get("/health")
    app.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {
        "status": "unhealthy",
        "database": "disconnected",
    }


def test_url_endpoints_return_503_on_database_failure() -> None:
    """URL endpoints fail gracefully with HTTP 503 when PostgreSQL is unavailable."""
    app = create_app()

    def override_failing_db() -> Generator[_FailingSession, None, None]:
        yield _FailingSession()

    app.dependency_overrides[get_db] = override_failing_db
    with TestClient(app) as failing_client:
        create_resp = failing_client.post(
            "/api/v1/urls",
            json={"original_url": "https://example.com/outage"},
        )
        list_resp = failing_client.get("/api/v1/urls")
        redirect_resp = failing_client.get("/abc1234", follow_redirects=False)
    app.dependency_overrides.clear()

    assert create_resp.status_code == 503
    assert list_resp.status_code == 503
    assert redirect_resp.status_code == 503
    # Ensure no sensitive credentials or raw driver tracebacks leak.
    assert "infrawatch_dev_pass" not in create_resp.text
    assert "psycopg" not in create_resp.text.lower()
