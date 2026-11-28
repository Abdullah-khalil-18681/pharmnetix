"""Test fixtures.

Database tests run against a separate `pharmnetix_test` database (needs the Compose `db`
service). It is dropped and rebuilt from the migrations once per test run, so every run also
proves the migrations work from scratch. Each test runs inside a transaction that is rolled back
afterwards; `session.commit()` in app code only releases a savepoint.
"""

import asyncio
import os
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.core.db import get_session
from app.main import create_app

if sys.platform == "win32":
    # psycopg async needs a selector loop on Windows (see app/core/aio.py).
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

BACKEND_DIR = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL = os.environ.get(
    "PNX_TEST_DATABASE_URL",
    "postgresql+psycopg://pharmnetix:pharmnetix@127.0.0.1:5432/pharmnetix_test",
)

ClientFactory = Callable[[], Awaitable[AsyncClient]]


@pytest.fixture
def settings() -> Settings:
    return Settings(environment="test", log_level="WARNING", database_url=TEST_DATABASE_URL)


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """Client for tests that do not need the database."""
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


# ---- database ----------------------------------------------------------------------------


def _recreate_database(url: str) -> None:
    u = make_url(url)
    admin_dsn = (
        f"host={u.host} port={u.port or 5432} user={u.username} "
        f"password={u.password} dbname=postgres"
    )
    with psycopg.connect(admin_dsn, autocommit=True, connect_timeout=5) as conn:
        name = sql.Identifier(u.database or "")
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(name))


@pytest.fixture(scope="session")
def migrated_db() -> str:
    try:
        _recreate_database(TEST_DATABASE_URL)
    except psycopg.OperationalError as exc:
        pytest.fail(
            "Test database unreachable. Start it with "
            "'docker compose -f infra/docker-compose.yml up -d db'.\n" + str(exc),
            pytrace=False,
        )
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    command.upgrade(cfg, "head")
    return TEST_DATABASE_URL


@pytest.fixture
async def db_session(migrated_db: str) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(migrated_db, poolclass=NullPool)
    async with engine.connect() as conn:
        outer = await conn.begin()
        session = AsyncSession(
            bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        try:
            yield session
        finally:
            await session.close()
            await outer.rollback()
    await engine.dispose()


@pytest.fixture
def db_app(settings: Settings, db_session: AsyncSession) -> FastAPI:
    app = create_app(settings)

    async def _session() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_session] = _session
    return app


@pytest.fixture
async def make_client(db_app: FastAPI) -> AsyncIterator[ClientFactory]:
    """Factory for independent browser-like clients (each keeps its own cookies)."""
    async with AsyncExitStack() as stack:

        async def factory() -> AsyncClient:
            transport = ASGITransport(app=db_app, raise_app_exceptions=False)
            return await stack.enter_async_context(
                AsyncClient(transport=transport, base_url="http://test")
            )

        yield factory


@pytest.fixture
async def db_client(make_client: ClientFactory) -> AsyncClient:
    return await make_client()
