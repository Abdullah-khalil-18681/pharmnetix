"""Database engine, session factory and declarative base.

Rules (Handbook section 5 and 7):
- Routers never touch the session directly; services decide when to commit, and commit a
  change together with its audit entry.
- Every schema change is an Alembic migration.
- Constraint names follow NAMING_CONVENTION so migrations are deterministic.
"""

from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    # Fetch server-generated values (ids, now() timestamps) with RETURNING on insert/update,
    # so async code never triggers an implicit lazy load afterwards.
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012 (SQLAlchemy types this attr)


def alembic_include_object(
    obj: object, name: str | None, type_: str, reflected: bool, compare_to: object
) -> bool:
    """Autogenerate filter: hand-written expression indexes (e.g. `*_trgm` GIN indexes for
    fuzzy search) exist only in migrations, so autogenerate must not propose dropping them."""
    return not (
        type_ == "index" and reflected and compare_to is None and (name or "").endswith("_trgm")
    )


@lru_cache
def get_engine() -> AsyncEngine:
    settings = get_settings()
    return create_async_engine(
        settings.database_url,
        echo=settings.database_echo,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=10,
        connect_args={"connect_timeout": settings.database_connect_timeout_s},
    )


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request, closed afterwards."""
    async with get_sessionmaker()() as session:
        yield session


async def dispose_engine() -> None:
    if get_engine.cache_info().currsize:
        await get_engine().dispose()
