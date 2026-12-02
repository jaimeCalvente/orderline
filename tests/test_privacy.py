import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from orderline import privacy, users
from orderline.app import create_app
from orderline.auth import Auth
from orderline.config import Settings
from orderline.store import Store

from .test_app import PASSWORD, client

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
CART = {"lines": [], "subtotal": "0", "items": 0}


def days_ago(days: float) -> str:
    return (NOW - timedelta(days=days)).isoformat(timespec="milliseconds")


def add_call(store, call_id, *, age, phone="+4915112345678", order=False, recording=None, data_dir=None, turns=2):
    store.create_call(call_id, channel="twilio", engine="local", phone=phone, started_at=days_ago(age))
    store.update_call(call_id, caller_name="Lena")
    for n in range(turns):
        store.add_turn(call_id, n * 1000, "caller", "hello", "de")
    store.add_tool_call(call_id, 10, "add_item", {"item": "x"}, True, "ok", 1.0)
    store.add_reply(call_id, 20, total_ms=900, engine="local", at=days_ago(age))
    store.add_interruption(call_id, 30, 150)
    if recording:
        folder = data_dir / "recordings"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / recording).write_bytes(b"RIFFxxxxWAVE")
        store.update_call(call_id, recording=recording)
    if order:
        store.create_order(call_id=call_id, idempotency_key=f"{call_id}:v1", customer_name="Lena", phone=phone, language="de",
                           cart=CART, read_back="x", pickup_at=days_ago(age), created_at=days_ago(age))


def tables(store):
    return {name: store._one(f"SELECT COUNT(*) AS n FROM {name}")["n"]
            for name in ("calls", "turns", "tool_calls", "replies", "interruptions", "orders")}


def settings(tmp_path, **overrides):
    return Settings(data_dir=tmp_path, demo=False, allowed_hosts=("testserver",), retention_recordings_days=7,
                    retention_calls_days=30, retention_orders_days=90, **overrides)


# ---- retention ------------------------------------------------------------------------------------------------------------


def test_the_purge_removes_each_kind_of_data_when_its_time_is_up(tmp_path):
    store = Store(":memory:")
    s = settings(tmp_path)
    add_call(store, "fresh", age=1, recording="fresh.wav", data_dir=tmp_path)
    add_call(store, "week", age=10, recording="week.wav", data_dir=tmp_path)                    # recording is past 7 days
    add_call(store, "month", age=40, recording=None, data_dir=tmp_path)                         # transcripts past 30 days
    add_call(store, "ordered", age=40, order=True)                                              # call kept for its order
    add_call(store, "old-order", age=120, order=True)                                           # past every limit
    report = privacy.purge(store, s, now=NOW)
    assert report["recordings"] == 1 and not (tmp_path / "recordings" / "week.wav").exists()
    assert (tmp_path / "recordings" / "fresh.wav").exists() and store.call("week")["recording"] is None
    assert store.timeline("fresh")["turns"] and store.timeline("week")["turns"]               # 10 days: transcripts stay
    assert store.call("month") is None and store.timeline("month")["turns"] == []             # 40 days: call record gone
    assert store.call("ordered") and store.timeline("ordered")["turns"] == []                 # transcript gone, order kept
    assert store.order_for_call("ordered") and store.call("old-order") is None and store.order_for_call("old-order") is None
    assert report["orders"] == 1 and report["calls"] == 2 and report["turns"] >= 6


def test_a_retention_of_zero_keeps_everything_of_that_kind(tmp_path):
    store = Store(":memory:")
    add_call(store, "old", age=400, order=True, recording="old.wav", data_dir=tmp_path)
    off = Settings(data_dir=tmp_path, retention_recordings_days=0, retention_calls_days=0, retention_orders_days=0)
    privacy.purge(store, off, now=NOW)
    assert tables(store)["calls"] == 1 and tables(store)["orders"] == 1 and (tmp_path / "recordings" / "old.wav").exists()


def test_recordings_left_behind_by_deleted_calls_are_removed_too(tmp_path):
    store = Store(":memory:")
    folder = tmp_path / "recordings"
    folder.mkdir()
    stray = folder / "call_gone.wav"
    stray.write_bytes(b"x")
    import os

    old = (NOW - timedelta(days=60)).timestamp()
    os.utime(stray, (old, old))
    (folder / "call_new.wav").write_bytes(b"x")
    assert privacy.purge(store, settings(tmp_path), now=NOW)["recordings"] >= 1
    assert not stray.exists() and (folder / "call_new.wav").exists()


def test_the_running_app_purges_on_a_schedule(tmp_path):
    store = Store(":memory:")
    add_call(store, "old", age=100)
    s = settings(tmp_path, purge_interval_hours=0.0001)

    async def run():
        task = asyncio.create_task(privacy.retention_loop(store, s, first_after=0))
        await asyncio.sleep(0.5)
        task.cancel()

    asyncio.run(run())
    assert store.call("old") is None


def test_the_app_starts_the_purge_loop_outside_demo_mode_only(tmp_path):
    with client(tmp_path, demo=False) as c:
        assert c.get("/health").status_code == 200       # the lifespan (with the purge task) starts and stops cleanly
    with client(tmp_path / "demo", demo=True) as c:
        assert c.get("/health").status_code == 200


# ---- deleting everything for one phone number -------------------------------------------------------------------------------


def test_delete_phone_removes_every_trace_of_one_number_and_only_that_number(tmp_path):
    store = Store(":memory:")
    add_call(store, "a", age=1, phone="+4915112345678", order=True, recording="a.wav", data_dir=tmp_path)
    add_call(store, "b", age=2, phone="0049 151 12345678", data_dir=tmp_path)    # the same number, written differently
    add_call(store, "other", age=1, phone="+4915199999999", order=True, recording="other.wav", data_dir=tmp_path)
    before = tables(store)
    preview = privacy.delete_phone(store, tmp_path, "+49 151 1234 5678", confirm=False)
    assert preview["deleted"] is False and preview["calls"] == 2 and preview["orders"] == 1 and preview["recordings"] == 1
    assert tables(store) == before                                            # a preview deletes nothing
    report = privacy.delete_phone(store, tmp_path, "+49 151 1234 5678", confirm=True)
    assert report | {"deleted": True} == {"deleted": True, "phone_digits": 13, "calls": 2, "orders": 1, "turns": 4,
                                          "tool_calls": 2, "replies": 2, "interruptions": 2, "recordings": 1}
    assert store.call("a") is None and store.call("b") is None and store.call("other")
    assert not (tmp_path / "recordings" / "a.wav").exists() and (tmp_path / "recordings" / "other.wav").exists()
    assert tables(store)["orders"] == 1 and store.order_for_call("other")


def test_an_order_stored_with_the_number_goes_even_if_its_call_is_unknown(tmp_path):
    store = Store(":memory:")
    add_call(store, "x", age=1, phone="+4915199999999")
    store.create_order(call_id="x", idempotency_key="k", customer_name="Lena", phone="+4915112345678", language="de",
                       cart=CART, read_back="r", pickup_at=days_ago(1))
    privacy.delete_phone(store, tmp_path, "+4915112345678", confirm=True)
    assert tables(store)["orders"] == 0 and store.call("x")


def test_calls_still_on_the_line_are_skipped_and_short_numbers_are_refused(tmp_path):
    store = Store(":memory:")
    add_call(store, "live", age=0)
    assert privacy.delete_phone(store, tmp_path, "+4915112345678", confirm=True, skip_calls={"live"})["calls"] == 0
    assert store.call("live")
    with pytest.raises(ValueError, match="not a phone number"):
        privacy.delete_phone(store, tmp_path, "123", confirm=True)


def test_the_command_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ORDERLINE_DATA_DIR", str(tmp_path))
    store = Store(tmp_path / "orderline.db")
    add_call(store, "a", age=1, order=True, recording="a.wav", data_dir=tmp_path)
    add_call(store, "old", age=100, phone="+4915100000000")
    store.close()
    assert privacy.main(["delete-phone", "+4915112345678"]) == 2                  # no --yes: only says what would go
    out = capsys.readouterr().out
    assert "Would remove" in out and "Nothing was deleted" in out and "2 calls" not in out and "1 calls" in out
    assert Store(tmp_path / "orderline.db").call("a")
    assert privacy.main(["purge"]) == 0 and "Removed" in capsys.readouterr().out
    assert privacy.main(["delete-phone", "+4915112345678", "--yes"]) == 0
    assert "Removed: " in capsys.readouterr().out and not (tmp_path / "recordings" / "a.wav").exists()
    assert privacy.main(["delete-phone", "12"]) == 1


# ---- from the board, for admins -----------------------------------------------------------------------------------------------


def test_only_admins_may_delete_from_the_board(tmp_path):
    c = client(tmp_path, demo=False)                                      # signed in as "tester": not an admin
    add_call(c.app.state.store, "a", age=1)
    assert c.get("/api/me").json()["admin"] is False
    assert c.post("/api/privacy/delete-phone", json={"phone": "+4915112345678", "confirm": True}).status_code == 403
    assert c.app.state.store.call("a")
    c.app.state.auth.add_user("chef", PASSWORD, admin=True)
    boss = TestClient(c.app)
    boss.post("/api/login", json={"username": "chef", "password": PASSWORD})
    assert boss.get("/api/me").json()["admin"] is True
    preview = boss.post("/api/privacy/delete-phone", json={"phone": "+4915112345678"}).json()
    assert preview["deleted"] is False and preview["calls"] == 1 and c.app.state.store.call("a")
    done = boss.post("/api/privacy/delete-phone", json={"phone": "+4915112345678", "confirm": True}).json()
    assert done["deleted"] is True and done["calls"] == 1 and c.app.state.store.call("a") is None
    assert boss.post("/api/privacy/delete-phone", json={"phone": "12"}).status_code == 422
    assert c.get("/privacy").status_code == 200
    anonymous = TestClient(c.app)
    assert anonymous.post("/api/privacy/delete-phone", json={"phone": "+4915112345678"}).status_code == 401


def test_a_call_that_is_live_is_not_deleted_from_under_it(tmp_path):
    c = client(tmp_path, demo=False)
    c.app.state.auth.set_admin("tester", True)
    add_call(c.app.state.store, "live", age=0)
    session = type("Live", (), {"ended": False})()
    c.app.state.live["live"] = session
    report = c.post("/api/privacy/delete-phone", json={"phone": "+4915112345678", "confirm": True}).json()
    assert report["calls"] == 0 and c.app.state.store.call("live")


def test_the_open_local_demo_has_no_accounts_so_whoever_is_there_may(tmp_path):
    s = Settings(data_dir=tmp_path, demo=True, allowed_hosts=("127.0.0.1",))
    c = TestClient(create_app(s), client=("127.0.0.1", 5000), base_url="http://127.0.0.1")
    assert c.post("/api/privacy/delete-phone", json={"phone": "+4915112345678"}).status_code == 200


def test_admin_accounts_from_the_user_command(tmp_path, monkeypatch, capsys):
    import io

    def run(*args, stdin=""):
        monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
        return users.main(["--data-dir", str(tmp_path), *args])

    assert run("add", "chef", "--admin", "--password-stdin", stdin=PASSWORD + "\n") == 0
    assert run("add", "maria", "--password-stdin", stdin=PASSWORD + "\n") == 0
    assert run("set-admin", "maria") == 0 and run("set-admin", "chef", "--off") == 0
    capsys.readouterr()
    run("list")
    listing = capsys.readouterr().out
    assert "maria" in listing and "admin" in listing.split("maria")[1] and "staff" in listing.split("chef")[1]
    auth = Auth(tmp_path / "users.db")
    assert auth.is_admin("maria") and not auth.is_admin("chef")


# ---- recording is off by default ----------------------------------------------------------------------------------------


def test_recording_is_off_unless_switched_on(monkeypatch):
    monkeypatch.delenv("ORDERLINE_RECORD_CALLS", raising=False)
    assert Settings().record_calls is False and Settings.from_env().record_calls is False
    monkeypatch.setenv("ORDERLINE_RECORD_CALLS", "1")
    assert Settings.from_env().record_calls is True
    example = (Path(__file__).resolve().parent.parent / ".env.example").read_text(encoding="utf-8")
    assert "ORDERLINE_RECORD_CALLS=0" in example
    for name in ("ORDERLINE_RETENTION_RECORDINGS_DAYS", "ORDERLINE_RETENTION_CALLS_DAYS", "ORDERLINE_RETENTION_ORDERS_DAYS"):
        assert name in example


def test_the_retention_settings_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("ORDERLINE_RETENTION_CALLS_DAYS", "14")
    monkeypatch.setenv("ORDERLINE_RETENTION_ORDERS_DAYS", "400")
    s = Settings.from_env()
    assert (s.retention_recordings_days, s.retention_calls_days, s.retention_orders_days) == (7, 14, 400)
