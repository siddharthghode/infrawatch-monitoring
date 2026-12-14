"""Tests for URL shortening, validation, redirection, click counting, and pagination."""

from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import ShortenedURL


def test_create_short_url_success(client: TestClient, db_session: Session) -> None:
    """POST /api/v1/urls validates, persists, and returns a short code."""
    payload = {"original_url": "https://example.com/some/long/path"}
    response = client.post("/api/v1/urls", json=payload)

    assert response.status_code == 201
    data = response.json()
    assert data["original_url"] == "https://example.com/some/long/path"
    assert len(data["short_code"]) == 7
    assert data["short_url"] == f"/{data['short_code']}"

    record = db_session.scalar(
        select(ShortenedURL).where(ShortenedURL.short_code == data["short_code"])
    )
    assert record is not None
    assert record.original_url == "https://example.com/some/long/path"
    assert record.click_count == 0


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "not-a-valid-url",
        "ftp://example.com/resource",
        "javascript:alert(1)",
        "http://",
        f"https://example.com/{'a' * 2050}",
    ],
)
def test_create_short_url_invalid_input(client: TestClient, bad_url: str) -> None:
    """POST /api/v1/urls rejects malformed, non-HTTP, or oversized URLs."""
    response = client.post("/api/v1/urls", json={"original_url": bad_url})
    assert response.status_code == 422


def test_redirect_and_click_counter_increment(
    client: TestClient,
    db_session: Session,
) -> None:
    """GET /{short_code} redirects to original URL and atomically increments clicks."""
    create_resp = client.post(
        "/api/v1/urls",
        json={"original_url": "https://docs.python.org/3/library/"},
    )
    short_code = create_resp.json()["short_code"]

    for expected_clicks in (1, 2, 3):
        redirect_resp = client.get(f"/{short_code}", follow_redirects=False)
        assert redirect_resp.status_code == 307
        assert redirect_resp.headers["location"] == "https://docs.python.org/3/library/"

        db_session.expire_all()
        record = db_session.scalar(
            select(ShortenedURL).where(ShortenedURL.short_code == short_code)
        )
        assert record is not None
        assert record.click_count == expected_clicks


def test_redirect_unknown_short_code_returns_404(client: TestClient) -> None:
    """GET /{short_code} returns HTTP 404 when the short code does not exist."""
    response = client.get("/noSuch9", follow_redirects=False)
    assert response.status_code == 404
    assert response.json()["detail"] == "Short URL not found."


def test_list_urls_and_pagination(client: TestClient) -> None:
    """GET /api/v1/urls returns paginated records with click counts."""
    created_codes: list[str] = []
    for idx in range(5):
        resp = client.post(
            "/api/v1/urls",
            json={"original_url": f"https://example.com/item/{idx}"},
        )
        assert resp.status_code == 201
        created_codes.append(resp.json()["short_code"])

    # Increment click count on one entry to confirm it is reflected in listing.
    client.get(f"/{created_codes[0]}", follow_redirects=False)
    client.get(f"/{created_codes[0]}", follow_redirects=False)

    page_1 = client.get("/api/v1/urls?limit=2&offset=0")
    assert page_1.status_code == 200
    body_1 = page_1.json()
    assert body_1["total"] == 5
    assert body_1["limit"] == 2
    assert body_1["offset"] == 0
    assert len(body_1["items"]) == 2

    page_2 = client.get("/api/v1/urls?limit=2&offset=2")
    assert page_2.status_code == 200
    body_2 = page_2.json()
    assert body_2["total"] == 5
    assert len(body_2["items"]) == 2

    page_3 = client.get("/api/v1/urls?limit=2&offset=4")
    assert page_3.status_code == 200
    body_3 = page_3.json()
    assert body_3["total"] == 5
    assert len(body_3["items"]) == 1

    all_items = body_1["items"] + body_2["items"] + body_3["items"]
    assert len({item["short_code"] for item in all_items}) == 5
    clicks_by_code = {item["short_code"]: item["click_count"] for item in all_items}
    assert clicks_by_code[created_codes[0]] == 2
    assert clicks_by_code[created_codes[1]] == 0


def test_duplicate_short_code_collision_retries_and_succeeds(
    client: TestClient,
) -> None:
    """Service recovers safely when generated short code collides with existing row."""
    with patch(
        "app.services.url_service.generate_short_code",
        return_value="dup1234",
    ):
        first = client.post(
            "/api/v1/urls",
            json={"original_url": "https://example.com/first"},
        )
        assert first.status_code == 201

    with patch(
        "app.services.url_service.generate_short_code",
        side_effect=["dup1234", "uniq567"],
    ):
        second = client.post(
            "/api/v1/urls",
            json={"original_url": "https://example.com/second"},
        )
        assert second.status_code == 201
        assert second.json()["short_code"] == "uniq567"


def test_duplicate_short_code_exhaustion_returns_503(client: TestClient) -> None:
    """Service returns 503 cleanly if all short-code collision retries fail."""
    with patch(
        "app.services.url_service.generate_short_code",
        return_value="same999",
    ):
        first = client.post(
            "/api/v1/urls",
            json={"original_url": "https://example.com/one"},
        )
        assert first.status_code == 201

        second = client.post(
            "/api/v1/urls",
            json={"original_url": "https://example.com/two"},
        )
        assert second.status_code == 503
