# PharmNetix

AI-enhanced pharmacy management and e-commerce platform with automated invoice processing.
Final Year Project, BS Computer Science, Lahore Garrison University.

- Requirements: `PharmNetix_SRS (1).docx`, proposal: `PharmNetix_Proposal_Document.docx`
- Engineering handbook and ticket backlog (PNX-###): https://claude.ai/artifact/71FzYCpRuFLqkSKdx3LfSW

## Repository layout

```text
backend/   FastAPI API (Python 3.12, SQLAlchemy, Alembic)
infra/     Docker Compose stack
apps/      React front ends: admin portal (staff); customer store - later
packages/  ui (design system), api-client (typed client generated from OpenAPI)
ai/        AI spikes and benchmarks (invoice reading); datasets stay local, never committed
docs/      ADRs (architecture decisions)
setup.ps1  one-time setup for Windows   (setup.sh for macOS/Linux)
```

## What works so far

- Staff sign-in, roles and permissions, audit log, settings
- Catalogue: products, units, per-pack prices, barcodes, CSV import, verified medicine info
- Suppliers
- Inventory: batches with expiry, append-only stock ledger, stock counts, write-offs, supplier returns
- Supplier invoices: photograph with phone or webcam, OCR (Tesseract), review, confirm into stock
- Point of sale: counter with FEFO batches, MRP cap, discount and controlled-medicine approvals,
  receipts (80 mm), held bills, returns, daily till closing

## Quick start on a new machine

Windows 10/11 (PowerShell). Installs Git, Node.js LTS, uv and Docker Desktop if missing:

```powershell
git clone <repo-url> pharmnetix
cd pharmnetix
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

macOS / Linux (install Git, Node.js 22, uv and Docker first; the script checks them):

```bash
./setup.sh
```

The script installs the packages, starts PostgreSQL, Redis and the API in Docker, runs the
database migrations and offers to create the first owner account. If Docker Desktop was just
installed, restart Windows, open Docker Desktop once, and run the script again.

Then run `npm run dev:admin` and open http://localhost:5173.

The dev database password is a local-only default (the ports are bound to 127.0.0.1). For any
shared or deployed server, copy `infra/.env.example` to `infra/.env` and set real values;
`.env` files are never committed.

## Prerequisites

Git, Docker Desktop (WSL2 backend), Node.js LTS, and [uv](https://docs.astral.sh/uv/).

## Run the stack

```bash
docker compose -f infra/docker-compose.yml up -d --build
curl http://localhost:8000/api/v1/ready     # {"status":"ready","checks":{"database":"up"}}
```

API docs: http://localhost:8000/api/v1/docs

## Backend development

```bash
cd backend
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run mypy app
```

## First owner account

```bash
cd infra
docker compose exec api python -m app.cli create-owner --username owner --full-name "Your Name"
```

## Admin portal (React)

```bash
npm install            # once, at the repo root
npm run dev:admin      # http://localhost:5173 (proxies /api to the backend on :8000)
npm run gen:api        # regenerate API types after backend changes (API must be running)
npm run typecheck && npm run lint && npm test && npm run build
```

Design system lives in `packages/ui` (glassmorphism tokens, components, motion presets).
Screens use only these shared pieces so every page looks and moves the same way.

## Conventions

Branch per ticket (`feat/PNX-027-product-api`), Conventional Commits, PR reviewed by the other
developer, CI green before merge. Full rules: handbook section 7.
