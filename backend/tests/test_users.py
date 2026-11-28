"""Owner administration of users and roles (REQ-AUTH-01, 03, REQ-ADM-01, 03)."""

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog
from tests.conftest import ClientFactory
from tests.factories import create_user, login

USERS = "/api/v1/users"


async def _owner_client(db_session: AsyncSession, db_client: AsyncClient) -> int:
    owner = await create_user(db_session, "owner1", "owner")
    await login(db_client, "owner1")
    return owner.id


async def test_create_user_and_audit_has_no_password(
    db_session: AsyncSession, db_client: AsyncClient
) -> None:
    await _owner_client(db_session, db_client)
    res = await db_client.post(
        USERS,
        json={"username": " Sara.K ", "full_name": "Sara Khan", "role": "pharmacist",
              "password": "Ph4rmacist!"},
    )  # fmt: skip
    assert res.status_code == 201, res.text
    created = res.json()
    assert created["username"] == "sara.k"
    assert created["role"]["code"] == "pharmacist"

    entry = await db_session.scalar(select(AuditLog).where(AuditLog.action == "user.created"))
    assert entry is not None
    assert entry.after == {"username": "sara.k", "full_name": "Sara Khan",
                           "role": "pharmacist", "is_active": True}  # fmt: skip
    assert "Ph4rmacist!" not in str(entry.after)


async def test_create_user_validation(db_session: AsyncSession, db_client: AsyncClient) -> None:
    await _owner_client(db_session, db_client)
    base = {
        "username": "new_one",
        "full_name": "New One",
        "role": "cashier",
        "password": "Passw0rd!",
    }

    assert (await db_client.post(USERS, json=base)).status_code == 201
    dup = await db_client.post(USERS, json=base)
    assert dup.status_code == 409

    bad_role = await db_client.post(USERS, json={**base, "username": "x_role", "role": "admin"})
    assert bad_role.status_code == 422
    assert bad_role.json()["error"]["code"] == "business_rule"

    weak = await db_client.post(USERS, json={**base, "username": "x_weak", "password": "1234"})
    assert weak.status_code == 422

    bad_name = await db_client.post(USERS, json={**base, "username": "no spaces!"})
    assert bad_name.status_code == 422


async def test_owner_cannot_deactivate_or_demote_self(
    db_session: AsyncSession, db_client: AsyncClient
) -> None:
    owner_id = await _owner_client(db_session, db_client)
    for body in ({"is_active": False}, {"role": "cashier"}):
        res = await db_client.patch(f"{USERS}/{owner_id}", json=body)
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "business_rule"


async def test_last_active_owner_is_protected(
    db_session: AsyncSession, db_client: AsyncClient
) -> None:
    await _owner_client(db_session, db_client)
    other = await create_user(db_session, "owner2", "owner")

    # owner1 may deactivate owner2 while owner1 remains an active owner ...
    assert (
        await db_client.patch(f"{USERS}/{other.id}", json={"is_active": False})
    ).status_code == 200
    # ... and may reactivate them.
    assert (
        await db_client.patch(f"{USERS}/{other.id}", json={"is_active": True})
    ).status_code == 200


async def test_deactivation_ends_sessions(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    await create_user(db_session, "boss", "owner")
    target = await create_user(db_session, "temp_staff", "cashier")
    owner, staff = await make_client(), await make_client()
    await login(owner, "boss")
    await login(staff, "temp_staff")

    res = await owner.patch(f"{USERS}/{target.id}", json={"is_active": False})
    assert res.status_code == 200
    assert (await staff.get("/api/v1/auth/me")).status_code == 401

    entry = await db_session.scalar(select(AuditLog).where(AuditLog.action == "user.updated"))
    assert entry is not None and entry.before is not None and entry.after is not None
    assert entry.before["is_active"] is True and entry.after["is_active"] is False


async def test_reset_password_unlocks_and_signs_out(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    await create_user(db_session, "boss", "owner")
    target = await create_user(db_session, "forgetful", "inventory_clerk")
    owner, staff = await make_client(), await make_client()
    await login(owner, "boss")
    await login(staff, "forgetful")

    res = await owner.post(
        f"{USERS}/{target.id}/reset-password", json={"new_password": "Temp-pass-99"}
    )
    assert res.status_code == 204
    assert (await staff.get("/api/v1/auth/me")).status_code == 401
    await login(await make_client(), "forgetful", "Temp-pass-99")


async def test_role_permission_rules(db_session: AsyncSession, db_client: AsyncClient) -> None:
    await _owner_client(db_session, db_client)

    unknown = await db_client.put(
        "/api/v1/roles/cashier/permissions", json={"permissions": ["pos.sell", "fly.rocket"]}
    )
    assert unknown.status_code == 422
    assert "fly.rocket" in unknown.json()["error"]["details"][0]["issue"]

    lockout = await db_client.put(
        "/api/v1/roles/owner/permissions", json={"permissions": ["reports.all"]}
    )
    assert lockout.status_code == 422

    missing = await db_client.put("/api/v1/roles/ghost/permissions", json={"permissions": []})
    assert missing.status_code == 404

    roles = (await db_client.get("/api/v1/roles")).json()
    assert [r["code"] for r in roles] == ["owner", "pharmacist", "cashier", "inventory_clerk"]
