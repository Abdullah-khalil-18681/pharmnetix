"""FastAPI dependencies for authentication and server-side permission checks (REQ-AUTH-04).

Every non-public route must declare one of:
    user: CurrentUser                                           # any signed-in staff member
    user: Annotated[User, Depends(require_permission(P.X))]    # a specific permission
A test walks all routes and fails if a new one is reachable without signing in.
"""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.core.errors import PermissionDeniedError
from app.modules.audit import service as audit
from app.modules.auth.models import User
from app.modules.auth.permissions import P
from app.modules.auth.service import AuthenticationError, AuthService, ClientInfo

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def client_info(request: Request) -> ClientInfo:
    return ClientInfo(
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


ClientDep = Annotated[ClientInfo, Depends(client_info)]


def get_auth_service(session: SessionDep, settings: SettingsDep) -> AuthService:
    return AuthService(session, settings)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


async def get_current_user(request: Request, svc: AuthServiceDep, settings: SettingsDep) -> User:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise AuthenticationError("Please sign in.")
    user = await svc.resolve(token)
    if user is None:
        raise AuthenticationError("Your session has ended. Please sign in again.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_permission(permission: P) -> Callable[..., Awaitable[User]]:
    async def checker(
        request: Request, user: CurrentUser, session: SessionDep, client: ClientDep
    ) -> User:
        if permission in user.permission_codes:
            return user
        await audit.record(
            session,
            action="auth.permission_denied",
            entity="route",
            entity_id=f"{request.method} {request.url.path}"[:120],
            actor_id=user.id,
            after={"permission": permission.value},
            ip=client.ip,
        )
        await session.commit()
        raise PermissionDeniedError("You do not have permission to do this.")

    return checker
