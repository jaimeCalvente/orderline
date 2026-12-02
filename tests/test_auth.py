import io
import re

import pytest
from fastapi.routing import APIRoute, APIWebSocketRoute
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from orderline import users
from orderline.app import PUBLIC_PATHS, PUBLIC_PREFIXES, SESSION_COOKIE, create_app
from orderline.auth import Auth, AuthError, check_password, hash_password
from orderline.config import Settings

from .test_app import PASSWORD, client


def raw_client(tmp_path, *, peer=("testclient", 50000), **overrides) -> TestClient:
    folder = tmp_path / f"data{len(list(tmp_path.glob('data*')))}"   # a demo server wipes its database on start
    settings = Settings(data_dir=folder, allowed_hosts=overrides.pop("allowed_hosts", ("testserver",)),
                        demo=overrides.pop("demo", False), **overrides)
    return TestClient(create_app(settings), client=peer)


def filled(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "x", path)


def is_public(path: str) -> bool:
    return path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES)


def test_every_route_except_twilio_and_the_login_needs_a_session(tmp_path):
    c = raw_client(tmp_path, demo=True)   # demo mode, but not from localhost: no free pass
    guarded = 0
    for route in c.app.routes:
        if isinstance(route, APIRoute):
            if is_public(filled(route.path)):
                continue
            for method in route.methods - {"HEAD", "OPTIONS"}:
                response = c.request(method, filled(route.path), follow_redirects=False)
                assert response.status_code in (303, 401), (method, route.path, response.status_code)
                if response.status_code == 303:
                    assert response.headers["location"].startswith("/login?next=")
            guarded += 1
        elif isinstance(route, APIWebSocketRoute) and not is_public(route.path):
            with pytest.raises(WebSocketDisconnect) as closed, c.websocket_connect(route.path):
                pass
            assert closed.value.code == 1008
            guarded += 1
    assert guarded >= 14   # pages, the API, the event stream, the test call


def test_the_pages_redirect_to_the_login_and_the_api_answers_401(tmp_path):
    c = raw_client(tmp_path)
    page = c.get("/orders?x=1", follow_redirects=False)
    assert page.status_code == 303 and page.headers["location"] == "/login?next=%2Forders%3Fx%3D1"
    api = c.get("/api/board")
    assert api.status_code == 401 and "Cache-Control" in api.headers
    assert c.get("/login").status_code == 200 and c.get("/static/app.css").status_code == 200
    assert c.get("/health").json() == {"ok": True}


def test_unknown_data_paths_are_not_served(tmp_path):
    c = client(tmp_path, demo=False)
    for path in ("/data/orderline.db", "/recordings/call_x.wav", "/static/../app.py", "/static/%2e%2e/auth.py",
                 "/api/recordings", "/users.db"):
        assert c.get(path).status_code == 404, path


def test_login_logout_and_the_cookie(tmp_path):
    c = raw_client(tmp_path)
    c.app.state.auth.add_user("Maria", PASSWORD)
    assert c.post("/api/login", json={"username": "maria", "password": "wrong password!"}).status_code == 401
    assert c.post("/api/login", json={"username": "nobody", "password": PASSWORD}).status_code == 401
    ok = c.post("/api/login", json={"username": "MARIA", "password": PASSWORD})
    assert ok.status_code == 200 and ok.json() == {"user": "maria"}
    cookie = ok.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" not in cookie
    assert c.get("/api/me").json() == {"user": "maria", "open": False, "admin": False, "language": None}
    assert c.get("/api/board").status_code == 200
    c.post("/api/logout")
    assert c.get("/api/board").status_code == 401


def test_the_cookie_is_secure_behind_https(tmp_path):
    c = raw_client(tmp_path, public_url="https://orders.example.test")
    c.app.state.auth.add_user("maria", PASSWORD)
    ok = c.post("/api/login", json={"username": "maria", "password": PASSWORD}, headers={"host": "testserver"})
    assert "secure" in ok.headers["set-cookie"].lower()


def test_a_forged_or_expired_session_cookie_is_refused(tmp_path):
    c = raw_client(tmp_path)
    c.cookies.set(SESSION_COOKIE, "made-up-token")
    assert c.get("/api/board").status_code == 401
    auth = c.app.state.auth
    auth.add_user("maria", PASSWORD)
    token = auth.create_session("maria", hours=-1)   # already expired
    assert auth.session_user(token) is None


def test_disabling_a_user_or_changing_the_password_ends_their_sessions(tmp_path):
    c = raw_client(tmp_path)
    auth = c.app.state.auth
    auth.add_user("maria", PASSWORD)
    c.post("/api/login", json={"username": "maria", "password": PASSWORD})
    assert c.get("/api/board").status_code == 200
    auth.set_disabled("maria", True)
    assert c.get("/api/board").status_code == 401
    assert c.post("/api/login", json={"username": "maria", "password": PASSWORD}).status_code == 401
    auth.set_disabled("maria", False)
    assert c.post("/api/login", json={"username": "maria", "password": PASSWORD}).status_code == 200
    auth.set_password("maria", "another long password")
    assert c.get("/api/board").status_code == 401
    assert c.post("/api/login", json={"username": "maria", "password": PASSWORD}).status_code == 401
    assert c.post("/api/login", json={"username": "maria", "password": "another long password"}).status_code == 200


def test_repeated_wrong_passwords_are_throttled(tmp_path):
    c = raw_client(tmp_path)
    c.app.state.auth.add_user("maria", PASSWORD)
    codes = [c.post("/api/login", json={"username": "maria", "password": f"wrong guess {i}"}).status_code
             for i in range(6)]
    assert codes == [401] * 5 + [429]
    assert c.post("/api/login", json={"username": "maria", "password": PASSWORD}).status_code == 429


def test_recordings_need_a_login_and_a_known_call(tmp_path):
    c = client(tmp_path, demo=False)
    store = c.app.state.store
    store.create_call("call_abc123abc123", channel="browser", engine="local")
    folder = tmp_path / "recordings"
    folder.mkdir()
    (folder / "call_abc123abc123.wav").write_bytes(b"RIFF....WAVE")
    (tmp_path / "secret.wav").write_bytes(b"not for anyone")
    store.update_call("call_abc123abc123", recording="call_abc123abc123.wav")
    assert c.get("/api/calls/call_abc123abc123/recording").status_code == 200
    # A recording field that tries to leave the folder only ever reads the file name inside it.
    store.update_call("call_abc123abc123", recording="../secret.wav")
    assert c.get("/api/calls/call_abc123abc123/recording").status_code == 404
    anonymous = raw_client(tmp_path)
    assert anonymous.get("/api/calls/call_abc123abc123/recording").status_code == 401
    assert anonymous.get("/recordings/call_abc123abc123.wav").status_code in (401, 404)


def test_cross_site_requests_are_refused_even_with_a_session(tmp_path):
    c = client(tmp_path)
    forged = c.post("/api/orders/1001/state", json={"state": "ready"}, headers={"origin": "https://evil.example"})
    assert forged.status_code == 403
    with pytest.raises(WebSocketDisconnect), c.websocket_connect("/ws/test-call", headers={"origin": "https://evil.example"}):
        pass
    own = c.post("/api/orders/1001/state", json={"state": "ready"}, headers={"origin": "http://testserver"})
    assert own.status_code in (200, 404)


def test_the_test_call_websocket_accepts_a_signed_in_user(tmp_path):
    c = client(tmp_path, demo=False)
    with c.websocket_connect("/ws/test-call") as ws:   # accepted; without the voice models it closes with the reason
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_text()
        assert closed.value.code == 1011


# ---- demo mode -----------------------------------------------------------------------------------------------------


def test_demo_mode_needs_no_login_on_localhost(tmp_path):
    c = raw_client(tmp_path, demo=True, peer=("127.0.0.1", 50000), allowed_hosts=("127.0.0.1", "localhost"))
    headers = {"host": "127.0.0.1"}
    assert c.get("/api/board", headers=headers).status_code == 200
    assert c.get("/api/me", headers=headers).json() == {"user": "demo", "open": True, "admin": True, "language": None}
    assert c.get("/", headers=headers, follow_redirects=False).status_code == 200
    with c.websocket_connect("/ws/test-call", headers=headers) as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_text()
        assert closed.value.code == 1011


def test_demo_mode_is_closed_to_anything_but_plain_localhost(tmp_path):
    local = {"allowed_hosts": ("127.0.0.1", "localhost"), "demo": True}
    headers = {"host": "127.0.0.1"}
    # not a local client
    assert raw_client(tmp_path, peer=("203.0.113.9", 1), **local).get("/api/board", headers=headers).status_code == 401
    # a local client that came through a proxy (Caddy on the same machine)
    proxied = raw_client(tmp_path, peer=("127.0.0.1", 1), **local)
    assert proxied.get("/api/board", headers={**headers, "x-forwarded-for": "203.0.113.9"}).status_code == 401
    # demo_open off, or the app is served under a real host name
    assert raw_client(tmp_path, peer=("127.0.0.1", 1), demo_open="off", **local).get(
        "/api/board", headers=headers).status_code == 401
    public = raw_client(tmp_path, peer=("127.0.0.1", 1), demo=True, allowed_hosts=("orders.example.test",))
    assert public.get("/api/board", headers={"host": "orders.example.test"}).status_code == 401
    # production (demo off) always needs a login, even from localhost
    prod = raw_client(tmp_path, peer=("127.0.0.1", 1), allowed_hosts=("127.0.0.1",))
    assert prod.get("/api/board", headers=headers).status_code == 401


def test_demo_open_any_is_for_a_container_bound_to_localhost(tmp_path):
    c = raw_client(tmp_path, demo=True, demo_open="any", peer=("172.17.0.1", 1), allowed_hosts=("127.0.0.1",))
    assert c.get("/api/board", headers={"host": "127.0.0.1"}).status_code == 200


# ---- passwords and the user command ----------------------------------------------------------------------------------


def test_passwords_are_salted_scrypt_hashes():
    first, second = hash_password(PASSWORD), hash_password(PASSWORD)
    assert first.startswith("scrypt$") and first != second and PASSWORD not in first
    assert check_password(PASSWORD, first) and not check_password("wrong", first)
    assert not check_password(PASSWORD, "plaintext") and not check_password(PASSWORD, "md5$1$2$3$4$5")


def test_usernames_and_passwords_are_validated():
    auth = Auth(":memory:")
    with pytest.raises(AuthError):
        auth.add_user("x", PASSWORD)
    with pytest.raises(AuthError):
        auth.add_user("maria", "short")
    auth.add_user("maria", PASSWORD)
    with pytest.raises(AuthError):
        auth.add_user("Maria", PASSWORD)
    with pytest.raises(AuthError):
        auth.set_disabled("ghost", True)


def test_the_user_command(tmp_path, monkeypatch, capsys):
    def run(*args, stdin=""):
        monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
        return users.main(["--data-dir", str(tmp_path), *args])

    assert run("add", "maria", "--password-stdin", stdin=PASSWORD + "\n") == 0
    assert run("add", "maria", "--password-stdin", stdin=PASSWORD + "\n") == 1       # already there
    assert run("add", "pedro", "--password-stdin", stdin="short\n") == 1
    assert run("set-password", "maria", "--password-stdin", stdin="a brand new password\n") == 0
    assert run("disable", "maria") == 0
    capsys.readouterr()
    assert run("list") == 0
    listing = capsys.readouterr().out
    assert "maria" in listing and "disabled" in listing and "pedro" not in listing and "scrypt" not in listing
    assert run("enable", "maria") == 0
    auth = Auth(tmp_path / "users.db")
    assert auth.verify("maria", "a brand new password") == "maria" and auth.verify("maria", PASSWORD) is None
