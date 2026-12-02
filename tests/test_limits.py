import asyncio
from decimal import Decimal

from fastapi.testclient import TestClient

from orderline.app import create_app
from orderline.config import Settings
from orderline.session import (
    IDLE_GOODBYE,
    IDLE_PROMPT,
    MAX_LENGTH_GOODBYE,
    CallLimits,
    CallSession,
    is_withheld,
)
from orderline.store import Store
from orderline.voice.limits import watch

from .test_session import MENU, NOON, Clock, session


def timed(**limits) -> tuple[CallSession, Clock]:
    clock = Clock()
    return session(clock=clock, limits=CallLimits(**limits)), clock


# ---- idle timeout -----------------------------------------------------------------------------------------------------


def test_a_silent_caller_gets_one_prompt_then_the_call_ends():
    call, clock = timed(idle_seconds=20)
    clock.t = 19
    assert call.tick() is None
    clock.t = 20
    assert call.tick() == ("say", IDLE_PROMPT["en"])
    clock.t = 39
    assert call.tick() is None                         # the prompt restarted the silence
    clock.t = 40
    assert call.tick() == ("hangup", IDLE_GOODBYE["en"])
    assert call.limit_hit == "idle" and call.tick() is None
    assert any("no answer after the idle prompt" in t["text"] for t in call.store.timeline(call.id)["turns"])


def test_speech_resets_the_idle_timer_and_the_prompt():
    call, clock = timed(idle_seconds=20)
    clock.t = 20
    assert call.tick()[0] == "say"
    clock.t = 30
    call.caller_said("Hello, a taco please.", "en")
    clock.t = 49
    assert call.tick() is None
    clock.t = 50
    assert call.tick() == ("say", IDLE_PROMPT["en"])   # a new silence gets its own prompt


def test_the_agent_speaking_is_not_idle_time():
    call, clock = timed(idle_seconds=20)
    call.busy = True
    clock.t = 100
    assert call.tick() is None
    call.busy = False
    call.mark_activity()
    clock.t = 119
    assert call.tick() is None


def test_idle_messages_follow_the_callers_language():
    call, clock = timed(idle_seconds=5)
    call.language = "de"
    clock.t = 5
    assert call.tick() == ("say", IDLE_PROMPT["de"])
    clock.t = 10
    assert call.tick() == ("hangup", IDLE_GOODBYE["de"])


# ---- maximum length ---------------------------------------------------------------------------------------------------


def test_a_call_ends_at_the_maximum_length_however_busy_it_is():
    call, clock = timed(max_call_seconds=480, idle_seconds=20)
    for second in range(0, 480, 10):
        clock.t = second
        call.caller_said("one more thing", "en")       # talking the whole time
        assert call.tick() is None
    clock.t = 480
    assert call.tick() == ("hangup", MAX_LENGTH_GOODBYE["en"])
    assert call.limit_hit == "max_duration"


def test_the_defaults_are_eight_minutes_and_twenty_seconds():
    limits = CallLimits()
    assert (limits.max_call_seconds, limits.idle_seconds) == (480, 20)
    settings = Settings()
    assert (settings.max_call_seconds, settings.idle_seconds) == (480, 20)
    assert (settings.max_concurrent_calls, settings.order_max_total, settings.order_max_items) == (4, Decimal("80"), 15)


def test_the_limits_are_read_from_the_environment(monkeypatch):
    for name, value in {"ORDERLINE_MAX_CALL_SECONDS": "300", "ORDERLINE_IDLE_SECONDS": "15",
                        "ORDERLINE_MAX_CONCURRENT_CALLS": "2", "ORDERLINE_ORDER_MAX_TOTAL": "55.50",
                        "ORDERLINE_ORDER_MAX_ITEMS": "9"}.items():
        monkeypatch.setenv(name, value)
    settings = Settings.from_env()
    assert CallLimits.from_settings(settings) == CallLimits(300, 15, Decimal("55.50"), 9)
    assert settings.max_concurrent_calls == 2


def test_the_watchdog_speaks_once_and_hangs_up():
    call, clock = timed(idle_seconds=20)
    spoken, hung_up = [], []

    async def say(words):
        spoken.append((clock.t, words))

    async def hang_up():
        hung_up.append(clock.t)

    async def sleep(seconds):
        clock.t += seconds

    asyncio.run(watch(call, say=say, hang_up=hang_up, sleep=sleep))
    assert spoken == [(20, IDLE_PROMPT["en"]), (40, IDLE_GOODBYE["en"])] and hung_up == [40]


# ---- big orders -------------------------------------------------------------------------------------------------------


def read_back(call, *lines):
    call.caller_said("That's all.", "en")
    for item, quantity in lines:
        call.run_tool("add_item", {"item": item, "quantity": quantity})
    assert "say" in call.run_tool("read_back")
    call.caller_said("Yes, that's right.", "en")


def test_an_order_over_eighty_euros_is_held_for_a_staff_callback():
    call = session()
    read_back(call, ("taco al pastor", 20), ("carnitas burrito", 1))     # 75.00 + 11.50
    result = call.run_tool("confirm_order", {"customer_name": "Marisol"})
    assert "error" in result and "not confirmed" in result["error"].lower() and "call the caller back" in result["error"]
    assert "pickup time" in result["error"] and "say goodbye" in result["error"]
    held = call.store.order_for_call(call.id)
    assert held["state"] == "callback" and held["subtotal"] == "86.50" and call.order["number"] == held["number"]
    assert call.stage == "staff" and not call.cart.confirmed
    reason = call.store.call(call.id)["staff_reason"]
    assert "staff callback" in reason and "€86.50" in reason and "€80.00" in reason
    again = call.run_tool("confirm_order", {"customer_name": "Marisol"})       # no second held order
    assert "error" in again and len(call.store.orders()) == 1
    call.end()
    assert call.store.call(call.id)["outcome"] == "staff"


def test_an_order_over_fifteen_items_is_held_too():
    call = session()
    read_back(call, ("taco al pastor", 16))                                    # 60.00, but 16 items
    result = call.run_tool("confirm_order", {"customer_name": "Marisol"})
    assert "error" in result and call.store.order_for_call(call.id)["state"] == "callback"
    assert "16 items is more than 15" in call.store.call(call.id)["staff_reason"]


def test_an_order_at_the_limits_is_confirmed_as_usual():
    call = session()
    read_back(call, ("taco al pastor", 15))                                    # 15 items, 56.25
    assert "say" in call.run_tool("confirm_order", {"customer_name": "Marisol"})
    assert call.store.order_for_call(call.id)["state"] == "preparing"
    exactly = session(limits=CallLimits(order_max_total=Decimal("7.50")))
    read_back(exactly, ("taco al pastor", 2))                                  # exactly 7.50
    assert "say" in exactly.run_tool("confirm_order", {"customer_name": "Marisol"})


def test_the_limits_can_be_changed():
    call = session(limits=CallLimits(order_max_total=Decimal("10"), order_max_items=2))
    read_back(call, ("taco al pastor", 3))
    assert "error" in call.run_tool("confirm_order", {"customer_name": "Marisol"})
    assert "3 items is more than 2" in call.store.call(call.id)["staff_reason"]


def test_a_held_order_with_a_withheld_number_says_staff_cannot_call_back():
    call = CallSession(store=Store(":memory:"), menu=MENU, channel="twilio", engine="local", phone="anonymous",
                       language="en", clock=Clock(), now=lambda: NOON)
    read_back(call, ("taco al pastor", 16))
    error = call.run_tool("confirm_order", {"customer_name": "Marisol"})["error"]
    assert "withheld" in error and "ask for a member of staff" in error and "call the caller back" not in error


# ---- withheld numbers -------------------------------------------------------------------------------------------------


def test_withheld_numbers_are_recognised():
    for number in ("anonymous", "Anonymous", "", "restricted", "+266696687", "+86282452253", "unavailable", "+7378742833"):
        assert is_withheld(number), number
    for number in ("+4915112345678", "+493023125043", None):
        assert not is_withheld(number), number


def test_a_withheld_call_is_flagged_on_the_board_and_in_the_call_list(tmp_path):
    settings = Settings(data_dir=tmp_path, demo=False, allowed_hosts=("testserver",))
    app = create_app(settings)
    c = TestClient(app)
    app.state.auth.add_user("tester", "correct horse battery")
    c.post("/api/login", json={"username": "tester", "password": "correct horse battery"})
    hidden = CallSession(store=app.state.store, menu=MENU, channel="twilio", engine="local", phone="anonymous",
                         now=app.state.now)
    shown = CallSession(store=app.state.store, menu=MENU, channel="twilio", engine="local", phone="+4915112345678",
                        now=app.state.now)
    app.state.live[hidden.id], app.state.live[shown.id] = hidden, shown
    flags = {row["id"]: row["phone_withheld"] for row in c.get("/api/calls").json()}
    assert flags == {hidden.id: True, shown.id: False}
    live = {call["id"]: call["phone_withheld"] for call in c.get("/api/board").json()["live"]}
    assert live == {hidden.id: True, shown.id: False}
    assert c.get(f"/api/calls/{hidden.id}").json()["call"]["phone_withheld"] is True
    # The call still works: a withheld number is allowed, only flagged.
    assert hidden.run_tool("add_item", {"item": "taco al pastor"})["done"]


def test_held_orders_are_marked_on_the_board_and_not_counted_as_revenue(tmp_path):
    settings = Settings(data_dir=tmp_path, demo=False, allowed_hosts=("testserver",))
    app = create_app(settings)
    c = TestClient(app)
    app.state.auth.add_user("tester", "correct horse battery")
    c.post("/api/login", json={"username": "tester", "password": "correct horse battery"})
    call = CallSession(store=app.state.store, menu=MENU, channel="twilio", engine="local", phone="+4915112345678",
                       now=app.state.now)
    read_back(call, ("taco al pastor", 16))
    call.run_tool("confirm_order", {"customer_name": "Marisol"})
    board = c.get("/api/board").json()
    assert board["callbacks"] == 1 and board["revenue"] == "0"
    (order,) = c.get("/api/orders").json()
    assert order["state"] == "callback"
    # Staff phone the caller, then release the order to the kitchen.
    assert c.post(f"/api/orders/{order['number']}/decision", json={"decision": "accept"}).json()["state"] == "preparing"
    assert c.get("/api/board").json()["revenue"] == "60.00"


def test_an_unread_big_cart_is_not_held_it_is_sent_back_to_the_read_back():
    call = session()
    call.caller_said("Lots of tacos.", "en")
    call.run_tool("add_item", {"item": "taco al pastor", "quantity": 16})
    result = call.run_tool("confirm_order", {"customer_name": "Marisol"})
    assert "read_back" in result["error"] and call.store.orders() == [] and call.stage != "staff"
