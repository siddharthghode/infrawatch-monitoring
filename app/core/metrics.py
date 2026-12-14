"""Prometheus metrics definitions and helpers."""

from fastapi import Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

# HTTP request metrics: endpoint labels use route templates (never raw paths/codes)
# to prevent sensitive data leakage and unbounded label cardinality.
HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total number of HTTP requests handled by the application.",
    labelnames=("method", "endpoint", "status"),
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds.",
    labelnames=("method", "endpoint"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

# Domain-specific URL shortener metrics (no URL or short-code labels).
URLS_SHORTENED_TOTAL = Counter(
    "urls_shortened_total",
    "Total number of URL shortening operations completed.",
)

URL_REDIRECTS_TOTAL = Counter(
    "url_redirects_total",
    "Total number of URL redirect lookup operations.",
    labelnames=("status",),
)


def get_route_template(request: Request) -> str:
    """Return the matched FastAPI/Starlette route template or 'unmatched'."""
    route = request.scope.get("route")
    if route is not None and hasattr(route, "path"):
        return str(route.path)
    return "unmatched"


def render_metrics_response() -> Response:
    """Serialize Prometheus metrics in the standard exposition format."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
