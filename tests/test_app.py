from fastapi.testclient import TestClient

from orderline.app import create_app
from orderline.config import Settings
from orderline.voice.routes import twilio_signature

PASSWORD = "correct horse battery"


def client(tmp_path, *, login: bool = True, **overrides) -> TestClient:
    """A test client; the board needs a login, so by default it signs in as a staff user first."""
    settings = Settings(data_dir=tmp_path, demo=overrides.pop("demo", True), allowed_hosts=("testserver",), **overrides)
    app = create_app(settings)
    c = TestClient(app)
    if login:
        app.state.auth.add_user("tester", PASSWORD)
        assert c.post("/api/login", json={"username": "tester", "password": PASSWORD}).status_code == 200
    return c


def test_the_demo_board_has_a_service_and_strict_headers(tmp_path):
    with client(tmp_path) as c:
        response = c.get("/api/board")
        assert response.status_code == 200
        board = response.json()
        assert board["demo"] and board["calls"] > 20 and board["orders"] > 10
        assert board["replies"]["p50"] and board["replies"]["demo"]
        assert board["read_backs"]["matched"] == board["read_backs"]["orders"]
        page = c.get("/")
        assert "script-src 'self'" in page.headers["content-security-policy"]
        assert "unsafe-inline" not in page.headers["content-security-policy"]
        assert page.headers["x-frame-options"] == "DENY"
        assert c.get("/static/../app.py").status_code == 404


def test_calls_orders_and_the_kitchen_flow(tmp_path):
    with client(tmp_path) as c:
        calls = c.get("/api/calls").json()
        ordered = next(call for call in calls if call["outcome"] == "ordered")
        detail = c.get(f"/api/calls/{ordered['id']}").json()
        assert detail["order"]["number"] == ordered["order"]
        assert detail["timeline"]["tool_calls"] and detail["timeline"]["replies"]
        number = ordered["order"]
        assert c.post(f"/api/orders/{number}/state", json={"state": "ready"}).json()["state"] == "ready"
        assert c.post(f"/api/orders/{number}/state", json={"state": "eaten"}).status_code == 422
        assert c.get("/api/calls/nope").status_code == 404
        assert c.get(f"/api/calls/{ordered['id']}/recording").status_code == 404


def test_without_demo_the_board_starts_empty(tmp_path):
    with client(tmp_path, demo=False) as c:
        board = c.get("/api/board").json()
        assert board["calls"] == 0 and board["replies"]["p50"] is None and board["live"] == []
        assert len(c.get("/api/menu").json()["items"]) == 15


def test_unknown_hosts_are_refused(tmp_path):
    settings = Settings(data_dir=tmp_path, demo=False)
    with TestClient(create_app(settings)) as c:
        assert c.get("/health").status_code == 400


def test_twilio_webhook_checks_the_signature(tmp_path):
    with client(tmp_path, demo=False, twilio_auth_token="secret", public_url="https://orders.example.test") as c:
        c.app.state.health_check = lambda: True   # the agent is healthy; the pre-check has its own tests
        form = {"CallSid": "CA123", "From": "+15125550143"}
        assert c.post("/twilio/voice", data=form, headers={"X-Twilio-Signature": "wrong"}).status_code == 403
        good = twilio_signature("secret", "https://orders.example.test/twilio/voice", form)
        response = c.post("/twilio/voice", data=form, headers={"X-Twilio-Signature": good})
        assert response.status_code == 200
        assert 'url="wss://orders.example.test/twilio/stream"' in response.text
        assert 'value="+15125550143"' in response.text


def test_twilio_signature_matches_twilios_documented_example():
    # The example from Twilio's "Validating requests" documentation.
    params = {"CallSid": "CA1234567890ABCDE", "Caller": "+12349013030", "Digits": "1234", "From": "+12349013030",
              "To": "+18005551212"}
    assert twilio_signature("12345", "https://mycompany.com/myapp.php?foo=1&bar=2", params) == \
        "0/KCTR6DLpKmkAf8muzZqo1nDgQ="
