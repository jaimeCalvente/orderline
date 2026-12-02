"""Retention and deletion of personal data (GDPR): a scheduled purge, and deletion of everything for one phone number.

    uv run python -m orderline.privacy purge                       # what the app also does every day
    uv run python -m orderline.privacy delete-phone +4915112345678         # shows what it would remove
    uv run python -m orderline.privacy delete-phone +4915112345678 --yes   # removes it, and prints what it removed

What is personal data here: the caller's phone number and name (call and order records), what was said (transcripts and
tool logs), and recordings. How long each is kept is configured (ORDERLINE_RETENTION_*_DAYS in .env.example). Log files
are not touched: the application logs carry no phone numbers or names (orderline/logs.py).
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .config import Settings
from .store import Store, digits_of, same_number

log = logging.getLogger("orderline.privacy")
MIN_DIGITS = 6   # shorter "numbers" would match too much


def _recordings(data_dir: Path) -> Path:
    return data_dir / "recordings"


def _remove_files(data_dir: Path, names: list[str]) -> int:
    removed = 0
    for name in names:
        path = _recordings(data_dir) / Path(name).name
        if path.is_file():
            path.unlink()
            removed += 1
    return removed


def purge(store: Store, settings: Settings, *, now: datetime | None = None) -> dict:
    """Delete what is past its retention. Order: recordings, transcripts, orders, then call records (a call whose order
    is still kept stays until the order goes). A retention of 0 days or less switches that stage off."""
    now = now or datetime.now(UTC)

    def cutoff(days: int) -> str:
        return (now - timedelta(days=days)).astimezone(UTC).isoformat(timespec="seconds")

    report: dict = {"recordings": 0}
    if settings.retention_recordings_days > 0:
        old = store.recordings_before(cutoff(settings.retention_recordings_days))
        report["recordings"] = _remove_files(settings.data_dir, [row["recording"] for row in old])
        for row in old:
            store.update_call(row["id"], recording=None)
    if settings.retention_calls_days > 0:
        report |= store.purge_transcripts(cutoff(settings.retention_calls_days))
    if settings.retention_orders_days > 0:
        report["orders"] = store.purge_orders(cutoff(settings.retention_orders_days))
    if settings.retention_calls_days > 0:
        report |= store.purge_calls(cutoff(settings.retention_calls_days))
        # Recordings of calls that are gone (older than the recording retention anyway, but never left behind).
        known = {Path(row["recording"]).name for row in store._all("SELECT recording FROM calls WHERE recording IS NOT NULL")}
        folder = _recordings(settings.data_dir)
        if folder.is_dir():
            limit = now - timedelta(days=settings.retention_calls_days)
            orphans = [path.name for path in folder.glob("*.wav")
                       if path.name not in known and datetime.fromtimestamp(path.stat().st_mtime, UTC) < limit]
            report["recordings"] += _remove_files(settings.data_dir, orphans)
    return report


async def retention_loop(store: Store, settings: Settings, *, first_after: float = 60.0) -> None:
    """Runs inside the app: a purge shortly after start and then every purge_interval_hours."""
    await asyncio.sleep(first_after)
    while True:
        try:
            report = await asyncio.to_thread(purge, store, settings)
            log.info("retention purge: %s", report)
        except Exception:
            log.exception("retention purge failed")
        await asyncio.sleep(max(1.0, settings.purge_interval_hours * 3600))


def delete_phone(store: Store, data_dir: Path, phone: str, *, confirm: bool, skip_calls: set[str] | None = None) -> dict:
    """Everything stored for one phone number: its calls (with what was said, timings and recordings) and its orders.
    Without `confirm` nothing is deleted and the report says what would be. Calls in `skip_calls` (still live) are kept."""
    digits = digits_of(phone)
    if len(digits) < MIN_DIGITS:
        raise ValueError(f"'{phone}' is not a phone number (at least {MIN_DIGITS} digits).")
    calls = [row for row in store.calls_for_phone(digits) if row["id"] not in (skip_calls or set())]
    ids = [row["id"] for row in calls]
    marks = ",".join("?" for _ in ids) or "''"
    if not confirm:
        counts = {table: store._one(f"SELECT COUNT(*) AS n FROM {table} WHERE call_id IN ({marks})", tuple(ids))["n"]
                  for table in ("turns", "tool_calls", "replies", "interruptions")}
        orders = [o for o in store.orders(limit=100000) if o["call_id"] in ids or same_number(o["phone"], digits)]
        counts |= {"calls": len(ids), "orders": len(orders)}
        files = sum(1 for row in calls if row["recording"] and (_recordings(data_dir) / Path(row["recording"]).name).is_file())
        return {"deleted": False, "phone_digits": len(digits), **counts, "recordings": files}
    counts = store.delete_calls(ids, digits)
    files = _remove_files(data_dir, [row["recording"] for row in calls if row["recording"]])
    log.info("deleted all data for one phone number: %s", counts | {"recordings": files})
    return {"deleted": True, "phone_digits": len(digits), **counts, "recordings": files}


def describe(report: dict) -> str:
    return ", ".join(f"{count} {name}" for name, count in report.items()
                     if isinstance(count, int) and not isinstance(count, bool) and name != "phone_digits")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, help="default: ORDERLINE_DATA_DIR or ./data")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("purge", help="delete what is past its retention")
    delete = commands.add_parser("delete-phone", help="delete everything stored for one phone number")
    delete.add_argument("phone")
    delete.add_argument("--yes", action="store_true", help="really delete; without it only shows what would be removed")
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    if args.data_dir:
        settings.data_dir = args.data_dir
    store = Store(settings.data_dir / "orderline.db")
    try:
        if args.command == "purge":
            print("Removed: " + (describe(purge(store, settings)) or "nothing"))
            return 0
        try:
            report = delete_phone(store, settings.data_dir, args.phone, confirm=args.yes)
        except ValueError as problem:
            print(problem, file=sys.stderr)
            return 1
        if report["deleted"]:
            print("Removed: " + (describe(report) or "nothing"))
            return 0
        print("Would remove: " + (describe(report) or "nothing") + ". Nothing was deleted; add --yes to delete.")
        return 2
    finally:
        with contextlib.suppress(Exception):
            store.close()


if __name__ == "__main__":
    sys.exit(main())
