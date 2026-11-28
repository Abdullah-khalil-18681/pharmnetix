from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.modules.auth.admin_service import UserAdminService
from app.modules.auth.deps import (
    AuthServiceDep,
    ClientDep,
    CurrentUser,
    SessionDep,
    SettingsDep,
    require_permission,
)
from app.modules.auth.models import User
from app.modules.auth.permissions import P
from app.modules.auth.schemas import (
    LoginIn,
    MeOut,
    PasswordChangeIn,
    PasswordResetIn,
    PermissionOut,
    RoleOut,
    RolePermissionsIn,
    UserCreateIn,
    UserOut,
    UserUpdateIn,
)

UserManager = Annotated[User, Depends(require_permission(P.USERS_MANAGE))]


def get_admin_service(session: SessionDep) -> UserAdminService:
    return UserAdminService(session)


AdminServiceDep = Annotated[UserAdminService, Depends(get_admin_service)]


# ---- sign-in -------------------------------------------------------------------------------

auth_router = APIRouter(prefix="/auth", tags=["auth"])


@auth_router.post("/login", response_model=MeOut)
async def login(
    body: LoginIn, response: Response, svc: AuthServiceDep, settings: SettingsDep, client: ClientDep
) -> MeOut:
    user, token = await svc.login(body.username, body.password, client)
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_max_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )
    return MeOut.from_user(user)


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    user: CurrentUser,
    svc: AuthServiceDep,
    settings: SettingsDep,
    client: ClientDep,
) -> None:
    await svc.logout(request.cookies[settings.session_cookie_name], user, client)
    response.delete_cookie(settings.session_cookie_name, path="/")


@auth_router.get("/me", response_model=MeOut)
async def me(user: CurrentUser) -> MeOut:
    return MeOut.from_user(user)


@auth_router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    body: PasswordChangeIn,
    request: Request,
    user: CurrentUser,
    svc: AuthServiceDep,
    settings: SettingsDep,
    client: ClientDep,
) -> None:
    token = request.cookies[settings.session_cookie_name]
    await svc.change_password(user, body.current_password, body.new_password, token, client)


# ---- staff users (owner) -------------------------------------------------------------------

users_router = APIRouter(prefix="/users", tags=["users"])


@users_router.get("", response_model=list[UserOut])
async def list_users(_: UserManager, svc: AdminServiceDep) -> list[UserOut]:
    return [UserOut.model_validate(u) for u in await svc.list_users()]


@users_router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: UserCreateIn, actor: UserManager, svc: AdminServiceDep, client: ClientDep
) -> UserOut:
    return UserOut.model_validate(await svc.create_user(actor, body, client))


@users_router.get("/{user_id}", response_model=UserOut)
async def get_user(user_id: int, _: UserManager, svc: AdminServiceDep) -> UserOut:
    return UserOut.model_validate(await svc.get_user(user_id))


@users_router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: int, body: UserUpdateIn, actor: UserManager, svc: AdminServiceDep, client: ClientDep
) -> UserOut:
    return UserOut.model_validate(await svc.update_user(actor, user_id, body, client))


@users_router.post("/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(
    user_id: int,
    body: PasswordResetIn,
    actor: UserManager,
    svc: AdminServiceDep,
    client: ClientDep,
) -> None:
    await svc.reset_password(actor, user_id, body.new_password, client)


# ---- roles and permissions (owner) ---------------------------------------------------------

roles_router = APIRouter(tags=["roles"])


@roles_router.get("/roles", response_model=list[RoleOut])
async def list_roles(_: UserManager, svc: AdminServiceDep) -> list[RoleOut]:
    return [RoleOut.from_role(r) for r in await svc.list_roles()]


@roles_router.put("/roles/{role_code}/permissions", response_model=RoleOut)
async def set_role_permissions(
    role_code: str,
    body: RolePermissionsIn,
    actor: UserManager,
    svc: AdminServiceDep,
    client: ClientDep,
) -> RoleOut:
    role = await svc.set_role_permissions(actor, role_code, body.permissions, client)
    return RoleOut.from_role(role)


@roles_router.get("/permissions", response_model=list[PermissionOut])
async def list_permissions(_: UserManager, svc: AdminServiceDep) -> list[PermissionOut]:
    return [PermissionOut.model_validate(p) for p in await svc.list_permissions()]
