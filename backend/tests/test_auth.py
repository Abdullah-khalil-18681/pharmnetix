"""Sign-in, sessions, lockout, logout and password change (REQ-AUTH-02, 05, 06, 08, 09)."""

from datetime import timedelta

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.modules.auth.models import User, UserSession
from app.modules.auth.service import LOGIN_FAILED
from tests.conftest import ClientFactory
from tests.factories import PASSWORD, audit_actions, create_user, login

LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"


async def test_login_sets_httponly_cookie_and_me_returns_permissions(
    db_session: AsyncSession, db_client: AsyncClient
) -> None:
    user = await create_user(db_session, "ayesha", "cashier")

    res = await db_client.post(LOGIN, json={"username": "Ayesha", "password": PASSWORD})
    assert res.status_code == 200
    cookie = res.headers["set-cookie"].lower()
    assert "pnx_session=" in cookie and "httponly" in cookie and "samesite=strict" in cookie

    me = (await db_client.get(ME)).json()
    assert me["username"] == "ayesha"
    assert me["role"]["code"] == "cashier"
    assert me["permissions"] == ["orders.fulfil", "pos.sell", "reports.own_sales"]

    stored = await db_session.scalar(select(UserSession).where(UserSession.user_id == user.id))
    assert stored is not None
    assert len(stored.token_hash) == 64  # only the hash is stored
    assert "auth.login" in await audit_actions(db_session)


async def test_password_hash_is_argon2id(db_session: AsyncSession) -> None:
    user = await create_user(db_session, "hash_check", "cashier")
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash


async def test_failures_share_one_generic_message(
    db_session: AsyncSession, db_client: AsyncClient
) -> None:
    await create_user(db_session, "bilal", "cashier")
    await create_user(db_session, "gone", "cashier", is_active=False)

    attempts = [
        {"username": "bilal", "password": "wrong-password"},
        {"username": "nobody", "password": "whatever-123"},
        {"username": "gone", "password": PASSWORD},
    ]
    for body in attempts:
        res = await db_client.post(LOGIN, json=body)
        assert res.status_code == 401
        assert res.json()["error"]["message"] == LOGIN_FAILED

    assert (await audit_actions(db_session)).count("auth.login_failed") == 3


async def test_lockout_after_five_failures_then_unlocks(
    db_session: AsyncSession, db_client: AsyncClient
) -> None:
    user = await create_user(db_session, "clerk1", "inventory_clerk")

    for _ in range(5):
        res = await db_client.post(LOGIN, json={"username": "clerk1", "password": "bad-guess-1"})
        assert res.status_code == 401

    # Locked: even the correct password is refused, with the same message.
    res = await db_client.post(LOGIN, json={"username": "clerk1", "password": PASSWORD})
    assert res.status_code == 401
    assert res.json()["error"]["message"] == LOGIN_FAILED
    await db_session.refresh(user)
    assert user.locked_until is not None
    assert "auth.account_locked" in await audit_actions(db_session)

    # After the lockout period the correct password works again.
    user.locked_until = utcnow() - timedelta(seconds=1)
    await db_session.commit()
    await login(db_client, "clerk1")


async def test_idle_session_expires(db_session: AsyncSession, db_client: AsyncClient) -> None:
    await create_user(db_session, "idle_user", "cashier")
    await login(db_client, "idle_user")
    assert (await db_client.get(ME)).status_code == 200

    sess = await db_session.scalar(select(UserSession))
    assert sess is not None
    sess.last_seen_at = utcnow() - timedelta(minutes=31)
    await db_session.commit()

    res = await db_client.get(ME)
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "not_authenticated"
    assert await db_session.scalar(select(UserSession)) is None


async def test_no_cookie_and_bad_cookie_are_rejected(db_client: AsyncClient) -> None:
    assert (await db_client.get(ME)).status_code == 401
    db_client.cookies.set("pnx_session", "forged-token")
    assert (await db_client.get(ME)).status_code == 401


async def test_logout_ends_session(db_session: AsyncSession, db_client: AsyncClient) -> None:
    await create_user(db_session, "leaver", "cashier")
    await login(db_client, "leaver")

    assert (await db_client.post("/api/v1/auth/logout")).status_code == 204
    assert (await db_client.get(ME)).status_code == 401
    assert "auth.logout" in await audit_actions(db_session)


async def test_change_password_signs_out_other_sessions(
    db_session: AsyncSession, make_client: ClientFactory
) -> None:
    await create_user(db_session, "pharma", "pharmacist")
    laptop, phone = await make_client(), await make_client()
    await login(laptop, "pharma")
    await login(phone, "pharma")

    res = await laptop.post(
        "/api/v1/auth/password",
        json={"current_password": "not-it-at-all", "new_password": "N3w-password!"},
    )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "invalid_current_password"

    res = await laptop.post(
        "/api/v1/auth/password",
        json={"current_password": PASSWORD, "new_password": "N3w-password!"},
    )
    assert res.status_code == 204
    assert (await laptop.get(ME)).status_code == 200  # this browser stays signed in
    assert (await phone.get(ME)).status_code == 401  # others are signed out

    fresh = await make_client()
    await login(fresh, "pharma", "N3w-password!")


async def test_short_new_password_rejected(
    db_session: AsyncSession, db_client: AsyncClient
) -> None:
    await create_user(db_session, "shorty", "cashier")
    await login(db_client, "shorty")
    res = await db_client.post(
        "/api/v1/auth/password", json={"current_password": PASSWORD, "new_password": "short"}
    )
    assert res.status_code == 422
    assert res.json()["error"]["details"][0]["field"] == "new_password"


async def test_successful_login_resets_failed_attempts(
    db_session: AsyncSession, db_client: AsyncClient
) -> None:
    user = await create_user(db_session, "typo", "cashier")
    await db_client.post(LOGIN, json={"username": "typo", "password": "oops-wrong"})
    await login(db_client, "typo")
    refreshed = await db_session.get(User, user.id)
    assert refreshed is not None
    await db_session.refresh(refreshed)
    assert refreshed.failed_attempts == 0
