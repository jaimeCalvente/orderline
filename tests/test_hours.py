from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from orderline.hours import Hours, round_up
from orderline.session import CallSession
from orderline.store import Store

from .test_session import MENU

TZ = ZoneInfo("Europe/Berlin")
HOURS = MENU.restaurant.hours


def at(day: str, clock: str, seconds: int = 0) -> datetime:
    return datetime.fromisoformat(f"{day}T{clock}:{seconds:02d}").replace(tzinfo=TZ)


def call_at(moment: datetime, language: str = "en", **kw) -> CallSession:
    return CallSession(store=Store(":memory:"), menu=MENU, channel="browser", engine="scripted", language=language,
                       now=lambda: moment, **kw)


# 2026-12-01 is a Tuesday.


def test_an_order_while_open_gets_the_next_slot_after_the_preparation_time():
    quote = HOURS.quote(at("2026-12-01", "12:00"), 20)
    assert quote.orderable and quote.pickup == at("2026-12-01", "12:20")
    assert HOURS.quote(at("2026-12-01", "12:01", 30), 20).pickup == at("2026-12-01", "12:25")   # rounded up to 5 min
    assert round_up(at("2026-12-01", "12:00"), 5) == at("2026-12-01", "12:00")


def test_the_last_orders_before_closing_and_the_closing_time_itself():
    assert HOURS.quote(at("2026-12-01", "20:40"), 20).pickup == at("2026-12-01", "21:00")    # pickup exactly at closing
    late = HOURS.quote(at("2026-12-01", "20:55"), 20)                                          # closing time minus 5 minutes
    assert not late.orderable and late.reason == "too_late"
    assert late.next_open == at("2026-12-02", "11:00") and late.next_pickup == at("2026-12-02", "11:20")
    assert HOURS.quote(at("2026-12-01", "21:00"), 20).reason == "closed"


def test_before_opening_and_on_the_closed_monday():
    early = HOURS.quote(at("2026-12-01", "10:30"), 20)
    assert not early.orderable and early.next_open == at("2026-12-01", "11:00") and early.next_pickup == at("2026-12-01", "11:20")
    monday = HOURS.quote(at("2026-11-30", "12:00"), 20)
    assert monday.reason == "closed" and monday.next_open == at("2026-12-01", "11:00")


def test_holidays_and_short_days():
    christmas = HOURS.quote(at("2026-12-25", "12:00"), 20)
    assert christmas.reason == "holiday" and christmas.holiday["en"] == "Christmas Day"
    assert christmas.next_open == at("2026-12-27", "11:00")                      # 26th is closed too
    eve = HOURS.quote(at("2026-12-24", "12:00"), 20)
    assert eve.orderable and eve.closes_at == at("2026-12-24", "15:00")
    assert not HOURS.quote(at("2026-12-24", "14:45"), 20).orderable             # pickup 15:05 is after the early closing


def test_the_yaml_is_validated():
    with pytest.raises(ValueError, match="closing must be after opening"):
        Hours.from_yaml({"weekly": {"mon": ["12:00-11:00"]}})


def test_the_refusal_is_written_by_code_in_each_language():
    said = {}
    for language in ("de", "en", "es"):
        call = call_at(at("2026-12-01", "20:55"), language)
        error = call.run_tool("add_item", {"item": "elote"})["error"]
        said[language] = error
        assert call.cart.lines == [] and call.store.orders() == []
    assert "too late to order for pickup before we close" in said["en"] and "tomorrow 11:00 am" in said["en"]
    assert "11:20 am" in said["en"] and "Tell the caller exactly" in said["en"]
    assert "zu spät" in said["de"] and "morgen 11:00 Uhr" in said["de"] and "11:20 Uhr" in said["de"]
    assert "demasiado tarde" in said["es"] and "mañana las 11:00" in said["es"]


def test_a_holiday_is_named_and_the_next_opening_offered():
    error = call_at(at("2026-12-25", "12:00"), "de").run_tool("add_item", {"item": "elote"})["error"]
    assert "den ersten Weihnachtsfeiertag" in error and "am Sonntag 11:00 Uhr" in error
    monday = call_at(at("2026-11-30", "12:00")).run_tool("add_item", {"item": "elote"})["error"]
    assert "closed right now" in monday and "tomorrow 11:00 am" in monday


def test_a_call_that_runs_past_closing_cannot_confirm():
    clock = {"now": at("2026-12-01", "20:20")}
    call = CallSession(store=Store(":memory:"), menu=MENU, channel="browser", engine="scripted", language="en",
                       now=lambda: clock["now"])
    call.caller_said("One elote, that's all.")
    assert "done" in call.run_tool("add_item", {"item": "elote"})
    call.run_tool("read_back")
    call.caller_said("Yes, for Tom.")
    clock["now"] = at("2026-12-01", "20:50")           # pickup would be 21:10
    assert "too late" in call.run_tool("confirm_order", {"customer_name": "Tom"})["error"]
    assert call.store.orders() == []


def test_the_promised_pickup_time_comes_from_the_slot_calculator():
    call = call_at(at("2026-12-01", "12:46", 20), "en")
    call.caller_said("One elote, that's all.")
    call.run_tool("add_item", {"item": "elote"})
    call.run_tool("read_back")
    call.caller_said("Yes, for Tom.")
    said = call.run_tool("confirm_order", {"customer_name": "Tom"})["say"]
    assert "ready at 1:10 pm" in said                                            # 13:06:20 rounded up to the 5-minute slot
    assert call.order["pickup_at"] == "2026-12-01T13:10+01:00"
    info = call_at(at("2026-12-01", "12:00")).run_tool("menu_info", {"question": "When can I pick up?"})["done"]
    assert "picked up at 12:20 pm" in info
    closed = call_at(at("2026-11-30", "12:00")).run_tool("menu_info", {"question": "Are you open?"})["done"]
    assert "closed right now" in closed


def test_demo_calls_and_menus_without_hours_are_not_restricted():
    demo = call_at(at("2026-11-30", "12:00"), demo=True)
    assert "done" in demo.run_tool("add_item", {"item": "elote"})
    assert "done" in call_at(at("2026-11-30", "12:00"), enforce_hours=False).run_tool("add_item", {"item": "elote"})


def menu_without_hours(tmp_path):
    import yaml

    from orderline.menu import MENUS_DIR

    raw = yaml.safe_load((MENUS_DIR / "tres-molinos.yaml").read_text(encoding="utf-8"))
    del raw["restaurant"]["hours"]
    path = tmp_path / "no-hours.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    return path


def test_outside_demo_mode_a_menu_without_hours_refuses_to_start(tmp_path):
    from orderline.app import create_app
    from orderline.config import Settings

    menu = menu_without_hours(tmp_path)
    with pytest.raises(RuntimeError, match="no 'hours:' block"):
        create_app(Settings(data_dir=tmp_path / "prod", menu_path=menu, demo=False, allowed_hosts=("testserver",)))
    create_app(Settings(data_dir=tmp_path / "demo", menu_path=menu, demo=True, allowed_hosts=("testserver",))).state.store.close()
