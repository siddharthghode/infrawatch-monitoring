"""Tests for the web UI and favicon routes."""

from fastapi.testclient import TestClient


def test_root_serves_web_ui(client: TestClient) -> None:
    """GET / returns the HTML URL shortener web interface."""
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "InfraWatch" in response.text
    assert "/api/v1/urls" in response.text


def test_favicon_returns_204_without_redirect_lookup(client: TestClient) -> None:
    """GET /favicon.ico returns 204 instead of hitting /{short_code}."""
    response = client.get("/favicon.ico", follow_redirects=False)
    assert response.status_code == 204
