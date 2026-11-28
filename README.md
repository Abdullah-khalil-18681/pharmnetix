# PharmNetix

AI-enhanced pharmacy management and e-commerce platform with automated invoice processing.
Final Year Project, BS Computer Science, Lahore Garrison University.

- Requirements: `PharmNetix_SRS (1).docx`, proposal: `PharmNetix_Proposal_Document.docx`
- Engineering handbook and ticket backlog (PNX-###): https://claude.ai/artifact/71FzYCpRuFLqkSKdx3LfSW

## Repository layout

```text
backend/   FastAPI API (Python 3.12, SQLAlchemy, Alembic)
infra/     Docker Compose stack
apps/      React front ends: admin (done: sign-in, users, roles, audit); store - later
packages/  ui (design system), api-client (typed client generated from OpenAPI)
docs/      ADRs, meeting notes, traceability matrix - coming next
```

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
