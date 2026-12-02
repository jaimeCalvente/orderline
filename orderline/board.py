"""The numbers on the service board, computed from what the store recorded."""

from __future__ import annotations

import statistics
from datetime import datetime
from decimal import Decimal


def percentile(values: list[float], p: float) -> float | None:
    """Nearest-rank percentile (p in 0..100) of a list; None when empty."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, round(p / 100 * len(ordered) + 0.5 - 1e-9))
    return ordered[min(rank, len(ordered)) - 1]


def median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def reply_summary(replies: list[dict], target_ms: int) -> dict:
    totals = [r["total_ms"] for r in replies]
    parts = {}
    for key in ("transcribe_ms", "model_ms", "tool_ms", "audio_ms"):
        values = [r[key] for r in replies if r[key] is not None]
        parts[key] = round(median(values)) if values else None
    return {
        "count": len(totals),
        "p50": round(median(totals)) if totals else None,
        "p95": round(percentile(totals, 95)) if totals else None,
        "within_target": sum(t <= target_ms for t in totals),
        "target_ms": target_ms,
        "parts": parts,
        "demo": any(r["demo"] for r in replies),
    }


def busiest_slow_window(replies: list[dict], target_ms: int, minutes: int = 15) -> str | None:
    """The start of the 15-minute window with the most replies over target, for the one sentence under the number."""
    slow = [datetime.fromisoformat(r["at"]) for r in replies if r["total_ms"] > target_ms]
    if len(slow) < 3:
        return None
    best, best_count = None, 0
    for start in slow:
        count = sum(0 <= (t - start).total_seconds() < minutes * 60 for t in slow)
        if count > best_count:
            best, best_count = start, count
    return best.strftime("%H:%M") if best else None


def board(store, live_sessions: list, *, since: str, target_ms: int, timezone, language: str = "en",
          localize=lambda order: order) -> dict:
    replies = store.replies(since)
    calls = store.calls(since=since, limit=1000)
    orders = store.orders(since=since, limit=1000)
    interruptions = store.interruptions(since)
    summary = reply_summary(replies, target_ms)
    window = busiest_slow_window(replies, target_ms)
    local_replies = [
        {"at": datetime.fromisoformat(r["at"]).astimezone(timezone).isoformat(timespec="seconds"),
         "ms": round(r["total_ms"]), "call": r["call_id"]}
        for r in replies
    ]
    live = []
    for session in live_sessions:
        timeline = store.timeline(session.id)
        last = next((t for t in reversed(timeline["turns"]) if t["role"] != "system"), None)
        live.append({**session.snapshot(language),
                     "last": last and {"role": last["role"], "text": last["text"], "at_ms": last["at_ms"]},
                     "replies": [round(r["total_ms"]) for r in timeline["replies"]],
                     "staff_reason": store.call(session.id)["staff_reason"]})
    return {
        "calls": len(calls),
        "orders": len(orders),
        "revenue": str(sum((Decimal(o["subtotal"]) for o in orders if o["state"] != "callback"), Decimal("0"))),
        "callbacks": sum(1 for o in orders if o["state"] == "callback"),
        "needs_staff": sum(1 for s in live_sessions if s.stage == "staff"),
        "replies": summary,
        "slow_window": window,
        "points": local_replies,
        "interruptions": {"count": len(interruptions),
                          "median_ms": round(median([i["silence_ms"] for i in interruptions]) or 0)},
        "read_backs": {"orders": len(orders), "matched": sum(1 for o in orders if o["read_back"])},
        "live": live,
        "queue": [localize(order) for order in orders[:8]],
    }
