import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from orderline.app import create_app
from orderline.config import Settings
from orderline.voice.routes import BUSY_MESSAGE, twilio_signature

from .test_app import client

PUBLIC = "https://orders.example.test"


def twilio(tmp_path, **overrides) -> TestClient:
    settings = Settings(data_dir=tmp_path, demo=False, allowed_hosts=("testserver",), twilio_auth_token="secret",
                        public_url=PUBLIC, **overrides)
    c = TestClient(create_app(settings))
    c.app.state.health_check = lambda: True   # the agent is healthy; the pre-check has its own tests
    return c


def ring(c, call_sid):
    form = {"CallSid": call_sid, "From": "+4915112345678"}
    signature = twilio_signature("secret", f"{PUBLIC}/twilio/voice", form)
    return c.post("/twilio/voice", data=form, headers={"X-Twilio-Signature": signature}).text


def test_callers_over_the_cap_hear_a_short_message_and_are_hung_up(tmp_path):
    c = twilio(tmp_path, max_concurrent_calls=2)
    c.app.state.live["call_a"] = object()
    assert "<Connect>" in ring(c, "CA1")                         # the second line is free
    busy = ring(c, "CA2")                                        # one call live + CA1 on its way in = full
    assert "<Connect>" not in busy and "<Hangup/>" in busy and "<Stream" not in busy
    assert BUSY_MESSAGE["de"] in busy and 'language="de-DE"' in busy      # the menu's first language


def test_a_line_frees_up_when_a_call_ends(tmp_path):
    c = twilio(tmp_path, max_concurrent_calls=1)
    c.app.state.live["call_a"] = object()
    assert "<Hangup/>" in ring(c, "CA1")
    del c.app.state.live["call_a"]
    assert "<Connect>" in ring(c, "CA2")


def test_the_cap_is_configurable_and_the_default_is_four(tmp_path):
    assert Settings().max_concurrent_calls == 4
    c = twilio(tmp_path, max_concurrent_calls=3)
    c.app.state.live.update(a=object(), b=object())
    assert "<Connect>" in ring(c, "CA1")
    assert "<Hangup/>" in ring(c, "CA2")


def test_the_browser_test_call_counts_towards_the_cap_too(tmp_path):
    c = client(tmp_path, demo=False, max_concurrent_calls=1)
    c.app.state.live["call_a"] = object()
    with pytest.raises(WebSocketDisconnect) as busy, c.websocket_connect("/ws/test-call") as ws:
        ws.receive_text()
    assert busy.value.code == 1013
