"""Drain mode: stop taking new calls so the app can be restarted without cutting anyone off.

    uv run python -m orderline.drain on       # new callers are put through to the restaurant (or hear a message)
    uv run python -m orderline.drain wait     # until no call is on the line any more
    ... restart the service ...
    uv run python -m orderline.drain off

Drain mode is a flag file in the data directory, so it survives a restart until it is switched off, and works across
processes. While it is on the pre-check before <Connect> fails on purpose; calls already on the line carry on.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

FLAG = "drain"


def flag(data_dir: Path) -> Path:
    return Path(data_dir) / FLAG


def is_draining(data_dir: Path) -> bool:
    return flag(data_dir).exists()


def set_draining(data_dir: Path, on: bool) -> None:
    path = flag(data_dir)
    if on:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(time.strftime("%Y-%m-%dT%H:%M:%S%z"), encoding="utf-8")
    else:
        path.unlink(missing_ok=True)


def live_calls(url: str) -> int:
    with urllib.request.urlopen(f"{url.rstrip('/')}/health/detail", timeout=5) as reply:
        return int(json.load(reply)["live_calls"])


def wait_for_quiet(url: str, timeout: float, *, interval: float = 3.0, sleep=time.sleep, now=time.monotonic) -> bool:
    deadline = now() + timeout
    while True:
        if live_calls(url) == 0:
            return True
        if now() >= deadline:
            return False
        sleep(interval)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("on", "off", "status", "wait"))
    parser.add_argument("--data-dir", type=Path, default=Path(os.environ.get("ORDERLINE_DATA_DIR", "data")))
    parser.add_argument("--url", default="http://127.0.0.1:8170")
    parser.add_argument("--timeout", type=float, default=900, help="seconds `wait` gives the calls to end")
    args = parser.parse_args(argv)
    if args.action in ("on", "off"):
        set_draining(args.data_dir, args.action == "on")
        print(f"drain mode {args.action}")
        return 0
    if args.action == "status":
        print("draining" if is_draining(args.data_dir) else "not draining")
        return 0
    if wait_for_quiet(args.url, args.timeout):
        print("no calls on the line")
        return 0
    print(f"calls still on the line after {args.timeout:g} s", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
