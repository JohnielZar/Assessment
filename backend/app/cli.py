"""Administrative command line.

    python -m app.cli create-admin --username admin --full-name "Jane Admin" [--email a@b.c]
        Prompts for the password (or reads it from the environment variable named by --password-env).
    python -m app.cli bootstrap        Install roles, permissions, grade levels and default settings.
    python -m app.cli seed [--reset]   Load demonstration data.
    python -m app.cli expire-attempts  Submit attempts whose time limit has passed.
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys

from sqlalchemy import select

from app.core.security import hash_password, password_problems
from app.db.session import SessionLocal
from app.models import Role, User
from app.services.bootstrap import bootstrap_reference_data


def create_admin(args: argparse.Namespace) -> int:
    password = os.environ.get(args.password_env) if args.password_env else None
    if not password:
        password = getpass.getpass("Password: ")
        if password != getpass.getpass("Repeat password: "):
            print("Passwords do not match.", file=sys.stderr)
            return 1
    problems = password_problems(password)
    if problems:
        print("Password rejected: " + "; ".join(problems), file=sys.stderr)
        return 1
    with SessionLocal() as db:
        bootstrap_reference_data(db)
        if db.scalar(select(User).where(User.username == args.username)):
            print(f"User '{args.username}' already exists.", file=sys.stderr)
            return 1
        role = db.scalar(select(Role).where(Role.code == "system_admin"))
        db.add(User(username=args.username, full_name=args.full_name, email=args.email,
                    password_hash=hash_password(password), role_id=role.id))
        db.commit()
    print(f"System administrator '{args.username}' created.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("create-admin", help="Create a system administrator account.")
    p.add_argument("--username", required=True)
    p.add_argument("--full-name", required=True)
    p.add_argument("--email")
    p.add_argument("--password-env", help="Name of an environment variable that holds the password.")
    sub.add_parser("bootstrap", help="Install reference data.")
    s = sub.add_parser("seed", help="Load demonstration data.")
    s.add_argument("--reset", action="store_true")
    sub.add_parser("expire-attempts", help="Auto-submit attempts past their deadline.")
    args = parser.parse_args(argv)

    if args.command == "create-admin":
        return create_admin(args)
    if args.command == "bootstrap":
        with SessionLocal() as db:
            bootstrap_reference_data(db)
            db.commit()
        print("Reference data installed.")
        return 0
    if args.command == "seed":
        from app.core.config import settings
        from app.seed import seed

        if settings.is_production:
            print("Refusing to load demonstration data into a production environment.")
            return 2

        with SessionLocal() as db:
            result = seed(db, reset=args.reset)
            db.commit()
        print(result)
        return 0
    if args.command == "expire-attempts":
        from app.services.exams import expire_overdue

        with SessionLocal() as db:
            n = expire_overdue(db)
        print(f"{n} attempt(s) submitted.")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
