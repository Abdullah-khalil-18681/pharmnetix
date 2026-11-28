"""Admin commands.

    uv run python -m app.cli create-owner --username owner --full-name "Pharmacy Owner"
    docker compose -f infra/docker-compose.yml exec api python -m app.cli create-owner ...

The password is asked for interactively (or read from stdin with --password-stdin), never
passed on the command line where it would land in shell history.
"""

import argparse
import getpass
import re
import sys

from sqlalchemy import select

from app.core import aio
from app.core.db import dispose_engine, get_sessionmaker
from app.modules.audit import service as audit
from app.modules.auth.admin_service import user_snapshot
from app.modules.auth.models import Role, User
from app.modules.auth.permissions import ROLE_OWNER
from app.modules.auth.security import hash_password

_USERNAME = re.compile(r"^[a-z0-9._-]{3,50}$")


async def _create_owner(username: str, full_name: str, password: str) -> int:
    try:
        async with get_sessionmaker()() as session:
            role = await session.scalar(select(Role).where(Role.code == ROLE_OWNER))
            if role is None:
                print("The owner role is missing. Run 'alembic upgrade head' first.")
                return 1
            if await session.scalar(select(User.id).where(User.username == username)):
                print(f"A user named '{username}' already exists.")
                return 1
            user = User(
                username=username,
                full_name=full_name,
                password_hash=hash_password(password),
                role=role,
            )
            session.add(user)
            await session.flush()
            await audit.record(
                session,
                action="user.created",
                entity="user",
                entity_id=str(user.id),
                after={**user_snapshot(user), "via": "cli"},
            )
            await session.commit()
    finally:
        await dispose_engine()
    print(f"Owner '{username}' created.")
    return 0


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("Password (min 8 characters): ")
    if first != getpass.getpass("Repeat password: "):
        raise SystemExit("Passwords do not match.")
    return first


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    owner = sub.add_parser("create-owner", help="Create the first owner account")
    owner.add_argument("--username", required=True)
    owner.add_argument("--full-name", required=True)
    owner.add_argument("--password-stdin", action="store_true")
    args = parser.parse_args(argv)

    username = args.username.strip().lower()
    if not _USERNAME.match(username):
        print("Username: 3-50 characters, letters, digits, dot, dash or underscore.")
        return 2
    password = _read_password(args.password_stdin)
    if not 8 <= len(password) <= 128:
        print("Password must be 8 to 128 characters.")
        return 2
    return aio.run(_create_owner(username, args.full_name.strip(), password))


if __name__ == "__main__":
    raise SystemExit(main())
