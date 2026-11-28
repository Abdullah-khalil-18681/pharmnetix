from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog
from app.modules.auth.models import Role, User
from app.modules.auth.security import hash_password

PASSWORD = "Str0ng-pass!"


async def create_user(
    session: AsyncSession,
    username: str,
    role_code: str,
    *,
    password: str = PASSWORD,
    is_active: bool = True,
) -> User:
    role = await session.scalar(select(Role).where(Role.code == role_code))
    assert role is not None, f"unknown role {role_code}"
    user = User(
        username=username,
        full_name=username.replace("_", " ").title(),
        password_hash=hash_password(password),
        role=role,
        is_active=is_active,
    )
    session.add(user)
    await session.commit()
    return user


async def login(client: AsyncClient, username: str, password: str = PASSWORD) -> None:
    res = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text


async def audit_actions(session: AsyncSession) -> list[str]:
    rows = await session.scalars(select(AuditLog.action).order_by(AuditLog.id))
    return list(rows.all())
