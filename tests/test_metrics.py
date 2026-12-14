"""Tests for the Prometheus /metrics endpoint and label hygiene."""

from fastapi.testclient import TestClient


def test_metrics_endpoint_exposes_expected_prometheus_metrics(
    client: TestClient,
) -> None:
    """GET /metrics exposes HTTP and domain counters/histograms without sensitive labels."""
    secret_path = "https://example.com/private/token=supersecret123"
    create_resp = client.post("/api/v1/urls", json={"original_url": secret_path})
    assert create_resp.status_code == 201
    short_code = create_resp.json()["short_code"]

    redirect_resp = client.get(f"/{short_code}", follow_redirects=False)
    assert redirect_resp.status_code == 307

    missing_resp = client.get("/missing9", follow_redirects=False)
    assert missing_resp.status_code == 404

    health_resp = client.get("/health")
    assert health_resp.status_code == 200

    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    assert "text/plain" in metrics_resp.headers["content-type"]

    body = metrics_resp.text
    assert "http_requests_total" in body
    assert "http_request_duration_seconds" in body
    assert "urls_shortened_total" in body
    assert "url_redirects_total" in body

    # Verify route templates are used for endpoint labels and sensitive data is excluded.
    assert 'endpoint="/api/v1/urls"' in body
    assert 'endpoint="/{short_code}"' in body
    assert 'endpoint="/health"' in body
    assert short_code not in body
    assert "supersecret123" not in body
    assert secret_path not in body
