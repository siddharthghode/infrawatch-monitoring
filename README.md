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

- **Phase 1 (Completed):** Core FastAPI URL Shortener, PostgreSQL persistence, Prometheus metrics, and `pytest` suite.
- **Phase 2 (Completed):** AWS infrastructure provisioning with Terraform (VPC, subnet, IGW, security group, EC2, IAM).
- **Phase 3:** Ansible server configuration and Docker/Docker Compose deployment.
- **Phase 4:** Jenkins CI/CD automation.
- **Phase 5:** Prometheus scraping & Grafana monitoring dashboards.

---

# Phase 2: AWS Infrastructure Provisioning with Terraform

Phase 2 provisions the AWS infrastructure that will host InfraWatch in subsequent phases.

## 1. Phase 2 Architecture Overview

```text
Internet
   │
   ▼
AWS Internet Gateway (infrawatch-dev-igw)
   │
   ▼
Custom VPC (10.0.0.0/16) ── Public Route Table (0.0.0.0/0 -> IGW)
   │
   ▼
Public Subnet (10.0.1.0/24, Auto-assign Public IP)
   │
   ▼
Security Group (SSH:22 -> allowed_ssh_cidr, HTTP:80, HTTPS:443, API:8000 restricted)
   │
   ▼
Ubuntu 24.04 LTS EC2 Instance (t3.small, 20 GB encrypted gp3 EBS, IMDSv2 required)
   ├── IAM Instance Profile (least-privilege S3 policy only when s3_bucket_name is set)
   └── Optional Elastic IP (disabled by default to control costs)
```

## 2. AWS Prerequisites

- An active AWS account with permissions to create VPC, EC2, EBS, and IAM resources.
- Avoid using the AWS root user for daily provisioning; use an IAM user or SSO role with appropriate privileges.

## 3. Terraform Installation

Install Terraform **v1.5.0+** using the official HashiCorp documentation:
- Official guide: <https://developer.hashicorp.com/terraform/install>
- **Arch Linux:** `sudo pacman -S terraform`
- **Ubuntu / Debian:** Add the HashiCorp APT repository per the official guide and run `sudo apt install terraform`.

Verify installation:
```bash
terraform version
```

## 4. AWS CLI Configuration

Install AWS CLI v2 (<https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html>) and configure credentials locally (never commit credentials into the repository):

```bash
aws configure
# Enter:
#   AWS Access Key ID
#   AWS Secret Access Key
#   Default region name: ap-south-1
#   Default output format: json

aws sts get-caller-identity
```

## 5. EC2 Key Pair Requirements

You must create (or already have) an EC2 Key Pair in your target AWS region (`ap-south-1` by default) **before** running `terraform apply`. Terraform references the key pair name (`key_name`) and does not generate or store private keys.

- Create via AWS Console (**EC2 → Key Pairs → Create key pair**, `.pem` format) or AWS CLI:
  ```bash
  aws ec2 create-key-pair \
    --key-name infrawatch-dev-key \
    --region ap-south-1 \
    --query 'KeyMaterial' \
    --output text > ~/.ssh/infrawatch-dev-key.pem
  chmod 400 ~/.ssh/infrawatch-dev-key.pem
  ```

## 6. Configure `terraform.tfvars`

Create a local `terraform/terraform.tfvars` file from the example template (`terraform.tfvars` is gitignored):

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
```

Find your current public IPv4 address:
```bash
curl -s https://checkip.amazonaws.com
```

Update `terraform/terraform.tfvars` with your key pair name and `<YOUR_IP>/32` for `allowed_ssh_cidr` (`0.0.0.0/0` is rejected by validation).

## 7. Initialize Terraform (`terraform init`)

```bash
cd terraform
terraform init
```

## 8. Check Formatting (`terraform fmt -check`)

```bash
terraform fmt -check -recursive
```

## 9. Validate Configuration (`terraform validate`)

```bash
terraform validate
```

## 10. Preview Changes (`terraform plan`)

```bash
terraform plan
```

Review the planned resources carefully before applying.

## 11. Provision Infrastructure (`terraform apply`)

```bash
terraform apply
```

Type `yes` when prompted after inspecting the execution plan.

## 12. Inspect Outputs (`terraform output`)

```bash
terraform output
# Retrieve raw values (useful for scripts / Ansible in Phase 3):
terraform output -raw ec2_public_ip
terraform output -raw ssh_connection_command
```

## 13. How to SSH into the EC2 Instance

1. Ensure your private key permissions are restricted (`chmod 400 ~/.ssh/<your-key>.pem`).
2. Ensure your current public IP matches `allowed_ssh_cidr` in `terraform.tfvars` (if your home IP changes, update `allowed_ssh_cidr` and re-run `terraform apply`).
3. Connect using the `ubuntu` user (Ubuntu 24.04 AMI default) and the public IP from `terraform output`:
   ```bash
   ssh -i ~/.ssh/<your-key>.pem ubuntu@$(terraform output -raw ec2_public_ip)
   ```
   Or copy the command directly from `terraform output -raw ssh_connection_command`.

## 14. Destroy Infrastructure (`terraform destroy`)

When you are finished testing or want to stop incurring AWS charges:

```bash
cd terraform
terraform destroy
```

## 15. Security & Cost Warnings

- **State File Sensitivity (`terraform.tfstate`):** `terraform.tfstate` and `terraform.tfstate.backup` contain infrastructure metadata, resource IDs, IPs, and potentially sensitive configuration details. **Never commit `terraform.tfstate` or `terraform.tfvars` to Git** (both are listed in `.gitignore`).
- **Network Exposure:** SSH (`22`) and FastAPI (`8000` by default) are restricted to `allowed_ssh_cidr`. Prometheus (`9090`), Node Exporter (`9100`), Grafana (`3000`), and Jenkins (`8080`) are intentionally not exposed publicly.
- **Instance & Storage Security:** IMDSv2 (`http_tokens = "required"`) is enforced, the root `gp3` EBS volume is encrypted, and the EC2 IAM role has no `AdministratorAccess` or broad S3 permissions.
- **Estimated AWS Charges (ap-south-1):**
  - **EC2 (`t3.small`):** On-Demand hourly billing applies while the instance is running (approx. ~$0.02–$0.025/hr depending on region; `t2.micro` or `t3.micro` may qualify for Free Tier if your account is eligible).
  - **EBS (`20 GB gp3`):** Charged monthly per GB-month even while the instance is stopped.
  - **Public IPv4 Address:** AWS charges per hour for public IPv4 addresses (including assigned public IPs and Elastic IPs). Elastic IP is disabled by default (`enable_elastic_ip = false`), and NAT Gateway is avoided entirely.
  - Always run `terraform destroy` when the environment is not in use.

---

# Phase 3: Ansible Server Configuration

Phase 3 uses **Ansible** from your local Arch Linux machine to configure the Ubuntu 24.04 EC2 instance provisioned in Phase 2 so it is ready for Docker Compose application deployment in Phase 4.

## 1. What Ansible Does

Ansible connects over SSH using declarative YAML playbooks and roles to install packages, configure Docker Engine and Docker Compose, create deployment directories, and verify server readiness—without installing agents on the EC2 instance.

### Controller vs. Managed Node
- **Control Node (Controller):** Your local Arch Linux machine where `ansible` / `ansible-playbook` runs and reads Terraform outputs.
- **Managed Node:** The Ubuntu 24.04 AWS EC2 instance (`ubuntu` user) configured remotely over SSH.

## 2. Installing Ansible on Arch Linux

Install Ansible globally with `pacman` (recommended) or inside the project's `.venv`:

```bash
sudo pacman -Syu --needed ansible ansible-lint
```

Verify installation:
```bash
ansible --version
```

## 3. SSH Key Permissions

OpenSSH rejects private keys that are readable by other users. Ensure your `.pem` file has `0400` permissions:

```bash
chmod 400 /path/to/your-key.pem
```

## 4. Generating the Inventory from Terraform Outputs

Use the helper script to read `ec2_public_ip` from Terraform (`terraform -chdir=terraform output -raw ec2_public_ip`) and generate `ansible/inventory/hosts.ini` (which is gitignored):

```bash
./ansible/scripts/generate_inventory.sh /path/to/your-key.pem
```

Or pass the key path via environment variable:
```bash
ANSIBLE_SSH_KEY_PATH=/path/to/your-key.pem ./ansible/scripts/generate_inventory.sh
```

The script validates that the EC2 public IP and private key file exist before writing `ansible/inventory/hosts.ini`, and never prints secret contents.

## 5. Testing Connectivity (`ansible ping`)

```bash
cd ansible
ansible all -i inventory/hosts.ini -m ping
```

Expected response: `"ping": "pong"`.

## 6. Running the Playbook

Execute all roles (`common`, `docker`, `deployment`) and verification checks (`verify`):

```bash
cd ansible
ansible-playbook -i inventory/hosts.ini playbook.yml
```

### Running Specific Tags
Run only a subset of roles/tasks using `--tags`:

```bash
# Base utilities, Git, Python 3, pip, and ~/infrawatch-monitoring
ansible-playbook -i inventory/hosts.ini playbook.yml --tags common

# Official Docker APT repo, Docker Engine, Compose plugin, and docker group
ansible-playbook -i inventory/hosts.ini playbook.yml --tags docker

# Deployment directories (~/infrawatch-monitoring/{app,docker,config,logs})
ansible-playbook -i inventory/hosts.ini playbook.yml --tags deployment

# Post-configuration verification checks only
ansible-playbook -i inventory/hosts.ini playbook.yml --tags verify
```

## 7. Verifying Docker on EC2

You can verify Docker and directory setup either via the playbook's `verify` tag or directly via Ansible ad-hoc commands:

```bash
cd ansible
ansible ubuntu -i inventory/hosts.ini -m command -a "docker --version"
ansible ubuntu -i inventory/hosts.ini -m command -a "docker compose version"
```

*(Note: After Ansible adds `ubuntu` to the `docker` group, any **new** SSH session picks up group membership so `docker ps` works without `sudo`.)*

## 8. Idempotency

All tasks in `common`, `docker`, and `deployment` are **idempotent**: running `ansible-playbook -i inventory/hosts.ini playbook.yml` multiple times converges the server to the same desired state without duplicating APT repositories, failing on existing directories, or making unnecessary changes (`changed=0` on subsequent runs).

## 9. Troubleshooting SSH and Permissions

- **`Connection timed out` on port 22:** Check your current public IP (`curl -s https://checkip.amazonaws.com`) against `allowed_ssh_cidr` in `terraform/terraform.tfvars`. If you are on a CGNAT/dynamic ISP (where IP rotates per connection), widen `allowed_ssh_cidr` to your `/24` range and run `terraform apply`.
- **`UNPROTECTED PRIVATE KEY FILE` or `Permission denied`:** Run `chmod 400 /path/to/your-key.pem` and verify you passed the exact key matching `key_name` in `terraform/terraform.tfvars`.
- **`Permission denied while trying to connect to the Docker daemon socket`:** Log out and open a fresh SSH session so the `docker` group membership takes effect.

---

# Phase 4: Docker Containerization and Deployment

Phase 4 containerizes the FastAPI application and PostgreSQL 16 database using Docker and Docker Compose v2, and deploys them onto the EC2 instance prepared in Phases 2 and 3.

## 1. Docker Architecture

```text
Host / EC2 (Port 8000 -> Security Group controlled)
   │
   ▼
Docker Bridge Network (infrawatch_net)
   ├── infrawatch-api (python:3.12-slim, non-root appuser, port 8000)
   │      ├── Connects via hostname: db:5432
   │      ├── Healthcheck: GET http://127.0.0.1:8000/health
   │      └── Startup: uvicorn app.main:app (SIGTERM-safe PID 1)
   │
   └── infrawatch-db (postgres:16-alpine, internal port 5432 only — NOT published)
          ├── Healthcheck: pg_isready
          └── Persistent Volume: postgres_data -> /var/lib/postgresql/data
```

## 2. Dockerfile Explanation (`docker/Dockerfile`)

- **Multi-stage build:** Uses `python:3.12-slim` for both `builder` (installs `requirements.txt` into `/install`) and `runtime` (copies installed packages and `app/` only), minimizing image size and build cache invalidation.
- **Non-root execution:** Runs as dedicated `appuser` (`uid=10001`).
- **Minimal footprint:** No extra system packages (`curl`, compilers) installed; the `HEALTHCHECK` uses Python's standard-library `urllib.request`.
- **Graceful shutdown:** Exec-form `CMD ["uvicorn", ...]` receives `SIGTERM` directly on `docker stop` so FastAPI closes the SQLAlchemy connection pool cleanly.
- **Build hygiene:** `.dockerignore` excludes `.env`, `.git`, `.venv`, `tests/`, `terraform/`, and `ansible/` from the build context.

## 3. Compose Services & Persistence (`docker/docker-compose.yml`)

- **`db` (`infrawatch-db`):** `postgres:16-alpine` storing data in the named volume `postgres_data`. Port `5432` is **not** published on the host—only containers on `infrawatch_net` can reach `db:5432`.
- **`api` (`infrawatch-api`):** Builds from `..` using `docker/Dockerfile`, loads environment settings from `docker/.env`, publishes `8000:8000`, and waits for `db` (`condition: service_healthy`) before starting.
- **Database initialization:** FastAPI `lifespan` runs `init_db()` (`Base.metadata.create_all`, `checkfirst=True`), creating tables only if missing without touching existing data. You can also run explicit non-destructive initialization via:
  ```bash
  docker compose exec api python -m app.database.init_db
  ```
- **Persistent volumes:** Never run `docker compose down -v` during normal deployments—`-v` deletes the `postgres_data` volume and erases stored URLs.

## 4. Environment Setup & Secure Password Generation

Generate a strong database password and URL-encode it when constructing `DATABASE_URL` (especially if using special characters):

```bash
# Generate a strong random password (URL-safe alphanumeric)
python3 -c "import secrets, string; alphabet = string.ascii_letters + string.digits; print(''.join(secrets.choice(alphabet) for _ in range(32)))"

# Or if using arbitrary symbols, URL-encode for DATABASE_URL:
python3 -c "import urllib.parse, getpass; pw = getpass.getpass('DB Password: '); print(urllib.parse.quote_plus(pw))"
```

## 5. Local Docker Deployment

```bash
cd docker
cp .env.example .env
# Edit docker/.env: set POSTGRES_PASSWORD and matching DATABASE_URL password, plus BASE_URL=http://localhost:8000

docker compose build
docker compose up -d
docker compose ps
```

## 6. EC2 Deployment Procedure

### Step 1: Sync application and Docker files with Ansible
```bash
cd ansible
ansible-playbook -i inventory/hosts.ini playbook.yml --tags deployment,verify
```

### Step 2: Create production `.env` securely on EC2 (one-time, never committed)
SSH into EC2 and create `~/infrawatch-monitoring/config/.env` (`chmod 600`), then re-run `--tags deployment` (or symlink) so `~/infrawatch-monitoring/docker/.env` links to `~/infrawatch-monitoring/config/.env`:

```bash
ssh -i /path/to/your-key.pem ubuntu@<EC2_PUBLIC_IP>
cp ~/infrawatch-monitoring/docker/.env.example ~/infrawatch-monitoring/config/.env
chmod 600 ~/infrawatch-monitoring/config/.env
# Edit ~/infrawatch-monitoring/config/.env: set BASE_URL=http://<EC2_PUBLIC_IP>:8000, strong POSTGRES_PASSWORD, and matching DATABASE_URL
ln -sf ~/infrawatch-monitoring/config/.env ~/infrawatch-monitoring/docker/.env
```

### Step 3: Manage the Stack on EC2 (Docker Compose v2)

```bash
cd ~/infrawatch-monitoring/docker

# 1. Build images
docker compose build

# 2. Start services in detached mode (builds if needed)
docker compose up -d --build

# 3. View running containers
docker compose ps

# 4. Check container health status
docker inspect --format='{{.Name}} -> {{.State.Health.Status}}' infrawatch-db infrawatch-api

# 5. View logs
docker compose logs -f api
docker compose logs --tail=50 db

# 6. Restart services
docker compose restart

# 7. Stop services (preserves postgres_data volume)
docker compose down

# 8. Rebuild and recreate after code changes
docker compose up -d --build --force-recreate api

# 9. Verify PostgreSQL connectivity from inside the db container
docker compose exec db pg_isready -U infrawatch -d infrawatch
docker compose exec db psql -U infrawatch -d infrawatch -c "\dt"
```

## 7. Testing API Endpoints

```bash
# On EC2 (or replace localhost with EC2 public IP if port 8000 is open to your IP)
curl -s http://localhost:8000/health | jq

curl -s -X POST http://localhost:8000/api/v1/urls \
  -H "Content-Type: application/json" \
  -d '{"original_url": "https://example.com/some/long/path"}' | jq

curl -i http://localhost:8000/<short_code>

curl -s "http://localhost:8000/api/v1/urls?limit=10&offset=0" | jq

curl -s http://localhost:8000/metrics | head -n 30
```

## 8. Troubleshooting

- **API container `unhealthy` or `Connection refused` to DB:** Inspect `docker compose logs db` and `docker compose logs api`; confirm `POSTGRES_PASSWORD` in `docker/.env` matches the password in `DATABASE_URL` (and if you changed `POSTGRES_PASSWORD` after initial DB creation, PostgreSQL keeps the password from initial volume creation).
- **Cannot reach `http://<EC2_PUBLIC_IP>:8000` from your browser:** By default `enable_api_public_access = false` in `terraform/terraform.tfvars`, restricting port `8000` to `allowed_ssh_cidr`. Verify from EC2 (`curl http://localhost:8000/health`) or update `allowed_ssh_cidr` / `enable_api_public_access` in Terraform when appropriate.
- **Permission error on `docker compose` on EC2:** Ensure you started a new SSH session after Ansible added `ubuntu` to the `docker` group.

---

# Phase 5: Jenkins CI/CD Automation

Phase 5 automates testing, container image building, registry publishing, EC2 deployment, health verification, and rollback using a declarative `Jenkinsfile` running on a local Dockerized Jenkins controller on Arch Linux.

## 1. Jenkins CI/CD Architecture

```text
GitHub (main branch)
   │
   ▼  (Poll SCM / Webhook)
Local Jenkins Controller on Arch Linux (jenkins/docker-compose.yml)
   ├── 1. Checkout        ──▶ Clones repo, logs branch & short commit SHA
   ├── 2. Test            ──▶ Ephemeral postgres:16-alpine + python:3.12-slim -> pytest + JUnit XML
   ├── 3. Docker Build    ──▶ BuildKit builds <registry>/<user>/infrawatch:<sha> & :latest
   ├── 4. Docker Push     ──▶ Authenticates via infrawatch-registry & pushes tags
   ├── 5. Deploy (SSH)    ──▶ Connects to EC2 using infrawatch-ec2-ssh + pinned known_hosts
   │                          Updates INFRAWATCH_IMAGE, pulls image, restarts ONLY api service
   └── 6. Health Check    ──▶ Polls /health; on failure rolls back to .previous_image
```

> **Local Controller Note:** Because Jenkins runs on your local Arch Linux laptop, your laptop must be powered on, online, and able to reach GitHub, your container registry, and EC2 port `22` (via `allowed_ssh_cidr` in Terraform) for automated builds and deployments to execute.

## 2. Installing & Running Jenkins on Arch Linux (Docker)

1. Ensure Docker is running on Arch Linux:
   ```bash
   sudo systemctl enable --now docker
   ```
2. Build and start the Jenkins controller using `jenkins/docker-compose.yml` (uses persistent `jenkins_home` volume and defaults to port `8081` so it does not collide if port `8080` is in use):
   ```bash
   cd jenkins
   export DOCKER_GID=$(stat -c '%g' /var/run/docker.sock)
   docker compose up -d --build
   ```
3. Retrieve the initial administrator password:
   ```bash
   docker exec infrawatch-jenkins cat /var/jenkins_home/secrets/initialAdminPassword
   ```
4. Open `http://localhost:8081`, unlock Jenkins, and choose **Install suggested plugins**.
5. Install additional required plugins (**Manage Jenkins → Plugins → Available plugins**):
   - **Docker Pipeline** (`docker-workflow`)
   - **SSH Agent** (`ssh-agent`)

### Security Implications of Docker Socket Access
Mounting `/var/run/docker.sock` gives the `infrawatch-jenkins` container (via `DOCKER_GID`) control over the host Docker daemon, which effectively grants root-equivalent privileges on the host machine. Keep Jenkins bound locally (`localhost:8081`), protect it with strong credentials, never commit secrets, and run untrusted builds only in isolated environments.

## 3. Pinning EC2 SSH Host Key (`known_hosts`)

The `Jenkinsfile` enforces `-o StrictHostKeyChecking=yes` against `/var/jenkins_home/.ssh/known_hosts` (it never disables host verification silently). Pin your EC2 host key once inside the persistent `jenkins_home` volume:

```bash
docker exec -u jenkins infrawatch-jenkins mkdir -p /var/jenkins_home/.ssh
docker exec -u jenkins infrawatch-jenkins chmod 700 /var/jenkins_home/.ssh
docker exec -u jenkins infrawatch-jenkins sh -c \
  'ssh-keyscan -H <EC2_PUBLIC_IP> >> /var/jenkins_home/.ssh/known_hosts && chmod 600 /var/jenkins_home/.ssh/known_hosts'
```

## 4. Configuring Jenkins Credentials

Navigate to **Manage Jenkins → Credentials → System → Global credentials → Add Credentials** and create these exact IDs:

| Credential ID | Kind | Value / Notes |
| --- | --- | --- |
| `infrawatch-registry` | **Username with password** | Docker Hub username + access token (or GitHub username + PAT with `write:packages` for GHCR) |
| `infrawatch-ec2-ssh` | **SSH Username with private key** | Username: `ubuntu`; Private Key: paste contents of your EC2 `.pem` file (never commit the key) |
| `infrawatch-ec2-host` | **Secret text** | Your EC2 public IPv4 address (e.g., from `terraform output -raw ec2_public_ip`) |

## 5. Registry Configuration (Docker Hub or GHCR)

- **Docker Hub (default):** Leave `INFRAWATCH_REGISTRY` unset (`docker.io`). Images are tagged as `docker.io/<username>/infrawatch:<COMMIT_SHA>` and `:latest`.
- **GitHub Container Registry (`ghcr.io`):** Set a global or job environment variable `INFRAWATCH_REGISTRY=ghcr.io` in Jenkins (**Manage Jenkins → System → Global properties → Environment variables**) and use your GitHub username + Personal Access Token (`write:packages`, `read:packages`) in `infrawatch-registry`.

## 6. Creating the Pipeline Job & Connecting GitHub

1. In Jenkins, click **New Item** → enter `infrawatch-pipeline` → select **Pipeline** → **OK**.
2. Under **Triggers**:
   - **Poll SCM** (works on a local laptop with no public IP): set schedule e.g. `H/5 * * * *` (checks GitHub every 5 minutes).
   - **GitHub hook trigger for GITScm polling** (optional webhook): requires exposing local Jenkins port `8081` via a tunnel (e.g., `ngrok` or Cloudflare Tunnel) and adding `<tunnel-url>/github-webhook/` in GitHub **Settings → Webhooks** (`application/json`, `Just the push event`).
3. Under **Pipeline**:
   - **Definition:** `Pipeline script from SCM`
   - **SCM:** `Git`
   - **Repository URL:** `https://github.com/siddharthghode/infrawatch-monitoring.git`
   - **Branch Specifier:** `*/main`
   - **Script Path:** `Jenkinsfile`
4. Click **Save**.

## 7. Pipeline Stages Summary

1. **Checkout:** Clones `main` and captures `GIT_COMMIT_SHORT` and `GIT_BRANCH_NAME`.
2. **Test:** Spins up an isolated ephemeral `postgres:16-alpine` test container (`infrawatch_test`) and `python:3.12-slim` test runner on a temporary CI network, runs `pytest --junitxml=test-results/junit.xml`, cleans up CI containers, and publishes JUnit results. Production DB is never touched.
3. **Docker Build:** Builds `docker/Dockerfile` with `DOCKER_BUILDKIT=1` and tags `<registry>/<user>/infrawatch:<COMMIT_SHA>` and `:latest`.
4. **Docker Push:** Logs into the registry using `--password-stdin`, pushes both tags, and logs out.
5. **Deploy:** SSHes to EC2 (`StrictHostKeyChecking=yes`), records the currently running image in `config/.previous_image`, updates `INFRAWATCH_IMAGE` in `config/.env`, pulls the prebuilt image, and runs `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --no-build --no-deps api` (restarting only `api` and keeping `db` and `postgres_data` intact).
6. **Health Check & Auto-Rollback:** Polls `http://127.0.0.1:8000/health` and `docker inspect` health status. If unhealthy, automatically restores `config/.previous_image`, recreates `api`, verifies health, and fails the build.

## 8. Documented Manual Verification Test

Execute these steps manually once Jenkins is running and configured:

1. Push a harmless change (e.g., a comment or README update) to `main` on GitHub.
2. Trigger **Build Now** in Jenkins (or wait for Poll SCM / webhook).
3. Verify **Checkout** prints the expected commit hash and branch.
4. Verify **Test** passes all `pytest` cases and publishes the JUnit report.
5. Verify **Docker Build** builds `<registry>/<user>/infrawatch:<COMMIT_SHA>`.
6. Verify **Docker Push** pushes both `:<COMMIT_SHA>` and `:latest` to your registry.
7. Verify **Deploy** pulls the new image on EC2 without running `docker build` on EC2.
8. Verify **Health Check** succeeds against `http://127.0.0.1:8000/health` on EC2.
9. Confirm existing URLs in PostgreSQL (`GET /api/v1/urls`) remain intact after deployment.

## 9. Manual Rollback Instructions

If you need to roll back manually on EC2:

```bash
ssh -i /path/to/your-key.pem ubuntu@<EC2_PUBLIC_IP>
cd ~/infrawatch-monitoring/docker
cat ../config/.previous_image
# Update INFRAWATCH_IMAGE in ../config/.env to the previous image tag, then:
docker compose -f docker-compose.yml -f docker-compose.prod.yml pull api
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --no-build --no-deps api
curl -fsS http://127.0.0.1:8000/health
```

## 10. Troubleshooting

- **`Pinned SSH host key not found in /var/jenkins_home/.ssh/known_hosts`:** Run the `ssh-keyscan` command in Section 3 for your EC2 IP.
- **`Connection timed out` during Deploy stage:** Your laptop's CGNAT/public IP changed and is blocked by EC2 Security Group port `22`. Update `allowed_ssh_cidr` in `terraform/terraform.tfvars` and run `terraform apply`.
- **`permission denied while trying to connect to the Docker daemon socket` inside Jenkins:** Verify `DOCKER_GID` matches `stat -c '%g' /var/run/docker.sock` on your Arch host and recreate the Jenkins container.
- **Registry `denied: requested access to the resource is denied`:** Ensure `infrawatch-registry` uses a token with push/write scope and your Docker Hub repo or GHCR package namespace matches your lowercase username.


---

# Phase 6: Prometheus, Grafana & Node Exporter Monitoring

## 1. Monitoring Architecture

Phase 6 adds an internal observability stack (`node-exporter`, `prometheus`, and `grafana`) inside [docker/docker-compose.yml](docker/docker-compose.yml) on the shared `infrawatch_net` bridge network:

```text
                    SSH Tunnel (localhost:3000 ──▶ EC2 127.0.0.1:3000)
                                          │
                                          ▼
┌─────────────────────┐      ┌─────────────────────────┐      ┌───────────────────────────┐
│  EC2 Host (/proc,   │      │    Grafana (:3000)      │      │   Prometheus (:9090)      │
│  /sys, /)           │      │  Provisioned Dashboards │─────▶│  TSDB (prometheus_data)   │
└──────────┬──────────┘      └─────────────────────────┘      │  Rules (alerts.yml)       │
           │ ro mounts                                        └───────┬─────────────┬─────┘
           ▼                                                          │ 15s scrape  │ 15s scrape
┌─────────────────────┐                                               ▼             ▼
│ Node Exporter       │◀──────────────────────────────────────────────┘             │
│ (node-exporter:9100)│                                                             │
└─────────────────────┘       ┌─────────────────────────┐                           │
                              │  FastAPI App (api:8000) │◀──────────────────────────┘
                              │  GET /metrics           │
                              └───────────┬─────────────┘
                                          │
                                          ▼
                              ┌─────────────────────────┐
                              │  PostgreSQL (db:5432)   │
                              └─────────────────────────┘
```

- **No monitoring ports are exposed to the internet:** `node-exporter` (`9100`) and `prometheus` (`9090`) have no host `ports:` mappings (Docker internal network only). `grafana` (`3000`) binds strictly to `127.0.0.1:3000` on EC2 and is reached over an SSH tunnel.
- **CI/CD isolation:** [Jenkinsfile](Jenkinsfile) runs `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --no-build --no-deps api`, so application deployments update only `infrawatch-api` and never recreate or stop `prometheus`, `grafana`, `node-exporter`, or `db`.

## 2. Prometheus Scrape Configuration

Defined in [monitoring/prometheus/prometheus.yml](monitoring/prometheus/prometheus.yml) (`15s` global scrape and evaluation interval, `external_labels` `environment: production` and `application: infrawatch`):

| Job Name | Target | Path | Interval | Purpose |
| --- | --- | --- | --- | --- |
| `infrawatch-api` | `api:8000` | `/metrics` | `15s` | FastAPI request, latency, and URL shortener metrics |
| `node-exporter` | `node-exporter:9100` | `/metrics` | `15s` | EC2 host CPU, memory, disk, uptime, and network metrics |
| `prometheus` | `prometheus:9090` | `/metrics` | `15s` | Prometheus self-monitoring and scrape health |

All targets use Docker service DNS names on `infrawatch_net` rather than public IPs.

## 3. Node Exporter Configuration, Permissions & Limitations

`infrawatch-node-exporter` uses `prom/node-exporter:v1.8.2` without `privileged: true`, configured with:
- `pid: host`
- Read-only host mounts: `/proc:/host/proc:ro`, `/sys:/host/sys:ro`, `/:/host:ro,rslave`
- Flags: `--path.procfs=/host/proc`, `--path.sysfs=/host/sys`, `--path.rootfs=/host`, and `--collector.filesystem.mount-points-exclude=^/(sys|proc|dev|host|etc)($$|/)`

**Host permissions & limitations:**
- Mounting `/` read-only at `/host` with `--path.rootfs=/host` exposes the EC2 host's root filesystem (`mountpoint="/"` in `node_filesystem_*` metrics) rather than only the container's overlayfs.
- Because `node-exporter` runs on the `infrawatch_net` Docker bridge (so Prometheus can resolve `node-exporter:9100` via Docker DNS without exposing port `9100` on the host network), Linux network namespace isolation causes `node_network_*` metrics to reflect the container's virtual `eth0` interface rather than the EC2 host's primary NIC (`ens5`). Host CPU, memory, load, uptime, and root disk usage all reflect the EC2 host directly.

## 4. Grafana Provisioning & Dashboards

Grafana (`grafana/grafana:11.4.0`) automatically provisions its data source and dashboards on startup (all mounted read-only):

- **Data source:** [monitoring/grafana/provisioning/datasources/prometheus.yml](monitoring/grafana/provisioning/datasources/prometheus.yml) provisions `Prometheus` (`uid: prometheus`, `url: http://prometheus:9090`, `isDefault: true`).
- **Dashboard provider:** [monitoring/grafana/provisioning/dashboards/dashboards.yml](monitoring/grafana/provisioning/dashboards/dashboards.yml) loads JSON dashboards from `/var/lib/grafana/dashboards` into the **InfraWatch** folder.

Provisioned dashboards:

1. **InfraWatch - Infrastructure** ([infrastructure.json](monitoring/grafana/dashboards/infrastructure.json)):
   - CPU usage percentage (stat + time series)
   - Memory usage percentage (stat + time series)
   - Disk usage percentage for root `/` (stat + time series)
   - System uptime
   - Network received bytes (`rate`) and transmitted bytes (`rate`)
2. **InfraWatch - Application** ([application.json](monitoring/grafana/dashboards/application.json)):
   - Application availability (`up{job="infrawatch-api"}`)
   - Total HTTP requests (`http_requests_total`)
   - URL creation count (`urls_shortened_total`)
   - URL redirect count (`url_redirects_total`)
   - HTTP requests per second (`rate(http_requests_total[5m])` by `method`, `endpoint`)
   - 4xx and 5xx response rates (`status=~"4.."`, `status=~"5.."`)
   - Request latency p50, p95, and p99 (`http_request_duration_seconds_bucket`)
   - URL creations & redirects per second by `status`
3. **InfraWatch - Prometheus** ([prometheus.json](monitoring/grafana/dashboards/prometheus.json)):
   - Scrape target status (`up`)
   - Scrape duration (`scrape_duration_seconds`)
   - Samples scraped per target (`scrape_samples_scraped`)

## 5. PromQL Examples

```promql
# Application availability (1 = UP, 0 = DOWN)
up{job="infrawatch-api"}

# HTTP request rate by method and route template
sum by (method, endpoint) (rate(http_requests_total[5m]))

# HTTP 5xx error percentage (guarded against zero traffic)
(sum(rate(http_requests_total{status=~"5.."}[5m])) / sum(rate(http_requests_total[5m]))) * 100

# p95 request latency in seconds
histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket[5m])))

# Host CPU utilization %
100 * (1 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m])))

# Host memory utilization %
100 * (1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes))

# EC2 root filesystem utilization %
100 * (1 - (node_filesystem_avail_bytes{mountpoint="/",fstype!~"rootfs|tmpfs|overlay|squashfs"} / node_filesystem_size_bytes{mountpoint="/",fstype!~"rootfs|tmpfs|overlay|squashfs"}))
```

## 6. Alert Rules

Defined in [monitoring/prometheus/rules/alerts.yml](monitoring/prometheus/rules/alerts.yml):

| Alert | Severity | Condition | `for` |
| --- | --- | --- | --- |
| `ApplicationDown` | `critical` | `up{job="infrawatch-api"} == 0` | `1m` |
| `NodeExporterDown` | `warning` | `up{job="node-exporter"} == 0` | `2m` |
| `HighCPUUsage` | `warning` | Host CPU > 85% (5m avg) | `5m` |
| `HighMemoryUsage` | `warning` | Host memory used > 85% | `5m` |
| `HighDiskUsage` | `warning` | Root `/` disk used > 85% | `5m` |
| `HighHTTP5xxRate` | `critical` | 5xx > 5% of total traffic AND ≥ 3 errors in 5m | `2m` |

> **Alert delivery note:** Alertmanager / external notification receivers (Slack, email, PagerDuty, etc.) are not configured. Prometheus evaluates all rules continuously and exposes `pending` / `firing` states via its UI and API, but external notifications will not be sent until an Alertmanager instance and receiver are added.

**Viewing alerts in Prometheus:**
- Via CLI on EC2:
  ```bash
  docker exec infrawatch-prometheus wget -qO- http://127.0.0.1:9090/api/v1/alerts
  docker exec infrawatch-prometheus wget -qO- http://127.0.0.1:9090/api/v1/rules
  ```
- Or inside Grafana (over the SSH tunnel), open **Alerting / Explore** against the `Prometheus` data source and query `ALERTS`.

## 7. Accessing Grafana Securely (SSH Tunnel) & Credentials

1. Ensure `GF_SECURITY_ADMIN_USER` and `GF_SECURITY_ADMIN_PASSWORD` are set in `~/infrawatch-monitoring/config/.env` on EC2 (or `docker/.env` locally) — see [docker/.env.example](docker/.env.example). Anonymous access (`GF_AUTH_ANONYMOUS_ENABLED=false`) and self-registration (`GF_USERS_ALLOW_SIGN_UP=false`) are disabled.
2. Start the monitoring stack on EC2:
   ```bash
   cd ~/infrawatch-monitoring/docker
   docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d node-exporter prometheus grafana
   ```
3. Open an SSH tunnel from your local machine:
   ```bash
   ssh -i /path/to/key.pem -N -L 3000:127.0.0.1:3000 ubuntu@<EC2_PUBLIC_IP>
   ```
4. Open `http://localhost:3000` in your browser and sign in with `GF_SECURITY_ADMIN_USER` and `GF_SECURITY_ADMIN_PASSWORD`.

## 8. Persistent Volumes & Retention

`docker/docker-compose.yml` uses named Docker volumes for all stateful services:
- `postgres_data`: PostgreSQL database state.
- `prometheus_data`: Prometheus TSDB blocks, bounded by `--storage.tsdb.retention.time=15d` and `--storage.tsdb.retention.size=2GB`.
- `grafana_data`: Grafana SQLite DB, user preferences, and session state.

Never run `docker compose down -v`, as `-v` deletes all named volumes including PostgreSQL and monitoring history.

## 9. Resource Consumption Considerations (`t3.small`)

On an AWS `t3.small` instance (2 vCPU, ~2 GiB RAM, 20 GiB EBS root volume):
- Prometheus (`15d` / `2GB` retention cap) with 3 scrape targets at `15s` interval typically consumes ~150–300 MiB RAM and well under 500 MiB disk.
- Grafana consumes ~100–200 MiB RAM.
- Node Exporter consumes ~15–30 MiB RAM.
- Keeping Prometheus TSDB capped at `--storage.tsdb.retention.size=2GB` prevents metrics history from filling the 20 GiB EBS root volume.

## 10. Monitoring Troubleshooting

- **Target shows `DOWN` in Prometheus:** Verify all containers share `docker_infrawatch_net` (`docker network inspect docker_infrawatch_net`) and check `docker logs infrawatch-prometheus` or `docker logs infrawatch-node-exporter`.
- **`GF_SECURITY_ADMIN_PASSWORD must be set in .env` error:** Add `GF_SECURITY_ADMIN_USER` and `GF_SECURITY_ADMIN_PASSWORD` to `~/infrawatch-monitoring/config/.env` (and verify symlink `docker/.env -> ../config/.env`).
- **Dashboards missing in Grafana:** Confirm `monitoring/grafana/provisioning` and `monitoring/grafana/dashboards` are mounted into `infrawatch-grafana` and check `docker logs infrawatch-grafana | grep -i provisioning`.
- **Alert rule edits not active:** Validate with `docker exec infrawatch-prometheus promtool check rules /etc/prometheus/rules/alerts.yml` and reload via `docker exec infrawatch-prometheus wget --post-data='' -qO- http://127.0.0.1:9090/-/reload`.
