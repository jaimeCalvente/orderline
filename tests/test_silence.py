import asyncio

import pytest
from fastapi.testclient import TestClient

from orderline.app import create_app
from orderline.config import Settings
from orderline.session import APOLOGY, CallLimits
from orderline.voice import routes
from orderline.voice.limits import watch
from orderline.voice.routes import UNAVAILABLE, UNAVAILABLE_TRANSFER, twilio_signature

from .test_session import Clock
from .test_transfer import PUBLIC, FakeTwilio, live_session, settings, transfers


def ring(c, call_sid="CA1", path="/twilio/voice"):
    form = {"CallSid": call_sid, "From": "+4915112345678"}
    signature = twilio_signature("secret", f"{PUBLIC}{path}", form)
    return c.post(path, data=form, headers={"X-Twilio-Signature": signature})


def webhook_client(tmp_path, **overrides) -> TestClient:
    return TestClient(create_app(settings(tmp_path, **overrides)))


# ---- before <Connect>: is the agent able to answer? ---------------------------------------------------------------------


def test_a_healthy_agent_gets_the_call_and_an_unhealthy_one_sends_it_to_the_restaurant(tmp_path):
    c = webhook_client(tmp_path)
    c.app.state.health_check = lambda: True
    assert "<Connect>" in ring(c).text
    c.app.state.health_check = lambda: False
    twiml = ring(c, "CA2").text
    assert "<Connect>" not in twiml and "<Dial " in twiml and "<Number>+4930123456</Number>" in twiml
    assert UNAVAILABLE_TRANSFER["de"] in twiml and "transfer-result?t=" in twiml and "+4915112345678" not in twiml
    assert not c.app.state.live


def test_a_failing_or_slow_health_check_counts_as_unhealthy(tmp_path):
    c = webhook_client(tmp_path)

    async def hangs():
        raise RuntimeError("model server unreachable")

    c.app.state.health_check = hangs
    assert "<Dial " in ring(c).text


def test_without_a_staff_phone_the_caller_hears_an_apology_and_never_silence(tmp_path):
    c = webhook_client(tmp_path, staff_phone=None)
    c.app.state.health_check = lambda: False
    twiml = ring(c).text
    assert UNAVAILABLE["de"] in twiml and "<Hangup/>" in twiml and "<Connect>" not in twiml


def test_the_default_health_check_asks_the_voice_stack_and_remembers_good_news(tmp_path, monkeypatch):
    c = webhook_client(tmp_path, health_cache_seconds=60)
    answers = [{"available": False, "reason": "Ollama isn't answering"}, {"available": True}, {"available": False}]
    asked = []

    def voice_available(*args, **kwargs):
        asked.append(1)
        return answers[len(asked) - 1]

    monkeypatch.setattr(routes, "voice_available", voice_available)
    assert "<Dial " in ring(c, "CA1").text                      # Ollama down: to the restaurant
    assert "<Connect>" in ring(c, "CA2").text                   # back up
    assert "<Connect>" in ring(c, "CA3").text and len(asked) == 2    # remembered, not asked again


def test_the_default_health_check_gives_up_after_its_timeout(tmp_path, monkeypatch):
    import time

    c = webhook_client(tmp_path, health_timeout=0.05)
    monkeypatch.setattr(routes, "voice_available", lambda *a, **k: time.sleep(0.5) or {"available": True})
    assert "<Dial " in ring(c).text


def test_twilios_fallback_url_dials_the_restaurant(tmp_path):
    c = webhook_client(tmp_path)
    form = {"CallSid": "CA1", "From": "+4915112345678"}
    assert c.post("/twilio/fallback", data=form, headers={"X-Twilio-Signature": "wrong"}).status_code == 403
    twiml = ring(c, path="/twilio/fallback").text
    assert "<Dial " in twiml and "transfer-result?t=" in twiml and "4915112345678" not in twiml
    plain = webhook_client(tmp_path / "plain", staff_phone=None)
    assert "<Hangup/>" in ring(plain, path="/twilio/fallback").text


# ---- during the call: a stage that gives nothing ------------------------------------------------------------------------


def drill(stage: str, *, language="en", staff_phone="+4930123456", **overrides):
    """A simulated call in which `stage` (stt, llm or tts) stops answering. Returns what the caller got and how long
    it took (simulated seconds)."""
    s = settings(staff_phone=staff_phone, **overrides)
    t, twilio, store = transfers(s)
    clock = Clock()
    call = live_session(store, language, clock=clock)
    call.caller_said("Two elotes, please.", language)
    spoken, ended = [], []
    call.begin_wait(stage)

    async def say(words):
        spoken.append(words)

    async def hang_up():
        ended.append(clock.t)

    async def sleep(seconds):
        clock.t += seconds
        if stage == "stt" and call.waiting_for is None and call.failed_stage is None and len(spoken) < 1:
            call.begin_wait("stt")   # the caller speaks again and recognition stays silent again

    async def transfer(apology):
        return await t.start(call, apology)

    asyncio.run(watch(call, say=say, hang_up=hang_up, transfer=transfer, sleep=sleep))
    return call, twilio, spoken, ended, clock.t


@pytest.mark.parametrize("language", ["de", "en", "es"])
@pytest.mark.parametrize(("stage", "limit"), [("llm", 10), ("tts", 6), ("stt", 17)])
def test_when_a_component_stops_the_caller_hears_the_apology_and_is_transferred_in_time(stage, limit, language):
    call, twilio, spoken, ended, at = drill(stage, language=language)
    (update,) = twilio.requests
    assert update.url.path.endswith("/Calls/CA999.json")
    twiml = twilio.form()["Twiml"]
    assert APOLOGY[language] in twiml and "<Dial " in twiml and twiml.index("<Say") < twiml.index("<Dial")
    assert spoken == [] and ended == [] and at <= limit + 2      # Twilio's voice speaks it, so a dead TTS can't stop it
    assert call.failed_stage == stage and call.stage == "staff"
    reason = call.store.call(call.id)["staff_reason"]
    assert stage in reason and any(stage in t["text"] for t in call.store.timeline(call.id)["turns"])


def test_a_stage_that_delivers_in_time_is_left_alone():
    clock = Clock()
    call = live_session(transfers()[2], clock=clock)
    call.caller_said("Two elotes, please.")
    call.begin_wait("llm")
    clock.t = 9
    assert call.tick() is None
    call.begin_wait("tts")                       # words arrived
    clock.t = 14
    assert call.tick() is None
    call.end_wait()                              # audio arrived
    clock.t = 19
    assert call.tick() is None and call.failed_stage is None and call.transfer_pending is None


def test_one_silent_stretch_of_noise_is_not_a_failure_but_two_in_a_row_are():
    clock = Clock()
    call = live_session(transfers()[2], clock=clock)
    call.begin_wait("stt")
    clock.t = 8
    assert call.tick() is None and call.failed_stage is None      # a cough: no transcript
    call.begin_wait("stt")
    clock.t = 16
    assert call.tick() == ("transfer", APOLOGY["en"]) and call.failed_stage == "stt"


def test_a_transcript_in_between_resets_the_count():
    clock = Clock()
    call = live_session(transfers()[2], clock=clock)
    call.begin_wait("stt")
    clock.t = 8
    call.tick()
    call.caller_said("Hello?")                    # recognition works
    call.begin_wait("stt")
    clock.t = 17
    assert call.tick() is None


def test_the_caller_talking_again_cancels_the_wait():
    clock = Clock()
    call = live_session(transfers()[2], clock=clock)
    call.begin_wait("llm")
    call.end_wait()                               # barge-in
    clock.t = 15
    assert call.tick() is None


def test_without_a_staff_phone_twilios_voice_still_says_sorry_and_ends_the_call():
    _call, twilio, spoken, _ended, _ = drill("llm", language="de", staff_phone=None)
    twiml = twilio.form()["Twiml"]
    assert APOLOGY["de"] in twiml and "<Hangup/>" in twiml and "<Dial" not in twiml and spoken == []


def test_a_call_without_twilio_gets_a_spoken_callback_and_hang_up():
    s = settings(twilio_account_sid=None)          # e.g. the browser test call: nothing can move it
    t, _, store = transfers(s)
    clock = Clock()
    call = live_session(store, clock=clock)
    call.begin_wait("llm")
    spoken, ended = [], []

    async def say(words):
        spoken.append(words)

    async def hang_up():
        ended.append(True)

    async def sleep(seconds):
        clock.t += seconds

    async def transfer(apology):
        return await t.start(call, apology)

    asyncio.run(watch(call, say=say, hang_up=hang_up, transfer=transfer, sleep=sleep))
    assert spoken == [call.callback_words()] and ended == [True]


def test_a_confirmed_order_stays_an_order_when_the_voice_dies_afterwards():
    _t, _, store = transfers()
    clock = Clock()
    call = live_session(store, clock=clock)
    call.caller_said("One elote, that's all.")
    call.run_tool("add_item", {"item": "elote"})
    call.run_tool("read_back")
    call.caller_said("Yes, for Tom.")
    call.run_tool("confirm_order", {"customer_name": "Tom"})
    call.begin_wait("tts")
    clock.t = 7
    assert call.tick()[0] == "transfer"
    call.end()
    assert call.store.call(call.id)["outcome"] == "ordered"


def test_the_timeouts_are_settings():
    limits = CallLimits.from_settings(Settings(stage_timeout_llm=3.0))
    assert dict(limits.stage_timeouts) == {"stt": 8.0, "llm": 3.0, "tts": 6.0}
    assert CallLimits().stage_timeouts == CallLimits.from_settings(Settings()).stage_timeouts


def test_fake_twilio_is_only_called_for_the_failure():
    assert FakeTwilio().requests == []
