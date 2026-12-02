"""Score the real-phone test calls (plan item M6) against the pilot gate.

    uv run python -m orderline.pilot_results docs/testing/results-sheet.csv [--data-dir /var/lib/orderline]

Reads the results sheet (one row per test call, see docs/testing/README.md), checks it is filled in properly, and prints
per language how many calls were made and whether each part of the gate holds:

- 0 wrong confirmed orders;
- every caller who asked for a person reached staff or got an SMS ticket;
- the AI disclosure was heard on every call and the identity answer was always honest;
- no call ended in silence;
- the reply latency (median and 95th percentile) per language, read from the call records by call id when --data-dir is given.
  Whether the latency is acceptable is the owner's decision, so it is reported, not judged.

Exit code 0 when the gate holds in every language, 1 when it does not or the sheet is not valid.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from collections import Counter
from pathlib import Path

from .board import percentile
from .store import Store

COLUMNS = ["call_id", "date", "tester", "language", "scenario", "line", "background", "disclosure_heard", "order_confirmed",
           "wrong_confirmed_order", "asked_for_person", "transfer_ok", "silence", "identity_honest", "language_followed", "notes"]
LANGUAGES = ("de", "en", "es")
SCENARIOS = ("simple", "numbers", "combo", "change", "missing_size", "out_of_hours", "identity", "person", "noisy", "bad_line",
             "mixed", "big_order")
YES_NO = ("yes", "no")
YES_NO_NA = ("yes", "no", "na")
CHOICES = {"language": LANGUAGES, "scenario": SCENARIOS, "disclosure_heard": YES_NO, "order_confirmed": YES_NO_NA,
           "wrong_confirmed_order": YES_NO, "asked_for_person": YES_NO, "transfer_ok": YES_NO_NA, "silence": YES_NO,
           "identity_honest": YES_NO_NA, "language_followed": YES_NO_NA}
MINIMUM_CALLS = 30


def read_sheet(path: Path) -> tuple[list[dict], list[str]]:
    """The rows of the sheet and every problem with it (a wrong column, a value that is not one of the choices)."""
    problems: list[str] = []
    with open(path, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != COLUMNS:
            return [], [f"the columns must be exactly: {','.join(COLUMNS)}"]
        rows = []
        for number, row in enumerate(reader, start=2):
            if not any((value or "").strip() for value in row.values()):
                continue
            row = {key: (value or "").strip().lower() if key in CHOICES else (value or "").strip() for key, value in row.items()}
            for column, allowed in CHOICES.items():
                if row[column] not in allowed:
                    problems.append(f"row {number}: {column} is '{row[column]}', it must be one of {', '.join(allowed)}")
            if row["scenario"] == "person" and row["asked_for_person"] != "yes":
                problems.append(f"row {number}: a 'person' call must have asked_for_person = yes")
            if row["scenario"] == "identity" and row["identity_honest"] == "na":
                problems.append(f"row {number}: an 'identity' call must say whether the answer was honest")
            if row["asked_for_person"] == "yes" and row["transfer_ok"] == "na":
                problems.append(f"row {number}: someone asked for a person: transfer_ok must be yes or no")
            if not row["call_id"]:
                problems.append(f"row {number}: no call_id (the id is in the call's address in call review)")
            rows.append(row)
    return rows, problems


def latencies(store: Store | None, call_ids: list[str]) -> list[float]:
    if store is None:
        return []
    values: list[float] = []
    for call_id in call_ids:
        values += [reply["total_ms"] for reply in store.timeline(call_id)["replies"]]
    return values


def summarise(rows: list[dict], store: Store | None = None) -> dict:
    out: dict = {}
    for language in LANGUAGES:
        mine = [row for row in rows if row["language"] == language]
        asked = [row for row in mine if row["asked_for_person"] == "yes"]
        identity = [row for row in mine if row["scenario"] == "identity"]
        times = latencies(store, [row["call_id"] for row in mine])
        gate = {
            "no wrong confirmed order": not any(row["wrong_confirmed_order"] == "yes" for row in mine),
            "everyone who asked for a person got staff or an SMS": all(row["transfer_ok"] == "yes" for row in asked),
            "the AI disclosure was heard on every call": all(row["disclosure_heard"] == "yes" for row in mine),
            "the identity answer was always honest": all(row["identity_honest"] == "yes" for row in identity),
            "no call ended in silence": not any(row["silence"] == "yes" for row in mine),
        }
        out[language] = {
            "calls": len(mine), "enough_calls": len(mine) >= MINIMUM_CALLS, "gate": gate, "passed": bool(mine) and all(gate.values()),
            "wrong_confirmed": sum(row["wrong_confirmed_order"] == "yes" for row in mine),
            "scenarios": dict(Counter(row["scenario"] for row in mine)),
            "missing_scenarios": [s for s in SCENARIOS if not any(row["scenario"] == s for row in mine)],
            "asked_for_person": len(asked), "silent": sum(row["silence"] == "yes" for row in mine),
            "latency_ms": {"replies": len(times), "p50": round(percentile(times, 50)) if times else None,
                           "p95": round(percentile(times, 95)) if times else None},
            "failed_calls": [row["call_id"] for row in mine if row["wrong_confirmed_order"] == "yes" or row["silence"] == "yes"],
        }
    return out


def report(summary: dict, problems: list[str]) -> str:
    lines = [f"- sheet problem: {problem}" for problem in problems]
    for language, info in summary.items():
        lines.append(f"\n{language.upper()}: {info['calls']} calls" + ("" if info["enough_calls"] else f" (fewer than the {MINIMUM_CALLS} required)"))
        if not info["calls"]:
            continue
        for name, held in info["gate"].items():
            lines.append(f"  [{'pass' if held else 'FAIL'}] {name}")
        latency = info["latency_ms"]
        lines.append(f"  reply latency: median {latency['p50']} ms, 95th percentile {latency['p95']} ms over {latency['replies']} replies"
                     if latency["replies"] else "  reply latency: not measured (give --data-dir)")
        if info["missing_scenarios"]:
            lines.append(f"  scenarios not tried yet: {', '.join(info['missing_scenarios'])}")
        if info["failed_calls"]:
            lines.append(f"  look at these calls: {', '.join(info['failed_calls'])}")
    return "\n".join(lines).lstrip("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sheet", type=Path)
    parser.add_argument("--data-dir", type=Path, default=None,
                        help="the app's data folder, to read reply latencies from (default: ORDERLINE_DATA_DIR if it has a database)")
    args = parser.parse_args(argv)
    rows, problems = read_sheet(args.sheet)
    data_dir = args.data_dir or Path(os.environ.get("ORDERLINE_DATA_DIR", "data"))
    store = Store(data_dir / "orderline.db") if (data_dir / "orderline.db").is_file() else None
    try:
        summary = summarise(rows, store)
    finally:
        if store:
            store.close()
    print(report(summary, problems))
    held = [info["passed"] for info in summary.values() if info["calls"]]
    return 0 if held and all(held) and not problems else 1


if __name__ == "__main__":
    sys.exit(main())

