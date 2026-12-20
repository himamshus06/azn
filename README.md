# Warmth Relay

**Community-powered winter donation coordination platform built on AWS.**

Warmth Relay connects collection points, shelters, and volunteer couriers through a deterministic smart-matching engine and transactional inventory reservation workflow — built for **AWS Winter Hacks 2026**.

---

## Table of Contents

1. [Problem Statement](#problem-statement)
2. [Our Solution](#our-solution)
3. [Key Features](#key-features)
4. [How the Matching and Allocation Engine Works](#how-the-matching-and-allocation-engine-works)
5. [Volunteer Delivery Lifecycle](#volunteer-delivery-lifecycle)
6. [Technology Stack](#technology-stack)
7. [System Architecture](#system-architecture)
8. [AWS Architecture and Deployed Services](#aws-architecture-and-deployed-services)
9. [Project Directory Structure](#project-directory-structure)
10. [Prerequisites](#prerequisites)
11. [Local Installation and Setup](#local-installation-and-setup)
12. [Environment Variable Configuration](#environment-variable-configuration)
13. [Running Frontend and Backend Locally](#running-frontend-and-backend-locally)
14. [Running Automated Tests](#running-automated-tests)
15. [AWS Deployment Instructions (SAM)](#aws-deployment-instructions-sam)
16. [DynamoDB Demo Data Seeding Instructions](#dynamodb-demo-data-seeding-instructions)
17. [API Endpoint Documentation](#api-endpoint-documentation)
18. [Security Considerations and Known Limitations](#security-considerations-and-known-limitations)
19. [Future Improvements](#future-improvements)
20. [Contribution Guidelines](#contribution-guidelines)
21. [License](#license)

---

## Problem Statement

During cold snaps, community donation drives often suffer from fragmented coordination:

- **Collection points** track donated blankets, jackets, sweaters, and winter essentials in disconnected spreadsheets.
- **Shelters** broadcast urgent needs across chat threads and phone calls without a single live view of what is already on the way.
- **Volunteers** risk duplicated pickups, wasted trips, or arriving for supplies that were already promised to another shelter.

## Our Solution

Warmth Relay provides a single operational workspace backed by atomic database transactions:

1. Collection points publish live inventory counts by category.
2. Shelters submit requests with quantity, urgency (`High`, `Medium`, `Low`), and drop-off instructions.
3. A **deterministic matching engine** pairs open requests with available stock across multiple collection points, highlighting shortages immediately.
4. Coordinators create **Pending** delivery tasks from match suggestions.
5. Volunteers claim, pick up, and confirm deliveries — with **DynamoDB `TransactWriteItems`** (or SQLite `BEGIN IMMEDIATE` locally) preventing double-claims, double-reservations, and negative inventory.

## Key Features

- **Operations Dashboard** — Live KPIs, urgent open requests, top suggested matches with one-click allocation, and recent activity feed.
- **Collection Points** — Register, update, and activate/deactivate drop-off locations with contact details and notes.
- **Inventory Management** — Track `available_qty`, `reserved_qty`, and `delivered_qty` per item and category across collection points.
- **Shelter Requests** — Create, filter, update, and close shelter supply requests with urgency levels and automatic status calculation.
- **Deterministic Smart Matching** — Priority-ordered, explainable allocation suggestions with multi-point splitting and shortage reporting (no black-box LLM).
- **Volunteer Delivery Workflow** — Full `Pending → Claimed → Picked Up → Delivered` (or `Cancelled`) state machine with atomic stock reservation and release.
- **Impact Analytics** — Category breakdown, shelter fulfilment progress, collection point totals, and volunteer delivery leaderboard.
- **Dual Storage Backends** — Local SQLite adapter for fast zero-dependency development and single-table Amazon DynamoDB with GSI1 for AWS deployment.

---

## How the Matching and Allocation Engine Works

Implemented in [`backend/src/warmth_relay/matching.py`](backend/src/warmth_relay/matching.py), `compute_matches()` is completely deterministic and transparent:

1. **Prioritizes high-urgency requests:** Open requests (status not `Fulfilled` or `Closed`, with `delivered_qty < required_qty`) are sorted by:
   1. Urgency rank (`High → Medium → Low`)
   2. Creation timestamp (oldest first)
   3. Request ID (ascending tie-breaker)
2. **Computes net unassigned need:**
   ```text
   unfulfilled_qty = max(0, required_qty - delivered_qty)
   net_need        = max(0, unfulfilled_qty - allocated_qty - pending_qty)
   ```
   Subtracting both `allocated_qty` (reserved by `Claimed`/`Picked Up` deliveries) and `pending_qty` (queued in `Pending` deliveries) prevents proposing duplicate allocations.
3. **Builds category stock pools:** Only active inventory items at active collection points with `available_qty > 0` are included. Any quantity already queued in `Pending` deliveries is subtracted so uncommitted stock is not double-proposed.
4. **Minimizes pickup stops & splits across collection points:** Each category pool is sorted by remaining quantity descending (then collection point name and ID). If a single collection point cannot satisfy `net_need`, the engine automatically pulls the remainder from the next largest lot.
5. **Reports partial matches and shortages:** If total remaining pool stock is less than `net_need`, the request is marked partially matched and the deficit is added to `shortages_by_category`.
6. **Transactional protection at allocation & claim time:**
   - Creating a delivery checks unreserved stock and unassigned need, then writes the `Pending` delivery and activity record atomically via `transact_write_items`.
   - Claiming a delivery atomically checks `#st = :pending`, `active = :true AND available_qty >= :qty`, and `allocated_qty <= :max_alloc` before moving stock from `available_qty` to `reserved_qty`.

### Example (Grounded in Demo Dataset)

The seed script in [`backend/scripts/seed.py`](backend/scripts/seed.py) creates:

- **Collection Point A — Northside Community Hall:** `12` Heavy Wool Blankets, `15` Insulated Winter Jackets
- **Collection Point B — Oakridge Parish Center:** `8` Fleece Thermal Blankets, `10` Knit Pullover Sweaters
- **Westside Public Library Drop-off:** `22` Thermal Base Layers & Socks (Winter clothing), `12` Gloves, Beanies & Scarves Packs (Other essentials)
- **Shelter A — Cedar Grove Shelter (High urgency):** Requests `20` Blankets
  - Matcher pulls `12` from Collection Point A and `8` from Collection Point B → **20/20 covered across 2 stops, 0 shortage**.
- **Shelter B — St. Jude Night Haven (High urgency):** Requests `15` Sweaters
  - Only `10` sweaters are available at Collection Point B → **10/15 matched (partial), 5-unit Sweaters shortage reported**.
- **Harbor House Family Refuge:** Has `14` Winter clothing already `Delivered` (by Maya Lin) and `6` Other essentials `Claimed` (by Samuel Rivera), leaving `6` unreserved essentials kits and `4` remaining unassigned need.

```mermaid
flowchart TD
    A["Open Shelter Requests"] --> B["Sort: Urgency (High -> Med -> Low), Created At, ID"]
    B --> C["Compute net_need = required - delivered - allocated - pending"]
    C --> D["Filter Active Inventory by Category"]
    D --> E["Subtract Pending Quantities from Available Pool"]
    E --> F["Sort Pool: Largest Lot First"]
    F --> G{"Lot >= remaining need?"}
    G -- Yes --> H["Allocate from Single Collection Point"]
    G -- No --> I["Take Full Lot & Split Remainder Across Next Point"]
    I --> J{"More stock available?"}
    J -- Yes --> G
    J -- No --> K["Record Partial Match & Category Shortage"]
    H --> L["Coordinator Clicks Create Allocation"]
    K --> L
    L --> M["POST /api/matching/allocate -> Atomic Pending Deliveries"]
```

---

## Volunteer Delivery Lifecycle

Every state transition is enforced in both `WarmthRelayService` and conditional database transactions:

```mermaid
stateDiagram-v2
    [*] --> Pending: Create delivery / Allocate match
    Pending --> Claimed: Volunteer claims (reserves stock)
    Pending --> Cancelled: Cancel (no stock change)
    Claimed --> PickedUp: Assigned volunteer picks up
    Claimed --> Cancelled: Cancel (releases reserved stock)
    PickedUp --> Delivered: Assigned volunteer confirms (finalizes quantities)
    Delivered --> [*]
    Cancelled --> [*]
```

| Transition | Stock Effect (Atomic) | Guard Condition |
| --- | --- | --- |
| `Pending → Claimed` | `available_qty - qty`, `reserved_qty + qty`, `allocated_qty + qty` | Delivery is `Pending`, inventory active & sufficient, request can accept allocation |
| `Claimed → Picked Up` | None (remains reserved) | Delivery is `Claimed`, assigned `volunteer_id` matches |
| `Picked Up → Delivered` | `reserved_qty - qty`, `delivered_qty + qty`, `allocated_qty - qty` | Delivery is `Picked Up`, assigned `volunteer_id` matches |
| `Pending → Cancelled` | None | Delivery is `Pending` |
| `Claimed → Cancelled` | `available_qty + qty`, `reserved_qty - qty`, `allocated_qty - qty` | Delivery is `Claimed`, `reserved_qty >= qty`, `allocated_qty >= qty` |

---

## Technology Stack

| Layer | Technology |
| --- | --- |
| **Frontend** | React 18, TypeScript, Vite 6, Tailwind CSS 4, `lucide-react` |
| **Backend** | Python 3.12, AWS Lambda (domain-grouped handlers), `boto3` |
| **API** | Amazon API Gateway (HTTP API v2) |
| **Database (AWS)** | Amazon DynamoDB (single-table design, `GSI1`, `PAY_PER_REQUEST`, PITR enabled) |
| **Database (Local)** | SQLite with `BEGIN IMMEDIATE` transactional adapter |
| **Hosting & IaC** | Amazon S3 (static frontend), AWS SAM (`template.yaml`) |
| **Testing** | `pytest` (unit, workflow, matching, and DynamoDB wire-format tests) |

---

## System Architecture

```mermaid
flowchart LR
    User["Coordinator / Volunteer Browser"] --> S3["Amazon S3 (Static React App)"]
    User --> APIGW["Amazon API Gateway (HTTP API)"]
    APIGW --> L1["SuppliesFunction"]
    APIGW --> L2["RequestsFunction"]
    APIGW --> L3["MatchingFunction"]
    APIGW --> L4["DeliveriesFunction"]
    APIGW --> L5["AnalyticsFunction"]
    L1 --> DDB["Amazon DynamoDB (WarmthRelayTable + GSI1)"]
    L2 --> DDB
    L3 --> DDB
    L4 --> DDB
    L5 --> DDB
```

### DynamoDB Single-Table Design

Defined in [`template.yaml`](template.yaml) with partition key `PK`, sort key `SK`, and global secondary index `GSI1` (`GSI1PK` / `GSI1SK`, projection `ALL`):

| Entity | `PK` | `SK` | `GSI1PK` | `GSI1SK` |
| --- | --- | --- | --- | --- |
| Collection Point | `CP#<id>` | `META` | `ENTITY#CP` | `<id>` |
| Inventory Item | `CP#<cp_id>` | `INV#<id>` | `ENTITY#INV` | `<category>#<id>` |
| Shelter | `SH#<id>` | `META` | `ENTITY#SH` | `<id>` |
| Shelter Request | `SH#<shelter_id>` | `REQ#<id>` | `ENTITY#REQ` | `<urgency_rank>#<created_at>#<id>` |
| Volunteer | `VOL#<id>` | `META` | `ENTITY#VOL` | `<id>` |
| Delivery | `DEL#<id>` | `META` | `ENTITY#DEL` | `<status>#<created_at>#<id>` |
| Activity Log | `ACT#GLOBAL` | `<created_at>#<id>` | `ENTITY#ACT` | `<created_at>#<id>` |

---

## AWS Architecture and Deployed Services

- **Region:** `ap-south-1`
- **Amazon DynamoDB:** Single table (`WarmthRelay-${Environment}`), `PAY_PER_REQUEST` billing, Point-in-Time Recovery enabled.
- **AWS Lambda (Python 3.12, 256 MB, 15s timeout):** Five least-privilege domain functions (`SuppliesFunction`, `RequestsFunction`, `MatchingFunction`, `DeliveriesFunction`, `AnalyticsFunction`), each granted `DynamoDBCrudPolicy` scoped to `WarmthRelayTable`.
- **Amazon API Gateway (HTTP API):** Stage `${Environment}` with CORS configured via `CorsAllowedOrigin`.
- **Amazon S3:** Static hosting for the built Vite React frontend (`frontend/dist/`).
- **AWS SAM:** Infrastructure as Code via [`template.yaml`](template.yaml) and deployment config template [`samconfig.toml.example`](samconfig.toml.example).

> **Note:** Never commit `samconfig.toml`, `.env` files, or AWS credentials. `samconfig.toml` is already listed in `.gitignore`.

---

## Project Directory Structure

```text
azn/
├── template.yaml                  # AWS SAM template (DynamoDB, HTTP API, 5 Lambdas)
├── samconfig.toml.example         # Example SAM deployment configuration
├── .env.example                   # Environment variable template (no secrets)
├── Makefile                       # Convenience targets for dev, seed, test, build
├── backend/
│   ├── local_server.py            # Local HTTP dev server (stdlib, no extra framework)
│   ├── requirements.txt           # Runtime dependency (boto3)
│   ├── requirements-dev.txt       # Dev/test dependencies (pytest)
│   ├── scripts/
│   │   └── seed.py                # Idempotent demo data seeder (local & DynamoDB)
│   ├── src/warmth_relay/
│   │   ├── config.py              # Environment-based settings
│   │   ├── errors.py              # Domain exceptions -> HTTP status codes
│   │   ├── factory.py             # Repository factory (local SQLite vs DynamoDB)
│   │   ├── http_utils.py          # Request parsing, CORS headers, error handler
│   │   ├── local_repository.py    # SQLite transactional repository
│   │   ├── matching.py            # Deterministic matching & allocation engine
│   │   ├── models.py              # Validation helpers, categories, status rules
│   │   ├── repository.py          # DynamoDB single-table repository (TransactWriteItems)
│   │   ├── service.py             # Business logic & orchestration
│   │   └── handlers/              # Lambda entrypoints & unified router
│   └── tests/
│       ├── test_dynamodb_repo.py  # DynamoDB transaction & wire-format tests
│       ├── test_matching.py       # Deterministic matcher tests
│       └── test_workflow.py       # End-to-end delivery lifecycle tests
└── frontend/
    ├── package.json
    ├── vite.config.ts
    └── src/
        ├── api/client.ts          # Typed API client
        ├── components/            # Shared UI components
        └── pages/                 # 7 pages: Dashboard, Collection Points, Inventory,
                                   # Shelter Requests, Smart Matching, Deliveries, Impact
```

---

## Prerequisites

- **Python** 3.12+
- **Node.js** 18+ and `npm`
- **AWS CLI** v2 (configured with your own credentials for AWS deployment)
- **AWS SAM CLI** (for building and deploying the backend stack)

---

## Local Installation and Setup

```bash
# 1. Install backend test dependencies
pip install -r backend/requirements-dev.txt

# 2. Install frontend dependencies
cd frontend && npm install && cd ..

# 3. Seed the local SQLite database with demo data
make seed
```

---

## Environment Variable Configuration

Copy [`.env.example`](.env.example) as a reference. Never commit real credentials.

| Variable | Component | Default | Description |
| --- | --- | --- | --- |
| `STORAGE_BACKEND` | Backend | `local` | `local` (SQLite) or `dynamodb` |
| `TABLE_NAME` | Backend | — | DynamoDB table name (required when `STORAGE_BACKEND=dynamodb`) |
| `AWS_REGION` | Backend | `ap-south-1` (deployed) | AWS region for DynamoDB client |
| `LOCAL_DB_PATH` | Backend | `backend/data/warmth_relay.db` | Path to local SQLite database file |
| `DYNAMODB_ENDPOINT_URL` | Backend | — | Optional endpoint URL for DynamoDB Local |
| `CORS_ALLOWED_ORIGIN` | Backend | `*` | Allowed origin for CORS response headers |
| `ENVIRONMENT` | Backend | `dev` | Deployment stage (`dev`, `staging`, `prod`) |
| `PORT` | Backend | `8000` | Port for `backend/local_server.py` |
| `VITE_API_BASE_URL` | Frontend | unset (uses Vite proxy) | Deployed API Gateway base URL for production build |

---

## Running Frontend and Backend Locally

In two terminals:

```bash
# Terminal 1 — Local Python API server (http://localhost:8000)
make dev-backend

# Terminal 2 — Vite React dev server (http://localhost:5173)
make dev-frontend
```

---

## Running Automated Tests

```bash
# Backend test suite (matching, workflow, DynamoDB transactions & wire format)
pytest -v backend/tests

# Frontend TypeScript check and production build
cd frontend && npm run build
```

---

## AWS Deployment Instructions (SAM)

### Required AWS Permissions

The deploying IAM principal needs permissions to manage CloudFormation stacks, S3 artifacts/static site bucket, IAM roles (`CAPABILITY_IAM`), Lambda functions, API Gateway HTTP APIs, and DynamoDB tables.

### 1. Deploy Backend (SAM)

```bash
sam validate --template template.yaml
sam build
sam deploy --guided   # Set region to ap-south-1, stack name, Environment, CorsAllowedOrigin
```

For subsequent deployments:

```bash
sam build && sam deploy
```

### 2. Deploy Frontend (Amazon S3)

Build with your deployed API Gateway URL, then sync `frontend/dist/` to your S3 bucket:

```bash
cd frontend
VITE_API_BASE_URL="https://<api-id>.execute-api.ap-south-1.amazonaws.com/dev" npm run build
aws s3 sync dist/ s3://<your-frontend-bucket> --delete --region ap-south-1
```

---

## DynamoDB Demo Data Seeding Instructions

Seed synthetic demo records (`is_demo=True`) into the deployed DynamoDB table:

```bash
# Initial seed (skips if demo data already exists)
STORAGE_BACKEND=dynamodb TABLE_NAME=WarmthRelay-dev AWS_REGION=ap-south-1 python3 backend/scripts/seed.py

# Reset demo data only (preserves real non-demo records) and re-seed
STORAGE_BACKEND=dynamodb TABLE_NAME=WarmthRelay-dev AWS_REGION=ap-south-1 python3 backend/scripts/seed.py --reset
```

---

## API Endpoint Documentation

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Health check and supported categories/urgencies |
| `GET` | `/api/dashboard` | KPIs, urgent requests, top matches, recent activity |
| `GET` | `/api/impact` | Impact summary by category, shelter, collection point, volunteer |
| `GET` | `/api/activity` | Recent activity log (`?limit=25`, max `100`) |
| `GET` | `/api/collection-points` | List collection points (`?include_inactive=true`) |
| `POST` | `/api/collection-points` | Create a collection point |
| `GET` | `/api/collection-points/{cp_id}` | Get a collection point by ID |
| `PATCH` / `PUT` | `/api/collection-points/{cp_id}` | Update a collection point |
| `GET` | `/api/inventory` | List inventory items (`?category=&collection_point_id=`) |
| `POST` | `/api/inventory` | Create an inventory listing |
| `PATCH` / `PUT` | `/api/inventory/{item_id}` | Update inventory quantity, metadata, or active status |
| `GET` | `/api/shelters` | List shelters with request statistics |
| `POST` | `/api/shelters` | Register a shelter |
| `GET` | `/api/requests` | List shelter requests (`?status=&urgency=&category=`) |
| `POST` | `/api/requests` | Create a shelter request |
| `PATCH` / `PUT` | `/api/requests/{request_id}` | Update or close a shelter request |
| `GET` | `/api/matching` | Run deterministic matcher (`?include_covered=true`) |
| `POST` | `/api/matching/allocate` | Create Pending delivery tasks from a match |
| `GET` | `/api/volunteers` | List volunteers with delivery stats |
| `POST` | `/api/volunteers` | Register a volunteer |
| `GET` | `/api/deliveries` | List deliveries (`?status=&volunteer_id=`) |
| `POST` | `/api/deliveries` | Create a Pending delivery task |
| `POST` | `/api/deliveries/{delivery_id}/claim` | Claim a Pending delivery and reserve stock |
| `POST` | `/api/deliveries/{delivery_id}/pickup` | Mark a Claimed delivery as Picked Up |
| `POST` | `/api/deliveries/{delivery_id}/deliver` | Confirm delivery and finalize stock counts |
| `POST` | `/api/deliveries/{delivery_id}/cancel` | Cancel Pending/Claimed delivery (releases reserved stock) |

---

## Security Considerations and Known Limitations

- **No authentication or authorization:** The current demo API Gateway HTTP API has no authorizer configured and is unauthenticated. Use **synthetic demo data only** on public deployments.
- **Permissive default CORS:** `template.yaml` and `backend/src/warmth_relay/config.py` default `CorsAllowedOrigin` to `*`. Restrict this to your frontend origin (for example, your CloudFront or S3 domain) in production.
- **Public S3 static website bucket:** `FrontendBucket` allows public `s3:GetObject` access to serve the static React bundle directly over HTTP.
- **No automated rate limiting or WAF:** API Gateway uses default throttling settings.
- **DynamoDB scans for cleanup:** `clear_demo_data()` scans the table to remove `is_demo` records, which is intended for small demo datasets only.

**Recommended production hardening:**
1. Add an Amazon Cognito JWT authorizer to API Gateway with role-based access control (coordinator, volunteer, shelter).
2. Serve the S3 frontend privately through Amazon CloudFront with Origin Access Control (OAC) and HTTPS, then restrict `CorsAllowedOrigin` to that origin.
3. Configure API Gateway throttling limits and attach AWS WAF rules for public-facing traffic.
4. Enable structured CloudWatch alarms and request logging.

---

## Future Improvements

- Add Amazon Cognito authentication and role-based access control (coordinator vs volunteer vs shelter).
- Add CloudFront + HTTPS custom domain for the S3-hosted frontend.
- Add geospatial distance weighting to the matching engine to minimize travel distance.
- Add SMS/email notifications via Amazon SNS/SES when urgent requests are matched.
- Add structured observability dashboards and alarms in Amazon CloudWatch.

---

## Contribution Guidelines

1. Fork the repository and create a feature branch from `main`.
2. Keep changes focused and add `pytest` coverage for backend logic changes.
3. Run `pytest -v backend/tests` and `cd frontend && npm run build` before opening a pull request.
4. Never commit `.env` files, `samconfig.toml`, credentials, or build artifacts.

---

## License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for full details.
