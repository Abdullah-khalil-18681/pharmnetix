from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from app.modules.auth.models import Role, User


def _normalise_username(value: object) -> object:
    # Runs before the pattern check, so " Sara.K " is accepted as "sara.k".
    return value.strip().lower() if isinstance(value, str) else value


Username = Annotated[
    str,
    BeforeValidator(_normalise_username),
    StringConstraints(pattern=r"^[a-z0-9._-]{3,50}$"),
]
NewPassword = Annotated[str, StringConstraints(min_length=8, max_length=128)]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class LoginIn(BaseModel):
    # No format rules here: a format error would hint at which usernames are valid.
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


class RoleRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    name: str


class MeOut(BaseModel):
    id: int
    username: str
    full_name: str
    role: RoleRef
    permissions: list[str]

    @classmethod
    def from_user(cls, user: User) -> "MeOut":
        return cls(
            id=user.id,
            username=user.username,
            full_name=user.full_name,
            role=RoleRef.model_validate(user.role),
            permissions=sorted(user.permission_codes),
        )


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: NewPassword


class UserCreateIn(BaseModel):
    username: Username
    full_name: FullName
    role: str
    password: NewPassword


class UserUpdateIn(BaseModel):
    full_name: FullName | None = None
    role: str | None = None
    is_active: bool | None = None


class PasswordResetIn(BaseModel):
    new_password: NewPassword


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    full_name: str
    role: RoleRef
    is_active: bool
    locked_until: datetime | None
    last_login_at: datetime | None
    created_at: datetime


class PermissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    description: str


class RoleOut(BaseModel):
    code: str
    name: str
    permissions: list[str]

    @classmethod
    def from_role(cls, role: Role) -> "RoleOut":
        return cls(code=role.code, name=role.name, permissions=[p.code for p in role.permissions])


class RolePermissionsIn(BaseModel):
    permissions: list[str]
