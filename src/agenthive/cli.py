"""Admin CLI.

    agenthive-admin create-user --email you@example.com --role admin

The password is read from the ``AGENTHIVE_PASSWORD`` env var or prompted for
(never passed as a command-line argument, which would land in shell history).
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys

from agenthive.config import get_settings
from agenthive.db.session import create_engine, create_sessionmaker
from agenthive.domain.enums import Role
from agenthive.domain.errors import AppError
from agenthive.services.user_service import UserService


async def _create_user(email: str, role: Role, password: str) -> int:
    engine = create_engine(get_settings())
    try:
        async with create_sessionmaker(engine)() as session:
            user = await UserService(session).create(
                email=email, password=password, role=role, actor_user_id=None
            )
            sys.stdout.write(f"created user {user.email} ({user.role.value}) id={user.id}\n")
            return 0
    except AppError as exc:
        sys.stderr.write(f"error: {exc.detail}\n")
        return 1
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agenthive-admin")
    sub = parser.add_subparsers(dest="cmd", required=True)
    cu = sub.add_parser("create-user")
    cu.add_argument("--email", required=True)
    cu.add_argument("--role", choices=[r.value for r in Role], default=Role.ANALYST.value)
    args = parser.parse_args(argv)

    password = os.environ.get("AGENTHIVE_PASSWORD") or getpass.getpass("Password: ")
    return asyncio.run(_create_user(args.email, Role(args.role), password))


if __name__ == "__main__":
    raise SystemExit(main())
