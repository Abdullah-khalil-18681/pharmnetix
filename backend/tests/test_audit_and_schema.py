"""Audit log immutability (REQ-ADM-04, BR-11) and schema/migration consistency."""

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import alembic_include_object
from app.models import Base
from app.modules.auth.models import Role
from app.modules.auth.permissions import DEFAULT_ROLE_PERMISSIONS, P
from tests.factories import create_user, login


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_log SET action = 'tampered'",
        "DELETE FROM audit_log",
        "TRUNCATE audit_log",
    ],
)
async def test_audit_log_cannot_be_changed(db_session: AsyncSession, statement: str) -> None:
    await create_user(db_session, "someone", "cashier")
    await db_session.execute(
        text("INSERT INTO audit_log (action, entity) VALUES ('test.entry', 'test')")
    )
    await db_session.commit()

    with pytest.raises(DBAPIError, match="append-only"):
        async with db_session.begin_nested():
            await db_session.execute(text(statement))


async def test_audit_search_filters(db_session: AsyncSession, db_client: AsyncClient) -> None:
    await create_user(db_session, "auditor", "owner")
    await login(db_client, "auditor")
    await db_client.post("/api/v1/auth/login", json={"username": "x", "password": "y"})

    res = await db_client.get("/api/v1/audit", params={"action": "auth.login"})
    assert res.status_code == 200
    page = res.json()
    assert page["total"] == 1
    assert page["items"][0]["actor_username"] == "auditor"
    assert page["items"][0]["request_id"]


async def test_models_match_migrations(db_session: AsyncSession) -> None:
    conn = await db_session.connection()
    diff = await conn.run_sync(
        lambda sync_conn: compare_metadata(
            MigrationContext.configure(
                sync_conn,
                opts={"compare_type": True, "include_object": alembic_include_object},
            ),
            Base.metadata,
        )
    )
    assert diff == [], f"models and migrations disagree: {diff}"


async def test_seeded_permissions_match_code(db_session: AsyncSession) -> None:
    roles = (await db_session.scalars(select(Role))).all()
    seeded = {r.code: {p.code for p in r.permissions} for r in roles}
    expected = {code: {str(p) for p in perms} for code, perms in DEFAULT_ROLE_PERMISSIONS.items()}
    assert seeded == expected

    db_codes = set((await db_session.scalars(text("SELECT code FROM permissions"))).all())
    assert db_codes == {str(p) for p in P}


async def test_constraint_names_follow_convention(db_session: AsyncSession) -> None:
    """Guards against the naming convention being applied twice (ck_x_ck_x_...)."""
    doubled = (
        await db_session.scalars(
            text("SELECT conname FROM pg_constraint WHERE conname ~ '^(ck|uq|fk|pk)_.*_\1_'")
        )
    ).all()
    assert doubled == []
    names = set((await db_session.scalars(text("SELECT conname FROM pg_constraint"))).all())
    assert {"ck_products_active_needs_price", "ck_product_units_factor_gt_1"} <= names
