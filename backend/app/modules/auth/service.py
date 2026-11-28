"""Sign-in, sessions, lockout and password change (REQ-AUTH-02, 05, 06, 08, 09)."""

from dataclasses import dataclass
from datetime import timedelta
from typing import NoReturn

from fastapi import status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, BusinessRuleError
from app.core.time import utcnow
from app.modules.audit import service as audit
from app.modules.auth.models import User, UserSession
from app.modules.auth.security import (
    hash_password,
    hash_token,
    new_session_token,
    password_needs_rehash,
    verify_password,
)

# One message for every sign-in failure: it never says whether the username exists, the
# password was wrong, or the account is locked (REQ-AUTH-05).
LOGIN_FAILED = "Sign-in failed. Check your username and password, or try again later."

# Only write last_seen_at when it is older than this, to avoid a DB write on every request.
_TOUCH_INTERVAL = timedelta(seconds=60)


class AuthenticationError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "not_authenticated"


class InvalidCurrentPasswordError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "invalid_current_password"


@dataclass(frozen=True)
class ClientInfo:
    ip: str | None = None
    user_agent: str | None = None


class AuthService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    async def login(self, username: str, password: str, client: ClientInfo) -> tuple[User, str]:
        """Returns the user and a new session token, or raises AuthenticationError."""
        now = utcnow()
        uname = username.strip().lower()
        user = await self.session.scalar(select(User).where(User.username == uname))

        if user is None:
            verify_password(None, password)
            await self._fail(None, uname, "unknown_user", client)
        elif not user.is_active:
            verify_password(None, password)
            await self._fail(user, uname, "inactive", client)
        elif user.locked_until is not None and user.locked_until > now:
            verify_password(None, password)
            await self._fail(user, uname, "locked", client)
        elif not verify_password(user.password_hash, password):
            user.failed_attempts += 1
            if user.failed_attempts >= self.settings.login_max_attempts:
                user.failed_attempts = 0
                user.locked_until = now + timedelta(minutes=self.settings.login_lockout_minutes)
                await audit.record(
                    self.session,
                    action="auth.account_locked",
                    entity="user",
                    entity_id=str(user.id),
                    after={"locked_until": user.locked_until.isoformat()},
                    ip=client.ip,
                )
            await self._fail(user, uname, "bad_password", client)

        user.failed_attempts = 0
        user.locked_until = None
        user.last_login_at = now
        if password_needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)

        token = new_session_token()
        self.session.add(
            UserSession(
                token_hash=hash_token(token),
                user_id=user.id,
                last_seen_at=now,
                expires_at=now + timedelta(hours=self.settings.session_max_hours),
                ip=client.ip,
                user_agent=(client.user_agent or "")[:255] or None,
            )
        )
        await audit.record(
            self.session,
            action="auth.login",
            entity="user",
            entity_id=str(user.id),
            actor_id=user.id,
            ip=client.ip,
        )
        await self.session.commit()
        return user, token

    async def _fail(
        self, user: User | None, username: str, reason: str, client: ClientInfo
    ) -> NoReturn:
        await audit.record(
            self.session,
            action="auth.login_failed",
            entity="user",
            entity_id=str(user.id) if user else None,
            after={"username": username[:50], "reason": reason},
            ip=client.ip,
        )
        await self.session.commit()
        raise AuthenticationError(LOGIN_FAILED)

    async def resolve(self, token: str) -> User | None:
        """The user behind a session token, or None if the session is unknown, idle or expired."""
        now = utcnow()
        sess = await self.session.scalar(
            select(UserSession).where(UserSession.token_hash == hash_token(token))
        )
        if sess is None:
            return None

        idle_limit = timedelta(minutes=self.settings.session_idle_minutes)
        if (
            sess.expires_at <= now
            or now - sess.last_seen_at > idle_limit
            or not sess.user.is_active
        ):
            await self.session.delete(sess)
            await self.session.commit()
            return None

        if now - sess.last_seen_at > _TOUCH_INTERVAL:
            sess.last_seen_at = now
            await self.session.commit()
        return sess.user

    async def logout(self, token: str, user: User, client: ClientInfo) -> None:
        await self.session.execute(
            delete(UserSession).where(UserSession.token_hash == hash_token(token))
        )
        await audit.record(
            self.session,
            action="auth.logout",
            entity="user",
            entity_id=str(user.id),
            actor_id=user.id,
            ip=client.ip,
        )
        await self.session.commit()

    async def change_password(
        self, user: User, current: str, new: str, token: str, client: ClientInfo
    ) -> None:
        """Staff change their own password (REQ-AUTH-08). Other sessions are signed out."""
        if not verify_password(user.password_hash, current):
            raise InvalidCurrentPasswordError("Your current password is incorrect.")
        if current == new:
            raise BusinessRuleError("Choose a new password that differs from the current one.")

        user.password_hash = hash_password(new)
        await self.session.execute(
            delete(UserSession).where(
                UserSession.user_id == user.id, UserSession.token_hash != hash_token(token)
            )
        )
        await audit.record(
            self.session,
            action="auth.password_changed",
            entity="user",
            entity_id=str(user.id),
            actor_id=user.id,
            ip=client.ip,
        )
        await self.session.commit()
