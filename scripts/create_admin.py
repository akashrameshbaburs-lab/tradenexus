#!/usr/bin/env python
"""Create an ADMIN (or ANALYST) user for TradeNexus.

Public registration always creates ANALYST accounts, so the first administrator
is bootstrapped with this operator-only script.

Usage:
    .venv\\Scripts\\python.exe scripts\\create_admin.py --email admin@tradenexus.io ^
        --password "ChangeMe123" --update
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import select  # noqa: E402

from app.config import Settings, get_settings  # noqa: E402
from app.database import build_engine, build_sessionmaker  # noqa: E402
from app.models import AuditLog, User  # noqa: E402
from app.security import hash_password  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create or update a TradeNexus user")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--role", choices=["ADMIN", "ANALYST"], default="ADMIN")
    parser.add_argument("--update", action="store_true", help="update an existing account")
    parser.add_argument("--database-url", default=None)
    args = parser.parse_args(argv)

    email = args.email.strip().lower()
    if len(args.password) < 8:
        print("error: password must be at least 8 characters", file=sys.stderr)
        return 2
    settings = get_settings()
    if args.database_url:
        settings = settings.model_copy(update={"database_url": args.database_url})
    engine = build_engine(settings)
    session_factory = build_sessionmaker(engine)
    with session_factory() as session:
        user = session.scalar(select(User).where(User.email == email))
        if user is not None and not args.update:
            print(f"error: user {email} already exists (use --update)", file=sys.stderr)
            return 1
        if user is None:
            user = User(
                email=email,
                password_hash=hash_password(args.password),
                role=args.role,
                is_active=True,
            )
            session.add(user)
            session.flush()
            action = "ADMIN_USER_CREATED"
        else:
            user.password_hash = hash_password(args.password)
            user.role = args.role
            user.is_active = True
            action = "ADMIN_USER_UPDATED"
        session.add(
            AuditLog(
                actor_user_id=user.id,
                action=action,
                resource=f"user:{user.id}",
                detail=f"role={user.role} via operator CLI",
            )
        )
        session.commit()
        print(f"user id={user.id} email={user.email} role={user.role}")
    engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
