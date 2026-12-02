"""SQLite storage: calls, what was said, every tool call, the timing of every reply, and orders.

One file, WAL mode, one connection per store guarded by a lock (the app is one process). Orders carry an idempotency
key, so a confirmation that arrives twice (a retried tool call, a reconnect) still creates one kitchen ticket.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
    id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    phone TEXT,
    caller_name TEXT,
    channel TEXT NOT NULL,          -- browser, twilio, simulated
    engine TEXT NOT NULL,           -- local, realtime, scripted
    language TEXT NOT NULL DEFAULT 'en',
    languages TEXT NOT NULL DEFAULT 'en',
    stage TEXT NOT NULL DEFAULT 'greeting',
    outcome TEXT,                   -- ordered, abandoned, staff
    staff_reason TEXT,
    cart TEXT NOT NULL DEFAULT '{}',
    recording TEXT,
    demo INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    call_id TEXT NOT NULL REFERENCES calls(id),
    at_ms INTEGER NOT NULL,         -- milliseconds since the call started
    role TEXT NOT NULL,             -- caller, agent, system
    text TEXT NOT NULL,
    language TEXT,
    interrupted INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tool_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    call_id TEXT NOT NULL REFERENCES calls(id),
    at_ms INTEGER NOT NULL,
    name TEXT NOT NULL,
    arguments TEXT NOT NULL,
    ok INTEGER NOT NULL,
    result TEXT NOT NULL,
    duration_ms REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS replies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    call_id TEXT NOT NULL REFERENCES calls(id),
    at TEXT NOT NULL,               -- wall clock, for the day chart
    at_ms INTEGER NOT NULL,
    transcribe_ms REAL,
    model_ms REAL,
    tool_ms REAL,
    audio_ms REAL,
    total_ms REAL NOT NULL,
    engine TEXT NOT NULL,
    demo INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS interruptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    call_id TEXT NOT NULL REFERENCES calls(id),
    at_ms INTEGER NOT NULL,
    silence_ms REAL NOT NULL        -- caller starts speaking -> agent audio stopped
);
CREATE TABLE IF NOT EXISTS orders (
    number INTEGER PRIMARY KEY AUTOINCREMENT,
    call_id TEXT NOT NULL REFERENCES calls(id),
    idempotency_key TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    pickup_at TEXT NOT NULL,
    customer_name TEXT NOT NULL,
    phone TEXT,
    language TEXT NOT NULL,
    lines TEXT NOT NULL,
    items INTEGER NOT NULL,
    subtotal TEXT NOT NULL,
    read_back TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'preparing',   -- callback, preparing, ready, picked_up, rejected
    demo INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS replies_at ON replies(at);
CREATE INDEX IF NOT EXISTS turns_call ON turns(call_id, at_ms);
-- Order numbers start at 1001, like a kitchen ticket roll.
INSERT INTO sqlite_sequence(name, seq)
    SELECT 'orders', 1000 WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'orders');
"""

# "callback": an order over the agent's limits, held until staff have phoned the caller; it is not in the kitchen yet.
ORDER_STATES = ("callback", "preparing", "ready", "picked_up", "rejected")


def digits_of(phone: str | None) -> str:
    return "".join(c for c in phone or "" if c.isdigit())


def same_number(phone: str | None, digits: str) -> bool:
    """Two phone numbers are the same when their digits are (leading zeros of an international prefix ignored)."""
    return bool(digits) and digits_of(phone).lstrip("0") == digits.lstrip("0")


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.executescript(SCHEMA)

    def _exec(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        with self.lock:
            return self.db.execute(sql, params)

    def _all(self, sql: str, params: tuple | dict = ()) -> list[dict]:
        with self.lock:
            return [dict(row) for row in self.db.execute(sql, params).fetchall()]

    def _one(self, sql: str, params: tuple | dict = ()) -> dict | None:
        rows = self._all(sql, params)
        return rows[0] if rows else None

    # ---- calls ---------------------------------------------------------------------------------------------------

    def create_call(self, call_id: str, *, channel: str, engine: str, phone: str | None = None,
                    language: str = "en", started_at: str | None = None, demo: bool = False) -> None:
        self._exec(
            "INSERT INTO calls(id, started_at, phone, channel, engine, language, languages, demo) VALUES (?,?,?,?,?,?,?,?)",
            (call_id, started_at or now_iso(), phone, channel, engine, language, language, int(demo)),
        )

    def update_call(self, call_id: str, **fields) -> None:
        allowed = {"ended_at", "caller_name", "language", "languages", "stage", "outcome", "staff_reason", "cart",
                   "recording", "phone"}
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"unknown call fields {unknown}")
        if "cart" in fields and not isinstance(fields["cart"], str):
            fields["cart"] = json.dumps(fields["cart"])
        sets = ", ".join(f"{k} = :{k}" for k in fields)
        self._exec(f"UPDATE calls SET {sets} WHERE id = :id", {**fields, "id": call_id})

    def call(self, call_id: str) -> dict | None:
        row = self._one("SELECT * FROM calls WHERE id = ?", (call_id,))
        if row:
            row["cart"] = json.loads(row["cart"])
        return row

    def calls(self, *, live: bool | None = None, since: str | None = None, limit: int = 200) -> list[dict]:
        where, params = [], []
        if live is True:
            where.append("ended_at IS NULL")
        elif live is False:
            where.append("ended_at IS NOT NULL")
        if since:
            where.append("started_at >= ?")
            params.append(since)
        sql = "SELECT * FROM calls" + (" WHERE " + " AND ".join(where) if where else "")
        rows = self._all(sql + " ORDER BY started_at DESC LIMIT ?", (*params, limit))
        for row in rows:
            row["cart"] = json.loads(row["cart"])
        return rows

    # ---- what happened on a call ---------------------------------------------------------------------------------

    def add_turn(self, call_id: str, at_ms: int, role: str, text: str, language: str | None = None,
                 interrupted: bool = False) -> int:
        cur = self._exec("INSERT INTO turns(call_id, at_ms, role, text, language, interrupted) VALUES (?,?,?,?,?,?)",
                         (call_id, at_ms, role, text, language, int(interrupted)))
        return cur.lastrowid

    def mark_interrupted(self, turn_id: int, spoken_text: str | None = None) -> None:
        if spoken_text is None:
            self._exec("UPDATE turns SET interrupted = 1 WHERE id = ?", (turn_id,))
        else:
            self._exec("UPDATE turns SET interrupted = 1, text = ? WHERE id = ?", (spoken_text, turn_id))

    def add_tool_call(self, call_id: str, at_ms: int, name: str, arguments: dict, ok: bool, result: str,
                      duration_ms: float) -> None:
        self._exec("INSERT INTO tool_calls(call_id, at_ms, name, arguments, ok, result, duration_ms) VALUES (?,?,?,?,?,?,?)",
                   (call_id, at_ms, name, json.dumps(arguments, ensure_ascii=False), int(ok), result, duration_ms))

    def add_reply(self, call_id: str, at_ms: int, *, total_ms: float, engine: str, transcribe_ms: float | None = None,
                  model_ms: float | None = None, tool_ms: float | None = None, audio_ms: float | None = None,
                  at: str | None = None, demo: bool = False) -> None:
        self._exec(
            "INSERT INTO replies(call_id, at, at_ms, transcribe_ms, model_ms, tool_ms, audio_ms, total_ms, engine, demo)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (call_id, at or now_iso(), at_ms, transcribe_ms, model_ms, tool_ms, audio_ms, total_ms, engine, int(demo)),
        )

    def add_interruption(self, call_id: str, at_ms: int, silence_ms: float) -> None:
        self._exec("INSERT INTO interruptions(call_id, at_ms, silence_ms) VALUES (?,?,?)", (call_id, at_ms, silence_ms))

    def timeline(self, call_id: str) -> dict:
        return {
            "turns": self._all("SELECT * FROM turns WHERE call_id = ? ORDER BY at_ms, id", (call_id,)),
            "tool_calls": [
                {**row, "arguments": json.loads(row["arguments"])}
                for row in self._all("SELECT * FROM tool_calls WHERE call_id = ? ORDER BY at_ms, id", (call_id,))
            ],
            "replies": self._all("SELECT * FROM replies WHERE call_id = ? ORDER BY at_ms", (call_id,)),
            "interruptions": self._all("SELECT * FROM interruptions WHERE call_id = ? ORDER BY at_ms", (call_id,)),
        }

    def replies(self, since: str | None = None) -> list[dict]:
        if since:
            return self._all("SELECT * FROM replies WHERE at >= ? ORDER BY at", (since,))
        return self._all("SELECT * FROM replies ORDER BY at")

    def interruptions(self, since: str | None = None) -> list[dict]:
        sql = "SELECT i.* FROM interruptions i JOIN calls c ON c.id = i.call_id"
        if since:
            return self._all(sql + " WHERE c.started_at >= ?", (since,))
        return self._all(sql)

    # ---- orders --------------------------------------------------------------------------------------------------

    def create_order(self, *, call_id: str, idempotency_key: str, customer_name: str, phone: str | None,
                     language: str, cart: dict, read_back: str, pickup_at: str, created_at: str | None = None,
                     state: str = "preparing", demo: bool = False) -> tuple[dict, bool]:
        """Insert the order once. Returns (order, created); a repeated key returns the first order unchanged."""
        with self.lock:
            existing = self.db.execute("SELECT * FROM orders WHERE idempotency_key = ?", (idempotency_key,)).fetchone()
            if existing:
                return self._order_row(dict(existing)), False
            cur = self.db.execute(
                "INSERT INTO orders(call_id, idempotency_key, created_at, pickup_at, customer_name, phone, language,"
                " lines, items, subtotal, read_back, state, demo) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (call_id, idempotency_key, created_at or now_iso(), pickup_at, customer_name, phone, language,
                 json.dumps(cart["lines"], ensure_ascii=False), cart["items"], cart["subtotal"], read_back, state,
                 int(demo)),
            )
            row = self.db.execute("SELECT * FROM orders WHERE number = ?", (cur.lastrowid,)).fetchone()
        return self._order_row(dict(row)), True

    @staticmethod
    def _order_row(row: dict) -> dict:
        row["lines"] = json.loads(row["lines"])
        return row

    def orders(self, *, since: str | None = None, limit: int = 200) -> list[dict]:
        sql = "SELECT * FROM orders" + (" WHERE created_at >= ?" if since else "") + " ORDER BY number DESC LIMIT ?"
        params = (since, limit) if since else (limit,)
        return [self._order_row(row) for row in self._all(sql, params)]

    def order(self, number: int) -> dict | None:
        row = self._one("SELECT * FROM orders WHERE number = ?", (number,))
        return self._order_row(row) if row else None

    def order_for_call(self, call_id: str) -> dict | None:
        row = self._one("SELECT * FROM orders WHERE call_id = ? ORDER BY number DESC LIMIT 1", (call_id,))
        return self._order_row(row) if row else None

    def update_held_order(self, number: int, cart: dict, read_back: str) -> dict | None:
        """The caller changed the cart after an order was held for a callback: bring the held order up to date. Only
        an order still waiting for staff (state 'callback') is touched."""
        self._exec("UPDATE orders SET lines = ?, items = ?, subtotal = ?, read_back = ? WHERE number = ? AND state = 'callback'",
                   (json.dumps(cart["lines"], ensure_ascii=False), cart["items"], cart["subtotal"], read_back, number))
        return self.order(number)

    def decide_held_order(self, number: int, accept: bool, pickup_at: str | None = None) -> dict | None:
        """Staff accept (-> preparing, with the pickup time worked out when they decided) or reject (-> rejected) an
        order waiting for a callback. None if it isn't waiting."""
        cur = self._exec("UPDATE orders SET state = ?, pickup_at = COALESCE(?, pickup_at) "
                         "WHERE number = ? AND state = 'callback'",
                         ("preparing" if accept else "rejected", pickup_at if accept else None, number))
        return self.order(number) if cur.rowcount else None

    def set_order_state(self, number: int, state: str) -> dict | None:
        if state not in ORDER_STATES:
            raise ValueError(f"unknown order state {state!r}")
        self._exec("UPDATE orders SET state = ? WHERE number = ?", (state, number))
        return self.order(number)

    # ---- retention and deletion (see orderline/privacy.py) -------------------------------------------------------

    def recordings_before(self, cutoff: str) -> list[dict]:
        """Calls that still point at a recording and started before `cutoff` (an ISO time with an offset)."""
        return self._all("SELECT id, recording FROM calls WHERE recording IS NOT NULL AND datetime(started_at) < datetime(?)",
                         (cutoff,))

    def _delete_where(self, table: str, where: str, params: tuple) -> int:
        return self._exec(f"DELETE FROM {table} WHERE {where}", params).rowcount

    def purge_transcripts(self, cutoff: str) -> dict:
        """What was said and every tool call, for calls that started before `cutoff`."""
        old = "call_id IN (SELECT id FROM calls WHERE datetime(started_at) < datetime(?))"
        return {"turns": self._delete_where("turns", old, (cutoff,)),
                "tool_calls": self._delete_where("tool_calls", old, (cutoff,))}

    def purge_calls(self, cutoff: str) -> dict:
        """Call records (phone number, caller name, cart) and their timings from before `cutoff`, except calls whose
        order is still kept: those stay until the order goes."""
        old = ("call_id IN (SELECT id FROM calls WHERE datetime(started_at) < datetime(?) "
               "AND id NOT IN (SELECT call_id FROM orders))")
        counts = {"replies": self._delete_where("replies", old, (cutoff,)),
                  "interruptions": self._delete_where("interruptions", old, (cutoff,))}
        counts["calls"] = self._delete_where("calls", "datetime(started_at) < datetime(?) AND id NOT IN "
                                             "(SELECT call_id FROM orders)", (cutoff,))
        return counts

    def purge_orders(self, cutoff: str) -> int:
        return self._delete_where("orders", "datetime(created_at) < datetime(?)", (cutoff,))

    def calls_for_phone(self, digits: str) -> list[dict]:
        """Calls whose number has these digits, however it was written (+49 151..., 0049151...)."""
        return [row for row in self._all("SELECT id, phone, recording FROM calls WHERE phone IS NOT NULL")
                if same_number(row["phone"], digits)]

    def delete_calls(self, call_ids: list[str], digits: str) -> dict:
        """Everything about these calls, and every order stored with this number, whatever call it came from."""
        counts = {"orders": 0, "turns": 0, "tool_calls": 0, "replies": 0, "interruptions": 0, "calls": 0}
        marks = ",".join("?" for _ in call_ids) or "''"
        with self.lock:
            rows = self.db.execute("SELECT number, phone, call_id FROM orders").fetchall()
            for row in rows:
                if row["call_id"] in call_ids or same_number(row["phone"], digits):
                    counts["orders"] += self.db.execute("DELETE FROM orders WHERE number = ?", (row["number"],)).rowcount
            for table in ("turns", "tool_calls", "replies", "interruptions"):
                counts[table] = self.db.execute(f"DELETE FROM {table} WHERE call_id IN ({marks})", tuple(call_ids)).rowcount
            counts["calls"] = self.db.execute(f"DELETE FROM calls WHERE id IN ({marks})", tuple(call_ids)).rowcount
        return counts

    def close(self) -> None:
        with self.lock:
            self.db.close()
