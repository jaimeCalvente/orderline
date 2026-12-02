import json
import sys
import types

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from orderline.app import create_app
from orderline.config import Settings
from orderline.voice import routes
from orderline.voice.routes import stream_token, twilio_signature, valid_stream_token

PUBLIC = "https://orders.example.test"
STREAM_URL = "wss://orders.example.test/twilio/stream"


def settings(tmp_path, **overrides) -> Settings:
    return Settings(data_dir=tmp_path, demo=False, allowed_hosts=("testserver",), twilio_auth_token="secret",
                    public_url=PUBLIC, **overrides)


@pytest.fixture
def calls(monkeypatch):
    """Stands in for the voice pipeline: records the calls that got past the checks, processes no audio."""
    stand_in = types.SimpleNamespace(seen=[], voice_ready=False)

    async def run_call(websocket, *, session, **kwargs):
        stand_in.seen.append({"phone": session.phone, "channel": session.channel, "sid": session.call_sid,
                              "can_transfer": kwargs.get("transfer") is not None})
        session.end()

    module = types.ModuleType("orderline.voice.pipeline")
    module.run_call = run_call
    monkeypatch.setitem(sys.modules, "orderline.voice.pipeline", module)

    def voice_available(*args, **kwargs):
        assert stand_in.voice_ready, "the voice stack was touched before the stream was authenticated"
        return {"available": True}

    monkeypatch.setattr(routes, "voice_available", voice_available)
    monkeypatch.setattr(routes, "START_TIMEOUT", 0.3)
    monkeypatch.setattr(routes, "make_twilio_serializer", lambda stream_sid, call_sid: object())
    return stand_in


def start_message(call_sid="CA1", token=None, **parameters):
    custom = {"from": "+4915112345678", **({"token": token} if token else {}), **parameters}
    return json.dumps({"event": "start", "start": {"streamSid": "MZ1", "callSid": call_sid, "customParameters": custom}})


def open_stream(c, *, headers, messages):
    """Connect to the stream, send the messages, and return the close code (1000 when the server finished the call normally)."""
    try:
        with c.websocket_connect("/twilio/stream", headers=headers) as ws:
            for message in messages:
                ws.send_text(message)
            ws.receive_text()
    except WebSocketDisconnect as closed:
        return closed.code
    return None


def signed():
    return {"x-twilio-signature": twilio_signature("secret", STREAM_URL, {})}


# ---- the token -------------------------------------------------------------------------------------------------------


def test_the_token_belongs_to_one_call_and_runs_out(tmp_path):
    s = settings(tmp_path, stream_token_ttl=120)
    token = stream_token(s, "CA1", now=1000)
    assert valid_stream_token(s, token, "CA1", now=1050)
    assert not valid_stream_token(s, token, "CA2", now=1050)          # another call
    assert not valid_stream_token(s, token, "CA1", now=1121)          # expired
    expires, mac = token.split(".")
    assert not valid_stream_token(s, f"{int(expires) + 600}.{mac}", "CA1", now=1050)   # expiry stretched
    assert not valid_stream_token(s, "garbage", "CA1", now=1050)
    assert not valid_stream_token(s, None, "CA1") and not valid_stream_token(s, token, None)
    assert not valid_stream_token(settings(tmp_path, stream_secret="other"), token, "CA1", now=1050)
    assert not valid_stream_token(Settings(data_dir=tmp_path), token, "CA1", now=1050)    # no secret configured


def test_the_twiml_hands_twilio_a_token_for_this_call(tmp_path):
    c = TestClient(create_app(settings(tmp_path)))
    c.app.state.health_check = lambda: True
    form = {"CallSid": "CA77", "From": "+15125550143"}
    good = twilio_signature("secret", f"{PUBLIC}/twilio/voice", form)
    text = c.post("/twilio/voice", data=form, headers={"X-Twilio-Signature": good}).text
    token = text.split('name="token" value="')[1].split('"')[0]
    assert valid_stream_token(settings(tmp_path), token, "CA77") and not valid_stream_token(settings(tmp_path), token, "CA78")


# ---- the WebSocket ---------------------------------------------------------------------------------------------------


def test_an_upgrade_without_twilios_signature_is_refused_before_it_is_accepted(tmp_path, calls):
    c = TestClient(create_app(settings(tmp_path)))
    for headers in ({}, {"x-twilio-signature": "wrong"}):
        with pytest.raises(WebSocketDisconnect) as refused, c.websocket_connect("/twilio/stream", headers=headers):
            pass
        assert refused.value.code == 1008
    assert calls.seen == []


def test_a_signed_upgrade_still_needs_the_token_before_any_audio_is_processed(tmp_path, calls):
    c = TestClient(create_app(settings(tmp_path)))
    cases = {
        "no start message": [json.dumps({"event": "connected"}), json.dumps({"event": "media", "media": {"payload": "AAAA"}})],
        "not json": ["hello"],
        "no token": [start_message()],
        "made-up token": [start_message(token="123.abc")],
        "token for another call": [start_message(call_sid="CA2", token=stream_token(settings(tmp_path), "CA1"))],
        "expired token": [start_message(token=stream_token(settings(tmp_path), "CA1", now=1))],
        "no call sid": [start_message(call_sid="", token=stream_token(settings(tmp_path), ""))],
    }
    for name, messages in cases.items():
        assert open_stream(c, headers=signed(), messages=messages) == 1008, name
    assert calls.seen == []


def test_a_valid_signature_and_token_start_the_call_and_the_token_works_once(tmp_path, calls):
    c = TestClient(create_app(settings(tmp_path)))
    calls.voice_ready = True
    token = stream_token(settings(tmp_path), "CA1")
    first = open_stream(c, headers=signed(), messages=[json.dumps({"event": "connected"}), start_message(token=token)])
    assert first == 1000 and calls.seen == [
        {"phone": "+4915112345678", "channel": "twilio", "sid": "CA1", "can_transfer": True}]
    replay = open_stream(c, headers=signed(), messages=[start_message(token=token)])
    assert replay == 1008 and len(calls.seen) == 1


def test_the_signature_check_can_be_relaxed_but_the_token_never(tmp_path, calls):
    c = TestClient(create_app(settings(tmp_path, stream_require_signature=False)))
    calls.voice_ready = True
    assert open_stream(c, headers={}, messages=[start_message()]) == 1008
    token = stream_token(settings(tmp_path), "CA1")
    assert open_stream(c, headers={}, messages=[start_message(token=token)]) == 1000
    assert len(calls.seen) == 1


def test_the_signature_is_checked_against_https_too(tmp_path):
    s = settings(tmp_path)
    assert routes.valid_upgrade_signature(s, twilio_signature("secret", PUBLIC + "/twilio/stream", {}))
    assert routes.valid_upgrade_signature(s, twilio_signature("secret", STREAM_URL, {}))
    assert not routes.valid_upgrade_signature(s, twilio_signature("other", STREAM_URL, {}))
    assert not routes.valid_upgrade_signature(s, None)
