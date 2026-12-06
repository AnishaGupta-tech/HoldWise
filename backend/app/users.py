"""Manage users from the command line.

uv run python -m app.users add NAME ROLE        (asks for the password)
uv run python -m app.users token NAME --days 30 (token for the assistant server)
"""

import argparse
import getpass

from app.auth import Role, UserStore
from app.main import database_path


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add")
    add.add_argument("name")
    add.add_argument("role", choices=[r.value for r in Role])
    token = commands.add_parser("token")
    token.add_argument("name")
    token.add_argument("--days", type=int, default=30)
    args = parser.parse_args()
    store = UserStore(database_path("USERS_PATH", "users.sqlite"))
    try:
        if args.command == "add":
            store.save(args.name, Role(args.role), getpass.getpass("Password: "))
            print(f"saved {args.name} ({args.role})")
        else:
            print(store.issue(args.name, args.days * 86400))
    except ValueError as problem:
        raise SystemExit(str(problem)) from None


if __name__ == "__main__":
    main()
