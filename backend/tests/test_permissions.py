"""Server-side permission checks (REQ-AUTH-03, REQ-AUTH-04)."""

import re

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.permissions import DEFAULT_ROLE_PERMISSIONS, P
from tests.conftest import ClientFactory
from tests.factories import audit_actions, create_user, login

# Routes anyone may call without signing in. Everything else must answer 401 to strangers.
PUBLIC_ROUTES = {
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/ready"),
    ("POST", "/api/v1/auth/login"),
}


async def test_every_non_public_route_requires_sign_in(
    db_app: FastAPI, db_client: AsyncClient
) -> None:
    """Walks every documented route; any new route reachable without sign-in fails here."""
    checked = 0
    for route_path, operations in db_app.openapi()["paths"].items():
        path = re.sub(r"\{[^}]+\}", "1", route_path)
        for method in operations:
            if (method.upper(), route_path) in PUBLIC_ROUTES:
                continue
            res = await db_client.request(method.upper(), path, json={})
            assert res.status_code == 401, f"{method} {route_path} answered {res.status_code}"
            checked += 1
    assert checked >= 10


CASES = [
    ("GET", "/api/v1/users", None, P.USERS_MANAGE),
    ("GET", "/api/v1/roles", None, P.USERS_MANAGE),
    ("GET", "/api/v1/permissions", None, P.USERS_MANAGE),
    (
        "PUT",
        "/api/v1/roles/cashier/permissions",
        {"permissions": ["orders.fulfil", "pos.sell", "reports.own_sales"]},
        P.USERS_MANAGE,
    ),
    ("GET", "/api/v1/audit", None, P.AUDIT_VIEW),
]


@pytest.mark.parametrize("role", sorted(DEFAULT_ROLE_PERMISSIONS))
@pytest.mark.parametrize(("method", "path", "body", "needed"), CASES)
async def test_default_permission_matrix(
    db_session: AsyncSession,
    db_client: AsyncClient,
    role: str,
    method: str,
    path: str,
    body: dict[str, object] | None,
    needed: P,
) -> None:
    await create_user(db_session, f"u_{role}", role)
    await login(db_client, f"u_{role}")

    res = await db_client.request(method, path, json=body)

    if needed in DEFAULT_ROLE_PERMISSIONS[role]:
        assert res.status_code == 200, res.text
    else:
        assert res.status_code == 403
        assert res.json()["error"]["code"] == "permission_denied"
        assert "auth.permission_denied" in await audit_actions(db_session)


async def test_permission_change_applies_on_next_request(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    await create_user(db_session, "boss", "owner")
    await create_user(db_session, "counter", "cashier")
    owner, cashier = await make_client(), await make_client()
    await login(owner, "boss")
    await login(cashier, "counter")

    assert (await cashier.get("/api/v1/audit")).status_code == 403

    res = await owner.put(
        "/api/v1/roles/cashier/permissions",
        json={"permissions": ["pos.sell", "orders.fulfil", "reports.own_sales", "audit.view"]},
    )
    assert res.status_code == 200

    assert (await cashier.get("/api/v1/audit")).status_code == 200  # no restart needed
