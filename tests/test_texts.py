import re
from pathlib import Path

import httpx
import pytest

from orderline import texts
from orderline.session import IDLE_PROMPT, CallSession
from orderline.transfer import TwilioRest

from .test_app import client
from .test_limits import read_back
from .test_session import MENU, NOON, Clock, session
from .test_transfer import FakeTwilio

PACKAGE = Path(__file__).resolve().parent.parent / "orderline"
FIELDS = re.compile(r"{(\w+)}")


def test_no_key_is_missing_in_any_language():
    assert texts.missing() == {}
    assert texts.keys("de") == texts.keys("en") == texts.keys("es") and len(texts.keys("en")) > 30


@pytest.mark.parametrize("key", sorted(texts.keys("en")))
def test_every_language_uses_the_same_placeholders_and_is_finished(key):
    fields = {language: set(FIELDS.findall(texts.text(language, key))) for language in texts.LANGUAGES}
    if key != "clock.template":   # the 24-hour languages have no am/pm field
        assert fields["de"] == fields["en"] == fields["es"], key
    for language in texts.LANGUAGES:
        value = texts._load(language)[key]
        assert "TODO" not in value and "FIXME" not in value
        assert value.strip() or key in ("clock.am", "clock.pm"), (language, key)


def test_every_key_the_code_asks_for_exists_and_every_key_is_used():
    source = "".join(path.read_text(encoding="utf-8") for path in PACKAGE.rglob("*.py"))
    asked = set(re.findall(r'(?:text|table)\([^"()]*"([a-z_]+\.[a-z_0-9]+)"', source))
    asked |= set(re.findall(r'(?:if|else) "([a-z_]+\.[a-z_0-9]+)"', source))
    asked = {key for key in asked if key.split(".")[0] in {known.split(".")[0] for known in texts.keys("en")}}
    assert asked <= texts.keys("en"), asked - texts.keys("en")
    built = {"clock.am", "clock.pm", "clock.mode", "clock.template", "when.day"} | {f"weekday.{n}" for n in range(7)}
    unused = {key for key in texts.keys("en") - built if f'"{key}"' not in source}
    assert unused == set()


def test_the_old_scattered_texts_are_gone_from_the_code():
    for path in PACKAGE.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "Ich höre nichts mehr" not in source and "Lo sentimos, todas nuestras" not in source, path


def test_unknown_languages_fall_back_to_english():
    assert texts.text("fr", "idle.prompt") == IDLE_PROMPT["en"]


# ---- the decision of the staff reaches the caller ---------------------------------------------------------------------------


def held(app, language="de", **kw):
    call = session(app.state.store, language=language, **kw)
    read_back(call, ("taco al pastor", 16))
    call.set_language(language)   # the helper's caller speaks English; the order is in `language`
    call.run_tool("confirm_order", {"customer_name": "Marisol"})
    return call


def wire(c, **fake):
    twilio = FakeTwilio(**fake)
    c.app.state.transfers.rest = TwilioRest(c.app.state.settings,
                                            http=httpx.AsyncClient(transport=httpx.MockTransport(twilio)))
    return twilio


def decide(c, call, decision):
    return c.post(f"/api/orders/{call.order['number']}/decision", json={"decision": decision}).json()


def test_the_held_order_message_is_the_reviewed_sentence_in_the_callers_language():
    for language in texts.LANGUAGES:
        call = session(language=language)
        read_back(call, ("taco al pastor", 16))
        call.set_language(language)
        error = call.run_tool("confirm_order", {"customer_name": "Marisol"})["error"]
        assert texts.text(language, "held.callback") in error


def test_a_caller_still_on_the_line_hears_the_decision(tmp_path):
    c = client(tmp_path, demo=False)
    call = held(c.app, "de")
    c.app.state.live[call.id] = call
    reply = decide(c, call, "accept")
    assert reply["caller_told"] == "call" and reply["state"] == "preparing"
    action, words = call.tick()
    assert action == "say" and f"Bestellung {call.order['number']} bestätigt" in words and "Uhr abholbereit" in words
    assert call.tick() is None
    turns = [t["text"] for t in call.store.timeline(call.id)["turns"]]
    assert any("accepted order" in t and "caller told: call" in t for t in turns)


def test_the_pickup_time_in_the_message_is_worked_out_when_staff_decide(tmp_path):
    c = client(tmp_path, demo=False)
    call = held(c.app, "en")
    c.app.state.live[call.id] = call
    decide(c, call, "accept")
    assert c.app.state.store.order(call.order["number"])["pickup_at"] != call.order["pickup_at"]
    assert "ready at" in call.tick()[1]


def test_a_rejection_is_said_too_and_a_busy_agent_finishes_its_sentence_first(tmp_path):
    c = client(tmp_path, demo=False)
    call = held(c.app, "es", clock=Clock())
    c.app.state.live[call.id] = call
    call.busy = True
    decide(c, call, "reject")
    assert call.tick() is None
    call.busy = False
    assert "no podemos aceptar su pedido" in call.tick()[1]


def test_after_the_caller_hung_up_the_decision_goes_by_sms_when_enabled(tmp_path):
    c = client(tmp_path, demo=False, sms_to_callers=True, twilio_account_sid="AC1", twilio_auth_token="secret",
               twilio_from="+4930999")
    twilio = wire(c)
    call = held(c.app, "en")
    assert decide(c, call, "reject")["caller_told"] == "sms"
    form = twilio.form()
    assert form["To"] == "+493023125043" and f"order {call.order['number']}" in form["Body"] and form["From"] == "+4930999"


def test_no_sms_when_it_is_off_or_the_number_is_withheld(tmp_path):
    off = client(tmp_path / "a", demo=False, twilio_account_sid="AC1", twilio_auth_token="secret", twilio_from="+4930999")
    twilio = wire(off)
    assert decide(off, held(off.app), "accept")["caller_told"] == "not told" and twilio.requests == []
    on = client(tmp_path / "b", demo=False, sms_to_callers=True, twilio_account_sid="AC1", twilio_auth_token="secret",
                twilio_from="+4930999")
    twilio = wire(on)
    hidden = CallSession(store=on.app.state.store, menu=MENU, channel="twilio", engine="local", phone="anonymous",
                         language="en", clock=Clock(), now=lambda: NOON)
    read_back(hidden, ("taco al pastor", 16))
    hidden.run_tool("confirm_order", {"customer_name": "Marisol"})
    assert decide(on, hidden, "accept")["caller_told"] == "not told" and twilio.requests == []


def test_a_failing_sms_does_not_undo_the_decision(tmp_path):
    c = client(tmp_path, demo=False, sms_to_callers=True, twilio_account_sid="AC1", twilio_auth_token="secret",
               twilio_from="+4930999")
    wire(c, fail_all=True)
    reply = decide(c, held(c.app), "accept")
    assert reply["state"] == "preparing" and reply["caller_told"] == "not told"
