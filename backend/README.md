# PharmNetix backend

FastAPI modular monolith. See the root README for the full setup.

```bash
uv sync                 # install Python 3.12 + dependencies into .venv
uv run pytest           # tests
uv run ruff check .     # lint
uv run ruff format .    # format
uv run mypy app         # type check
uv run alembic upgrade head            # apply migrations (needs the db running)
uv run uvicorn app.main:app --reload   # dev server on http://localhost:8000/api/v1/docs
```

Layout: `app/core` (config, db, errors, logging), `app/modules/<name>` (router, schemas, service,
repository, models), `alembic/versions` (migrations), `tests/`.
