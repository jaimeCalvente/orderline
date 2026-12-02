import asyncio
from urllib.parse import parse_qs

import httpx
from fastapi.testclient import TestClient

from orderline.app import create_app
from orderline.config import Settings
from orderline.events import EventBus
from orderline.session import TRANSFER_WAIT, CallLimits
from orderline.store import Store
from orderline.transfer import CONNECTING, NOBODY, Transfers, TwilioRest
from orderline.voice.limits import watch
from orderline.voice.routes import BUSY_TRANSFER, twilio_signature

from .test_app import PASSWORD, client
from .test_limits import read_back
from .test_session import Clock, session

PUBLIC = "https://orders.example.test"


def settings(tmp_path=".", **overrides) -> Settings:
    base = dict(data_dir=tmp_path, demo=False, allowed_hosts=("testserver",), twilio_auth_token="secret",
                twilio_account_sid="AC123", twilio_from="+4930999000", public_url=PUBLIC, staff_phone="+4930123456",
                staff_sms_to="+4915100000")
    return Settings(**(base | overrides))


class FakeTwilio:
    """Stands in for api.twilio.com: records every request; `fail` makes the call-update (not the SMS) fail."""

    def __init__(self, fail_update=False, fail_all=False):
        self.requests: list[httpx.Request] = []
        self.fail_update, self.fail_all = fail_update, fail_all

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail_all or (self.fail_update and "/Calls/" in request.url.path):
            return httpx.Response(500, json={"message": "boom"})
        return httpx.Response(201, json={"sid": "ok"})

    def form(self, index=-1) -> dict:
        return {k: v[0] for k, v in parse_qs(self.requests[index].content.decode()).items()}


def transfers(s=None, **fake) -> tuple[Transfers, FakeTwilio, Store]:
    s = s or settings()
    twilio = FakeTwilio(**fake)
    store = Store(":memory:")
    rest = TwilioRest(s, http=httpx.AsyncClient(transport=httpx.MockTransport(twilio)))
    return Transfers(s, store, EventBus(), rest), twilio, store


def live_session(store, language="en", **kw):
    call = session(store, language=language, **kw)
    call.call_sid = "CA999"
    call.transfer_available = True
    return call


# ---- the REST calls ---------------------------------------------------------------------------------------------------


def test_a_transfer_replaces_the_live_calls_twiml_with_a_dial_to_the_staff_phone():
    t, twilio, store = transfers()
    call = live_session(store, "de")
    assert asyncio.run(t.start(call)) is True
    (request,) = twilio.requests
    assert request.url == "https://api.twilio.com/2010-04-01/Accounts/AC123/Calls/CA999.json"
    assert request.headers["authorization"].startswith("Basic ")
    twiml = twilio.form()["Twiml"]
    assert "<Dial " in twiml and "<Number>+4930123456</Number>" in twiml and 'timeout="25"' in twiml
    assert f"transfer-result?call={call.id}" in twiml.replace("&amp;", "&")
    assert 'language="de-DE"' in twiml and CONNECTING["de"] in twiml
    assert any("transferred" in turn["text"] for turn in store.timeline(call.id)["turns"])


def test_an_apology_is_said_first_by_twilios_own_voice():
    t, twilio, store = transfers()
    call = live_session(store)
    assert asyncio.run(t.start(call, apology="Sorry, something went wrong.")) is True
    twiml = twilio.form()["Twiml"]
    assert twiml.index("Sorry, something went wrong.") < twiml.index("<Dial") and CONNECTING["en"] not in twiml


def test_a_failed_transfer_returns_false_and_sends_an_sms_ticket():
    t, twilio, store = transfers(fail_update=True)
    call = live_session(store)
    call.caller_said("I want to talk to someone about catering.")
    call.run_tool("transfer_to_staff", {"reason": "catering"})
    assert asyncio.run(t.start(call)) is False
    _update, sms = twilio.requests
    assert sms.url.path.endswith("/Messages.json")
    form = twilio.form()
    assert form["To"] == "+4915100000" and form["From"] == "+4930999000"
    assert "transfer failed" in form["Body"] and "catering" in form["Body"] and "+493023125043" in form["Body"]


def test_without_a_staff_phone_or_credentials_nothing_is_sent():
    for overrides in ({"staff_phone": None}, {"twilio_account_sid": None}, {"public_url": None}):
        t, twilio, store = transfers(settings(**overrides))
        assert not t.available
        assert asyncio.run(t.start(live_session(store))) is False and twilio.requests == []


def test_when_nobody_answers_the_caller_hears_it_and_staff_get_an_sms_ticket():
    t, twilio, store = transfers()
    call = live_session(store, "es")
    call.caller_said("¿Puedo hablar con alguien?", "es")
    call.run_tool("add_item", {"item": "elote", "quantity": 2})
    call.run_tool("transfer_to_staff", {"reason": "quiere hablar con alguien"})
    twiml = asyncio.run(t.result("no-answer", call_id=call.id))
    assert NOBODY["es"] in twiml and "<Hangup/>" in twiml and 'language="es-ES"' in twiml
    (sms,) = twilio.requests
    body = twilio.form()["Body"]
    assert "nobody answered (no-answer)" in body and "2x Elote" in body and "quiere hablar con alguien" in body
    assert sms.url.path.endswith("/Messages.json")


def test_when_staff_answered_nothing_more_happens():
    t, twilio, store = transfers()
    twiml = asyncio.run(t.result("completed", call_id=live_session(store).id))
    assert "<Hangup/>" in twiml and "<Say" not in twiml and twilio.requests == []


def test_a_ticket_for_a_call_without_a_session_comes_from_the_server_side_transfer_ticket():
    t, twilio, _ = transfers()
    twiml = t.dial_twiml("de", caller="+4915155555", why="all lines busy").replace("&amp;", "&")
    assert "+4915155555" not in twiml and "4915155555" not in twiml and "busy" not in twiml.split("action=")[1].split(" ")[0]
    ticket_id = twiml.split("transfer-result?t=")[1].split('"')[0]
    answer = asyncio.run(t.result("busy", ticket=ticket_id))
    assert NOBODY["de"] in answer          # the ticket carried the language
    body = twilio.form()["Body"]
    assert "all lines busy: nobody answered (busy)" in body and "+4915155555" in body


def test_transfer_tickets_expire_and_unknown_ones_are_harmless(monkeypatch):
    import time as _time

    from orderline import transfer as module

    t, twilio, _ = transfers()
    ticket_id = t.new_ticket("+4915155555", "busy", "en")
    assert t.ticket(ticket_id)["caller"] == "+4915155555"
    now = _time.monotonic()
    monkeypatch.setattr(module.time, "monotonic", lambda: now + module.TICKET_TTL + 1)
    assert t.ticket(ticket_id) is None
    asyncio.run(t.result("no-answer", ticket=ticket_id))
    assert "+4915155555" not in twilio.form()["Body"] and "number withheld" in twilio.form()["Body"]
    assert t.ticket("made-up") is None


# ---- the route Twilio calls when the dial ends --------------------------------------------------------------------------


def test_the_dial_result_route_checks_twilios_signature(tmp_path):
    c = TestClient(create_app(settings(tmp_path)))
    twilio = FakeTwilio()
    c.app.state.transfers.rest = TwilioRest(c.app.state.settings,
                                            http=httpx.AsyncClient(transport=httpx.MockTransport(twilio)))
    path = "/twilio/transfer-result?t=" + c.app.state.transfers.new_ticket("+4915155555", "all lines busy", "en")
    form = {"DialCallStatus": "no-answer"}
    assert c.post(path, data=form, headers={"X-Twilio-Signature": "wrong"}).status_code == 403
    assert twilio.requests == []
    good = twilio_signature("secret", PUBLIC + path, form)
    reply = c.post(path, data=form, headers={"X-Twilio-Signature": good})
    assert reply.status_code == 200 and NOBODY["en"] in reply.text and len(twilio.requests) == 1
    done = {"DialCallStatus": "completed"}
    reply = c.post(path, data=done, headers={"X-Twilio-Signature": twilio_signature("secret", PUBLIC + path, done)})
    assert "<Hangup/>" in reply.text and len(twilio.requests) == 1


# ---- the call session and the watchdog -----------------------------------------------------------------------------------


def test_the_transfer_tool_connects_the_caller_when_a_transfer_is_set_up():
    clock = Clock()
    call = live_session(Store(":memory:"), clock=clock)
    call.caller_said("Can I speak to a person, please?")
    assert call.run_tool("transfer_to_staff", {"reason": "wants a person"})["say"] == CONNECTING["en"]
    assert call.stage == "staff" and call.transfer_pending == "wants a person"
    call.busy = True                         # the agent is still saying "I'm connecting you..."
    clock.t = 2
    assert call.tick() is None
    call.busy = False
    assert call.tick() == ("transfer", "") and call.tick() is None     # once


def test_a_transfer_does_not_wait_forever_for_the_agent_to_stop_talking():
    clock = Clock()
    call = live_session(Store(":memory:"), clock=clock)
    call.caller_said("Can I speak to a person, please?")
    call.run_tool("transfer_to_staff", {"reason": "wants a person"})
    call.busy = True
    clock.t = TRANSFER_WAIT
    assert call.tick()[0] == "transfer"


def test_without_a_transfer_the_caller_is_promised_a_callback_as_before():
    call = session()
    call.caller_said("Can I speak to a person, please?")
    assert "call you back" in call.run_tool("transfer_to_staff", {"reason": "x"})["say"]
    assert call.transfer_pending is None


def test_the_watchdog_moves_the_call_or_falls_back_to_a_callback_message():
    for works in (True, False):
        call = live_session(Store(":memory:"), clock=Clock())
        call.request_transfer("wants a person")
        said, ended, asked = [], [], []

        async def say(words, said=said):
            said.append(words)

        async def hang_up(ended=ended):
            ended.append(True)

        async def transfer(apology, works=works, asked=asked):
            asked.append(apology)
            return works

        async def sleep(_):
            pass

        asyncio.run(watch(call, say=say, hang_up=hang_up, transfer=transfer, sleep=sleep))
        assert asked == [None]
        assert (said, ended) == (([], []) if works else ([call.callback_words()], [True]))


# ---- extra callers are transferred instead of hung up ------------------------------------------------------------------------


def ring(c, call_sid):
    form = {"CallSid": call_sid, "From": "+4915112345678"}
    signature = twilio_signature("secret", f"{PUBLIC}/twilio/voice", form)
    return c.post("/twilio/voice", data=form, headers={"X-Twilio-Signature": signature}).text


def test_callers_over_the_cap_are_dialled_through_to_the_staff_phone(tmp_path):
    c = TestClient(create_app(settings(tmp_path, max_concurrent_calls=1)))
    c.app.state.health_check = lambda: True
    c.app.state.live["call_a"] = object()
    twiml = ring(c, "CA2")
    assert "<Dial " in twiml and "<Number>+4930123456</Number>" in twiml and "<Hangup/>" not in twiml
    assert BUSY_TRANSFER["de"] in twiml and "transfer-result?t=" in twiml and "4915112345678" not in twiml
    plain = TestClient(create_app(settings(tmp_path / "x", max_concurrent_calls=1, staff_phone=None)))
    plain.app.state.live["call_a"] = object()
    assert "<Hangup/>" in ring(plain, "CA3")


# ---- the board: Accept / Reject and stale held orders -------------------------------------------------------------------------


def held_call(app, **kw):
    call = session(app.state.store, **kw)
    read_back(call, ("taco al pastor", 16))
    call.run_tool("confirm_order", {"customer_name": "Marisol"})
    return call


def signed_in(tmp_path):
    c = client(tmp_path, demo=False)
    return c


def test_staff_accept_or_reject_a_held_order(tmp_path):
    c = signed_in(tmp_path)
    first, second = held_call(c.app), held_call(c.app)
    n1, n2 = first.order["number"], second.order["number"]
    assert c.post(f"/api/orders/{n1}/decision", json={"decision": "accept"}).json()["state"] == "preparing"
    assert c.post(f"/api/orders/{n2}/decision", json={"decision": "reject"}).json()["state"] == "rejected"
    assert c.post(f"/api/orders/{n1}/decision", json={"decision": "reject"}).status_code == 409   # decided already
    assert c.post(f"/api/orders/{n1}/decision", json={"decision": "maybe"}).status_code == 422
    assert c.get("/api/board").json()["callbacks"] == 0


def test_the_state_endpoint_cannot_skip_the_staff_decision(tmp_path):
    c = signed_in(tmp_path)
    number = held_call(c.app).order["number"]
    assert c.post(f"/api/orders/{number}/state", json={"state": "preparing"}).status_code == 409
    c.post(f"/api/orders/{number}/decision", json={"decision": "accept"})
    assert c.post(f"/api/orders/{number}/state", json={"state": "rejected"}).status_code == 409
    assert c.post(f"/api/orders/{number}/state", json={"state": "ready"}).json()["state"] == "ready"


def test_a_held_order_follows_the_cart_when_the_caller_changes_it(tmp_path):
    c = signed_in(tmp_path)
    call = held_call(c.app)
    number = call.order["number"]
    assert c.app.state.store.orders()[0]["items"] == 16
    call.caller_said("Wait, make it twelve tacos and no onion on them.")
    call.run_tool("set_quantity", {"item": "taco al pastor", "quantity": 12})
    call.run_tool("set_modifier", {"item": "taco al pastor", "modifier": "no onion"})
    held = c.app.state.store.orders()[0]
    assert held["number"] == number and held["items"] == 12 and held["subtotal"] == "45.00" and held["state"] == "callback"
    assert held["lines"][0]["modifiers"] and len(c.app.state.store.orders()) == 1
    call.run_tool("read_back")
    assert c.app.state.store.orders()[0]["read_back"] == call.cart.last_read_back and call.stage == "staff"


def test_once_staff_decided_the_agent_can_no_longer_change_the_order(tmp_path):
    c = signed_in(tmp_path)
    call = held_call(c.app)
    c.post(f"/api/orders/{call.order['number']}/decision", json={"decision": "accept"})
    call.caller_said("Actually, make it ten.")
    refused = call.run_tool("set_quantity", {"item": "taco al pastor", "quantity": 10})
    assert "Staff already decided" in refused["error"]
    assert c.app.state.store.orders()[0]["items"] == 16 and call.cart.item_count == 16


def test_a_held_order_announces_itself_to_the_board():
    store, events = Store(":memory:"), EventBus()
    seen = []
    events._deliver = seen.append       # the bus hands every message to its subscribers through _deliver
    call = session(store, limits=CallLimits(order_max_items=2), events=events)
    read_back(call, ("taco al pastor", 3))
    call.run_tool("confirm_order", {"customer_name": "Marisol"})
    kinds = [(m["kind"], m.get("order", {}).get("state")) for m in seen if m["kind"] in ("order", "staff")]
    assert ("order", "callback") in kinds and ("staff", None) in kinds


def test_the_login_still_guards_the_decision_endpoint(tmp_path):
    c = signed_in(tmp_path)
    number = held_call(c.app).order["number"]
    c.post("/api/logout")
    assert c.post(f"/api/orders/{number}/decision", json={"decision": "accept"}).status_code == 401
    assert PASSWORD
