# TradeNexus

Production-grade trade analytics backend (FastAPI + SQLAlchemy + PostgreSQL) for ingesting and analyzing bilateral trade flows.

## What it covers
- **Auth & RBAC**: JWT bearer auth, roles (`ADMIN`, `ANALYST`). Admin ingests; analysts/admins query analytics.
- **Ingestion pipeline**: batch ingestion endpoint with per-row validation, row-level reject reporting, idempotent batch IDs, and ingestion job audit trail (rows read/inserted/rejected, status, errors).
- **Reference data**: countries and HS (harmonized system) codes with search/filter.
- **Analytics (SQL, reproducible)**:
  - top trading partners by value/quantity
  - year-over-year (YoY) growth by reporter + HS code
  - HS code share of reporter exports/imports
  - anomaly flags (YoY spikes/drops above threshold, including new flows)
- **Controls**: structured JSON logs, request IDs, rate limiting, consistent error envelope, `/healthz` + `/healthz/ready`.

## Data & provenance (important)
The seeded dataset is a **synthetic sample modeled on the UN Comtrade schema** (fields: year, month, reporter, partner, HS code, flow, trade value USD, quantity kg). It is deterministically generated for demo/portfolio use and is **NOT real UN Comtrade data**. The ingestion API accepts the same schema-shaped records so it can be pointed at a real Comtrade export.

## API (v1)
- `POST /api/v1/auth/login`, `POST /api/v1/auth/register` (admin), `GET /api/v1/auth/me`
- `POST /api/v1/ingest` (admin) — batch ingest with validation + job record
- `GET /api/v1/ingest/jobs`, `GET /api/v1/ingest/jobs/{batch_id}`
- `GET /api/v1/countries`, `GET /api/v1/hs-codes`
- `GET /api/v1/trade-records` (filters: year, flow, reporter, partner, hs)
- `GET /api/v1/analytics/top-partners?year=&reporter=&flow=`
- `GET /api/v1/analytics/yoy?reporter=&hs=&flow=`
- `GET /api/v1/analytics/hs-share?year=&reporter=&flow=`
- `GET /api/v1/analytics/anomalies?year=&reporter=&flow=&threshold_pct=`
- Ops: `GET /healthz`, `GET /healthz/ready`

## Run locally (SQLite quickstart)
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
python scripts/seed.py          # loads synthetic Comtrade-schema sample (~5760 rows)
uvicorn app.main:app --reload    # http://localhost:8000/docs
```

## Run with Docker (PostgreSQL)
```bash
docker compose up --build
```

## Tests
```bash
pytest -q
```

## Demo credentials (seed)
- admin@tradenexus.example.com / Admin@12345
- analyst@tradenexus.example.com / Analyst@12345

## Design notes
- Normalized schema: countries, hs_codes, trade_records, ingestion_jobs, users, audit_logs; uniqueness constraint prevents duplicate trade rows per batch.
- Analytics computed in SQL for reproducibility (aggregations / YoY / share CTEs).
- Ingestion validates rows, isolates bad rows (reported, not silently dropped), and records a job audit row.
