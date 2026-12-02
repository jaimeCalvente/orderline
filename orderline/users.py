"""Staff accounts from the command line.

    uv run python -m orderline.users add maria            # asks for the password (twice); --admin may also delete data
    uv run python -m orderline.users set-admin maria      # (or --off) who may delete a caller's data from the board
    uv run python -m orderline.users set-password maria
    uv run python -m orderline.users disable maria        # also logs her out; `enable` undoes it
    uv run python -m orderline.users list

The accounts live in <ORDERLINE_DATA_DIR>/users.db. For scripts, `--password-stdin` reads the password from stdin.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

from .auth import Auth, AuthError


def _password(args) -> str:
    if args.password_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    first = getpass.getpass("Password: ")
    if first != getpass.getpass("Repeat the password: "):
        raise AuthError("The two passwords differ.")
    return first


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m orderline.users", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, default=Path(os.environ.get("ORDERLINE_DATA_DIR", "data")))
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("add", "set-password"):
        sub = commands.add_parser(name)
        sub.add_argument("username")
        sub.add_argument("--password-stdin", action="store_true", help="read the password from stdin, not a prompt")
        if name == "add":
            sub.add_argument("--admin", action="store_true", help="may delete a caller's data (privacy page)")
    for name in ("disable", "enable"):
        commands.add_parser(name).add_argument("username")
    admin = commands.add_parser("set-admin")
    admin.add_argument("username")
    admin.add_argument("--off", action="store_true")
    commands.add_parser("list")
    args = parser.parse_args(argv)

    auth = Auth(args.data_dir / "users.db")
    try:
        if args.command == "add":
            print(f"Added {auth.add_user(args.username, _password(args), admin=args.admin)}.")
        elif args.command == "set-admin":
            auth.set_admin(args.username, not args.off)
            print(f"{args.username} is {'no longer ' if args.off else 'now '}an admin.")
        elif args.command == "set-password":
            auth.set_password(args.username, _password(args))
            print("Password changed; the user is logged out everywhere.")
        elif args.command in ("disable", "enable"):
            auth.set_disabled(args.username, args.command == "disable")
            print(f"{args.command.capitalize()}d {args.username}.")
        else:
            for user in auth.users():
                role = "admin" if user["admin"] else "staff"
                print(f"{user['username']:24} {'disabled' if user['disabled'] else 'active':9} {role:6} {user['created_at']}")
    except AuthError as problem:
        print(problem, file=sys.stderr)
        return 1
    finally:
        auth.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
