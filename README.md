# InfraWatch – URL Shortener Monitoring Application (Phase 1)

**InfraWatch** is a lightweight, production-minded URL Shortener REST API built with **FastAPI**, **SQLAlchemy 2.x**, **PostgreSQL**, and **Prometheus** instrumentation.

This repository currently implements **Phase 1** of the **InfraWatch: Automated AWS Deployment and Monitoring Platform** project: the core application service, relational persistence, health checks, Prometheus metrics, and automated test suite.

---

## Architecture

InfraWatch follows a clean, layered architecture designed for testability and future containerization/observability integration:

```
HTTP Client / Prometheus
        │
        ▼
FastAPI Application (app/main.py)
  ├── HTTP Metrics Middleware (request count & latency by route template)
  └── API Router (app/api/routes.py)
        ├── GET  /health        ──▶ DB connectivity probe (SELECT 1)
        ├── GET  /metrics       ──▶ Prometheus exposition endpoint
        ├── POST /api/v1/urls   ──▶ URL validation + short-code creation
        ├── GET  /api/v1/urls   ──▶ Paginated URL listing & click counts
        └── GET  /{short_code}  ──▶ Atomic click increment + HTTP 307 redirect
              │
              ▼
      Service Layer (app/services/url_service.py)
              │
              ▼
      SQLAlchemy 2.x ORM & Session Pool (app/database/)
              │
              ▼
      PostgreSQL (shortened_urls table)
```

### Key Design Decisions
- **Atomic Click Counter Updates:** Redirect lookups execute a single `UPDATE ... SET click_count = click_count + 1 ... RETURNING original_url` statement in PostgreSQL, avoiding race conditions under concurrent requests.
- **Collision-Safe Short Codes:** Cryptographically random alphanumeric codes (`secrets.choice`) are inserted inside a retry loop handling `IntegrityError` on the unique `short_code` constraint.
- **Low-Cardinality Metrics:** HTTP metric `endpoint` labels use FastAPI route templates (e.g., `/{short_code}`) instead of raw paths, ensuring short codes and full URLs are never exposed as Prometheus labels.
- **Fail-Fast Configuration:** Startup validates environment variables via `pydantic-settings` without hardcoded database secrets.

---

## Features

- Shorten HTTP/HTTPS URLs into unique alphanumeric short codes (`POST /api/v1/urls`).
- Redirect short codes to original URLs via HTTP `307` with atomic click tracking (`GET /{short_code}`).
- Paginated listing of shortened URLs and click counts (`GET /api/v1/urls`).
- PostgreSQL-backed health endpoint returning `200` when connected and `503` when unavailable (`GET /health`).
- Prometheus metrics endpoint tracking HTTP traffic, latency histograms, URL creations, and redirects (`GET /metrics`).
- Isolated PostgreSQL test suite using `pytest` and `httpx`.

---

## Technology Stack

- **Language:** Python 3.12+
- **Web Framework:** FastAPI & Uvicorn
- **Database:** PostgreSQL
- **ORM & Driver:** SQLAlchemy 2.x & psycopg 3 (`psycopg[binary]`)
- **Configuration & Validation:** Pydantic v2, Pydantic Settings, `python-dotenv`
- **Monitoring:** Prometheus Python Client (`prometheus-client`)
- **Testing:** `pytest` & `httpx`

---

## Repository Structure

```text
infrawatch-monitoring/
├── app/
│   ├── __init__.py
│   ├── main.py                  # FastAPI factory, lifespan, HTTP metrics middleware
│   ├── api/
│   │   ├── __init__.py
│   │   └── routes.py            # REST, redirect, /health, and /metrics routes
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py            # Pydantic Settings configuration & validation
│   │   ├── logging.py           # Structured logging configuration
│   │   └── metrics.py           # Prometheus counters, histograms, label helpers
│   ├── database/
│   │   ├── __init__.py
│   │   ├── connection.py        # SQLAlchemy 2.x engine, sessions, health probe
│   │   └── models.py            # ShortenedURL ORM model & constraints
│   ├── schemas/
│   │   ├── __init__.py
│   │   └── url.py               # Request/response Pydantic models
│   └── services/
│       ├── __init__.py
│       └── url_service.py       # Short code generation, retries, atomic updates
├── tests/
│   ├── __init__.py
│   ├── conftest.py              # Isolated PostgreSQL test fixtures
│   ├── test_health.py           # Startup, config validation, /health & DB failure tests
│   ├── test_metrics.py          # Prometheus /metrics & label hygiene tests
│   └── test_urls.py             # Creation, validation, redirect, clicks, pagination tests
├── .env.example
├── .gitignore
├── pytest.ini
├── requirements.txt
└── README.md
```

---

## Prerequisites

- Python **3.12+**
- PostgreSQL **14+**
- `git` and `pip` / `venv`

---

## Local Setup

### Ubuntu / Debian

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip postgresql postgresql-contrib
sudo systemctl enable --now postgresql
```

### Arch Linux

```bash
sudo pacman -Syu --needed python python-virtualenv postgresql
# Initialize PostgreSQL cluster if not already initialized:
sudo -iu postgres initdb -D /var/lib/postgres/data
sudo systemctl enable --now postgresql
```

### Clone and Install Python Dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

---

## PostgreSQL Database Setup

Create the application role, development database, and isolated test database:

```bash
sudo -iu postgres psql <<'SQL'
CREATE ROLE infrawatch WITH LOGIN PASSWORD 'change_this_password';
CREATE DATABASE infrawatch OWNER infrawatch;
CREATE DATABASE infrawatch_test OWNER infrawatch;
SQL
```

---

## Environment Configuration

Copy `.env.example` to `.env` and set your PostgreSQL credentials (never commit `.env`):

```bash
cp .env.example .env
```

Example `.env`:

```env
DATABASE_URL=postgresql+psycopg://infrawatch:change_this_password@localhost:5432/infrawatch
APP_NAME=InfraWatch
APP_ENV=development
BASE_URL=http://localhost:8000
LOG_LEVEL=INFO
SHORT_CODE_LENGTH=7
```

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `DATABASE_URL` | Yes | — | PostgreSQL SQLAlchemy URI (`postgresql+psycopg://...`) |
| `APP_NAME` | No | `InfraWatch` | Application display name |
| `APP_ENV` | No | `development` | One of `development`, `test`, `staging`, `production` |
| `BASE_URL` | No | `http://localhost:8000` | Public base URL of the service |
| `LOG_LEVEL` | No | `INFO` | Logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) |
| `SHORT_CODE_LENGTH` | No | `7` | Length of generated short codes (`4`–`16`) |

---

## Running the Application

Start the development server with Uvicorn:

```bash
source .venv/bin/activate
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Interactive OpenAPI documentation is available at:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

---

## API Endpoints

### `POST /api/v1/urls`
Create a shortened URL.

- **Request Body:**
  ```json
  {
    "original_url": "https://example.com/some/long/path"
  }
  ```
- **Response (`201 Created`):**
  ```json
  {
    "short_code": "aB12xY9",
    "short_url": "/aB12xY9",
    "original_url": "https://example.com/some/long/path"
  }
  ```
- **Error Responses:** `422 Unprocessable Entity` (invalid URL), `503 Service Unavailable` (DB unavailable or code retry exhaustion).

### `GET /{short_code}`
Redirect to the original URL and atomically increment `click_count`.

- **Response:** `307 Temporary Redirect` with `Location` header.
- **Error Responses:** `404 Not Found` for unknown codes, `503 Service Unavailable` if DB fails.

### `GET /api/v1/urls`
List shortened URLs with pagination and click counts.

- **Query Parameters:** `limit` (`1`–`100`, default `20`), `offset` (`>= 0`, default `0`).
- **Response (`200 OK`):**
  ```json
  {
    "items": [
      {
        "id": 1,
        "short_code": "aB12xY9",
        "short_url": "/aB12xY9",
        "original_url": "https://example.com/some/long/path",
        "click_count": 3,
        "created_at": "2026-12-14T09:00:00Z",
        "updated_at": "2026-12-14T09:05:00Z"
      }
    ],
    "total": 1,
    "limit": 20,
    "offset": 0
  }
  ```

### `GET /health`
Check application and PostgreSQL connectivity.

- **Response (`200 OK`):** `{"status": "healthy", "database": "connected"}`
- **Response (`503 Service Unavailable`):** `{"status": "unhealthy", "database": "disconnected"}`

### `GET /metrics`
Expose Prometheus metrics (`text/plain; version=0.0.4`).

---

## Example `curl` Requests

```bash
# 1. Check application and database health
curl -i http://localhost:8000/health

# 2. Create a shortened URL
curl -s -X POST http://localhost:8000/api/v1/urls \
  -H "Content-Type: application/json" \
  -d '{"original_url": "https://example.com/some/long/path"}' | jq

# 3. Follow redirect (replace aB12xY9 with returned short_code)
curl -i http://localhost:8000/aB12xY9

# 4. List shortened URLs (paginated)
curl -s "http://localhost:8000/api/v1/urls?limit=10&offset=0" | jq

# 5. Scrape Prometheus metrics
curl -s http://localhost:8000/metrics
```

---

## Running Tests

Tests run against an isolated PostgreSQL test database (`infrawatch_test` by default; configurable via `TEST_DATABASE_URL`, whose database name must include `test`).

```bash
source .venv/bin/activate
export TEST_DATABASE_URL="postgresql+psycopg://infrawatch:change_this_password@localhost:5432/infrawatch_test"
pytest
```

---

## Prometheus Metrics

| Metric Name | Type | Labels | Description |
| --- | --- | --- | --- |
| `http_requests_total` | Counter | `method`, `endpoint`, `status` | Total HTTP requests grouped by method, route template, and status code |
| `http_request_duration_seconds` | Histogram | `method`, `endpoint` | HTTP request latency distribution in seconds |
| `urls_shortened_total` | Counter | — | Total number of URLs successfully shortened |
| `url_redirects_total` | Counter | `status` | Total redirect lookups (`found` or `not_found`) |

> Full URLs and short codes are never used as metric labels.

---

## Future DevOps Roadmap

Phase 1 delivers the core FastAPI + PostgreSQL application and instrumentation. Subsequent phases will introduce:

- **Phase 2 – Containerization:** Docker & Docker Compose definitions for the API, PostgreSQL, Prometheus, and Grafana.
- **Phase 3 – Infrastructure as Code:** Terraform modules to provision AWS EC2, networking, and security groups.
- **Phase 4 – Configuration Management:** Ansible playbooks for automated EC2 server provisioning and service setup.
- **Phase 5 – CI/CD & Dashboards:** Jenkins pipeline automation and Grafana dashboards visualizing InfraWatch Prometheus metrics.
