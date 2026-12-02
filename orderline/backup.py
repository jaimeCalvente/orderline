"""Consistent copies of the SQLite databases for the nightly backup, and a check that a restored copy is whole.

    uv run python -m orderline.backup snapshot DIR     # copy orderline.db and users.db (SQLite's backup API, safe while running)
    uv run python -m orderline.backup verify DIR       # integrity check and row counts of a snapshot or a restore
    uv run python -m orderline.backup mark-ok KIND     # note that a backup or a drill just succeeded (read by /health/detail)

The shell scripts in deploy/backup/ run these and hand the folder to restic, which encrypts it before it leaves the
server. Recordings are not backed up: they are short-lived and off by default.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

DATABASES = ("orderline.db", "users.db")
MANIFEST = "MANIFEST.json"


def _counts(path: Path) -> dict:
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        listing = "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        tables = [row[0] for row in db.execute(listing)]
        return {table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in sorted(tables)}
    finally:
        db.close()


def snapshot(data_dir: Path, destination: Path, *, now: datetime | None = None) -> dict:
    """Copy each database with SQLite's online backup API (consistent even while the app writes), check the copy, and
    write a manifest of what was copied."""
    destination.mkdir(parents=True, exist_ok=True)
    manifest: dict = {"taken_at": (now or datetime.now(UTC)).isoformat(timespec="seconds"), "databases": {}}
    for name in DATABASES:
        source_path = data_dir / name
        if not source_path.is_file():
            continue
        source = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
        target = sqlite3.connect(destination / name)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        manifest["databases"][name] = {"rows": _counts(destination / name), "bytes": (destination / name).stat().st_size}
    if not manifest["databases"]:
        raise FileNotFoundError(f"no database found in {data_dir}")
    (destination / MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    problems = verify(destination)["problems"]
    if problems:
        raise RuntimeError("the snapshot failed its own check: " + "; ".join(problems))
    return manifest


def verify(directory: Path) -> dict:
    """Is this folder a whole copy? Every database passes SQLite's integrity check and has the rows the manifest recorded."""
    problems: list[str] = []
    found: dict = {}
    manifest_path = directory / MANIFEST
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else None
    if manifest is None:
        problems.append("no MANIFEST.json")
    for name in DATABASES:
        path = directory / name
        if not path.is_file():
            if manifest and name in manifest["databases"]:
                problems.append(f"{name} is missing")
            continue
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            check = db.execute("PRAGMA integrity_check").fetchone()[0]
        except sqlite3.DatabaseError as problem:
            check = str(problem)
        finally:
            db.close()
        if check != "ok":
            problems.append(f"{name} failed the integrity check: {check}")
            continue
        found[name] = _counts(path)
        if manifest and name in manifest["databases"] and found[name] != manifest["databases"][name]["rows"]:
            problems.append(f"{name} has different row counts than the manifest")
    if manifest and not found:
        problems.append("no database in the folder")
    return {"ok": not problems, "problems": problems, "taken_at": manifest and manifest["taken_at"], "rows": found}


def mark_ok(data_dir: Path, kind: str, *, now: datetime | None = None) -> Path:
    """Note that a backup or a restore drill just succeeded; /health/detail reports how long ago that was."""
    path = data_dir / f"{kind}.ok"
    path.write_text((now or datetime.now(UTC)).isoformat(timespec="seconds"), encoding="utf-8")
    return path


def age_hours(data_dir: Path, kind: str, *, now: datetime | None = None) -> float | None:
    path = data_dir / f"{kind}.ok"
    if not path.is_file():
        return None
    when = datetime.fromisoformat(path.read_text(encoding="utf-8").strip())
    return ((now or datetime.now(UTC)) - when).total_seconds() / 3600


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, default=Path(os.environ.get("ORDERLINE_DATA_DIR", "data")))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("snapshot").add_argument("directory", type=Path)
    commands.add_parser("verify").add_argument("directory", type=Path)
    commands.add_parser("mark-ok").add_argument("kind", choices=("backup", "drill"))
    args = parser.parse_args(argv)
    try:
        if args.command == "snapshot":
            manifest = snapshot(args.data_dir, args.directory)
            for name, info in manifest["databases"].items():
                print(f"{name}: {sum(info['rows'].values())} rows, {info['bytes']} bytes")
            return 0
        if args.command == "verify":
            report = verify(args.directory)
            print(json.dumps(report, indent=2))
            return 0 if report["ok"] else 1
        print(mark_ok(args.data_dir, args.kind))
        return 0
    except (OSError, RuntimeError) as problem:
        print(problem, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
