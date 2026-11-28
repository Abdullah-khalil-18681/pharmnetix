"""Owner administration of staff users and role permissions (REQ-AUTH-01, 03, REQ-ADM-01).

Safety rules enforced here (not only in the UI):
- nobody can deactivate themselves or change their own role;
- there is always at least one active owner;
- the owner role always keeps `users.manage`, so the system cannot be locked out.
"""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.modules.audit import service as audit
from app.modules.auth.models import Permission, Role, User, UserSession
from app.modules.auth.permissions import ROLE_OWNER, P
from app.modules.auth.schemas import UserCreateIn, UserUpdateIn
from app.modules.auth.security import hash_password
from app.modules.auth.service import ClientInfo


def user_snapshot(user: User) -> dict[str, Any]:
    """What the audit log stores about a user. Never includes the password hash."""
    return {
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role.code,
        "is_active": user.is_active,
    }


class UserAdminService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ---- users -------------------------------------------------------------------------------

    async def list_users(self) -> Sequence[User]:
        rows = await self.session.scalars(select(User).order_by(User.username))
        return rows.unique().all()

    async def get_user(self, user_id: int) -> User:
        user = await self.session.get(User, user_id)
        if user is None:
            raise NotFoundError("User not found.")
        return user

    async def create_user(self, actor: User, data: UserCreateIn, client: ClientInfo) -> User:
        if await self.session.scalar(select(User.id).where(User.username == data.username)):
            raise ConflictError("That username is already taken.")
        role = await self._role_for_assignment(data.role)
        user = User(
            username=data.username,
            full_name=data.full_name,
            password_hash=hash_password(data.password),
            role=role,
        )
        self.session.add(user)
        await self.session.flush()
        await audit.record(
            self.session,
            action="user.created",
            entity="user",
            entity_id=str(user.id),
            actor_id=actor.id,
            after=user_snapshot(user),
            ip=client.ip,
        )
        await self.session.commit()
        return user

    async def update_user(
        self, actor: User, user_id: int, data: UserUpdateIn, client: ClientInfo
    ) -> User:
        user = await self.get_user(user_id)
        before = user_snapshot(user)
        was_active_owner = user.is_active and user.role.code == ROLE_OWNER

        role_change = data.role is not None and data.role != user.role.code
        deactivating = data.is_active is False and user.is_active

        if (role_change or deactivating) and user.id == actor.id:
            raise BusinessRuleError("You cannot change your own role or deactivate yourself.")
        if (role_change or deactivating) and was_active_owner:
            await self._ensure_another_active_owner(user)

        if data.full_name is not None:
            user.full_name = data.full_name
        if role_change:
            assert data.role is not None
            user.role = await self._role_for_assignment(data.role)
        if data.is_active is not None and data.is_active != user.is_active:
            user.is_active = data.is_active
            if deactivating:
                await self._end_sessions(user)
            else:
                user.failed_attempts = 0
                user.locked_until = None

        after = user_snapshot(user)
        if after != before:
            await audit.record(
                self.session,
                action="user.updated",
                entity="user",
                entity_id=str(user.id),
                actor_id=actor.id,
                before=before,
                after=after,
                ip=client.ip,
            )
        await self.session.commit()
        return user

    async def reset_password(
        self, actor: User, user_id: int, new_password: str, client: ClientInfo
    ) -> None:
        """Owner sets a new password for a staff member who forgot theirs; unlocks the account."""
        user = await self.get_user(user_id)
        user.password_hash = hash_password(new_password)
        user.failed_attempts = 0
        user.locked_until = None
        await self._end_sessions(user)
        await audit.record(
            self.session,
            action="user.password_reset",
            entity="user",
            entity_id=str(user.id),
            actor_id=actor.id,
            ip=client.ip,
        )
        await self.session.commit()

    async def _ensure_another_active_owner(self, user: User) -> None:
        others = await self.session.scalar(
            select(func.count())
            .select_from(User)
            .join(Role)
            .where(Role.code == ROLE_OWNER, User.is_active.is_(True), User.id != user.id)
        )
        if not others:
            raise BusinessRuleError("There must always be at least one active owner.")

    async def _end_sessions(self, user: User) -> None:
        await self.session.execute(delete(UserSession).where(UserSession.user_id == user.id))

    async def _role_for_assignment(self, code: str) -> Role:
        role = await self.session.scalar(select(Role).where(Role.code == code))
        if role is None:
            raise BusinessRuleError(
                "Unknown role.", details=[{"field": "role", "issue": f"no role '{code}'"}]
            )
        return role

    # ---- roles and permissions ---------------------------------------------------------------

    async def list_roles(self) -> Sequence[Role]:
        rows = await self.session.scalars(select(Role).order_by(Role.id))
        return rows.all()

    async def list_permissions(self) -> Sequence[Permission]:
        rows = await self.session.scalars(select(Permission).order_by(Permission.code))
        return rows.all()

    async def set_role_permissions(
        self, actor: User, role_code: str, codes: list[str], client: ClientInfo
    ) -> Role:
        """Replace a role's permissions. Takes effect on the role's users' next request."""
        role = await self.session.scalar(select(Role).where(Role.code == role_code))
        if role is None:
            raise NotFoundError("Role not found.")

        wanted = set(codes)
        found = (
            await self.session.scalars(select(Permission).where(Permission.code.in_(wanted)))
        ).all()
        unknown = sorted(wanted - {p.code for p in found})
        if unknown:
            raise BusinessRuleError(
                "Some permissions do not exist.",
                details=[{"field": "permissions", "issue": f"unknown: {c}"} for c in unknown],
            )
        if role.code == ROLE_OWNER and P.USERS_MANAGE not in wanted:
            raise BusinessRuleError("The owner role must keep the permission to manage users.")

        before = [p.code for p in role.permissions]
        role.permissions = sorted(found, key=lambda p: p.code)
        after = [p.code for p in role.permissions]
        if after != before:
            await audit.record(
                self.session,
                action="role.permissions_updated",
                entity="role",
                entity_id=role.code,
                actor_id=actor.id,
                before={"permissions": before},
                after={"permissions": after},
                ip=client.ip,
            )
        await self.session.commit()
        return role
