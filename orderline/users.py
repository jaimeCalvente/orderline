"""Staff accounts from the command line.

    uv run python -m orderline.users add maria            # asks for the password (twice)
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
    for name in ("disable", "enable"):
        commands.add_parser(name).add_argument("username")
    commands.add_parser("list")
    args = parser.parse_args(argv)

    auth = Auth(args.data_dir / "users.db")
    try:
        if args.command == "add":
            print(f"Added {auth.add_user(args.username, _password(args))}.")
        elif args.command == "set-password":
            auth.set_password(args.username, _password(args))
            print("Password changed; the user is logged out everywhere.")
        elif args.command in ("disable", "enable"):
            auth.set_disabled(args.username, args.command == "disable")
            print(f"{args.command.capitalize()}d {args.username}.")
        else:
            for user in auth.users():
                print(f"{user['username']:24} {'disabled' if user['disabled'] else 'active':9} {user['created_at']}")
    except AuthError as problem:
        print(problem, file=sys.stderr)
        return 1
    finally:
        auth.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
