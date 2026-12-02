import asyncio
import json
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from orderline import backup, drain
from orderline.app import create_app
from orderline.config import Settings
from orderline.menu import load_menu
from orderline.store import Store
from orderline.warmup import ready, wait_until_ready
from orderline.warmup import warm_up as real_warm_up

from .test_app import client
from .test_privacy import add_call

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "deploy"
LOCAL = ("127.0.0.1", 50000)


def local_client(tmp_path, **overrides) -> TestClient:
    settings = Settings(data_dir=tmp_path, allowed_hosts=("127.0.0.1",), **overrides)
    return TestClient(create_app(settings), client=LOCAL, base_url="http://127.0.0.1")


def available(monkeypatch, ok=True):
    monkeypatch.setattr("orderline.voice.routes.voice_available",
                        lambda *a, **k: {"available": True} if ok else {"available": False, "reason": "Ollama isn't answering"})


# ---- /health/detail ---------------------------------------------------------------------------------------------------------


def test_the_public_health_check_stays_minimal_and_the_detail_is_not_public(tmp_path):
    c = client(tmp_path, demo=False, login=False)
    assert c.get("/health").json() == {"ok": True}
    assert c.get("/health/detail").status_code == 401                     # not local, not signed in (a machine, so no redirect)


def test_the_detail_is_open_to_this_machine_only_and_never_through_the_proxy(tmp_path, monkeypatch):
    available(monkeypatch)
    c = local_client(tmp_path, demo=False)
    c.app.state.warm.update(done=True, steps={"ollama": {"ok": True, "seconds": 1.0}})
    body = c.get("/health/detail").json()
    assert body["ok"] is True and body["live_calls"] == 0 and body["draining"] is False
    assert set(body["checks"]) == {"database", "disk", "voice", "warm"}
    assert c.get("/health/detail", headers={"x-forwarded-for": "203.0.113.9"}).status_code == 401       # via the proxy
    outside = TestClient(c.app, client=("203.0.113.9", 1), base_url="http://127.0.0.1")
    assert outside.get("/health/detail").status_code == 401
    signed_in = client(tmp_path / "other", demo=False)
    assert signed_in.get("/health/detail").status_code in (200, 503)   # a signed-in user may read it from anywhere


def test_the_detail_says_503_and_why_when_the_agent_cannot_take_a_call(tmp_path, monkeypatch):
    available(monkeypatch, ok=False)
    c = local_client(tmp_path, demo=False)
    reply = c.get("/health/detail")
    assert reply.status_code == 503 and reply.json()["ok"] is False
    assert reply.json()["checks"]["voice"] == {"ok": False, "reason": "Ollama isn't answering"}
    available(monkeypatch)
    assert c.get("/health/detail").status_code == 503                      # voice is up but the models are not warm yet
    assert c.get("/health/detail").json()["checks"]["warm"]["done"] is False
    c.app.state.warm.update(done=True, steps={"whisper": {"ok": False, "error": "RuntimeError: speech models not downloaded"}})
    assert c.get("/health/detail").status_code == 503
    c.app.state.warm.update(done=True, steps={"whisper": {"ok": True, "seconds": 3.0}})
    assert c.get("/health/detail").status_code == 200


def test_the_detail_reports_drain_mode_backups_and_the_disk(tmp_path, monkeypatch):
    available(monkeypatch)
    c = local_client(tmp_path, demo=False)
    c.app.state.warm.update(done=True, steps={})
    body = c.get("/health/detail").json()
    assert "no backup has run yet" in body["warnings"] and "no restore drill yet" in body["warnings"]
    backup.mark_ok(tmp_path, "backup")
    backup.mark_ok(tmp_path, "drill")
    drain.set_draining(tmp_path, True)
    body = c.get("/health/detail").json()
    assert body["warnings"] == [] and body["draining"] is True and body["checks"]["disk"]["free_mb"] > 0
    assert body["backup_age_hours"] < 1
    backup.mark_ok(tmp_path, "backup", now=datetime.now(UTC) - timedelta(hours=40))
    assert "no backup in the last 36 hours" in c.get("/health/detail").json()["warnings"]


def test_the_demo_needs_neither_models_nor_backups(tmp_path):
    c = local_client(tmp_path, demo=True)
    body = c.get("/health/detail").json()
    assert body["ok"] is True and set(body["checks"]) == {"database", "disk"} and body["warnings"] == []


# ---- warm-up --------------------------------------------------------------------------------------------------------------


def test_the_warm_up_loads_the_model_and_the_voices_and_records_each_step():
    menu = load_menu()
    settings = Settings(ollama_url="http://ollama.test", piper_url="http://piper.test/synthesize")
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, json={})

    loaded = []
    state: dict = {}
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    fake = {"whisper": lambda: loaded.append("whisper"), "kokoro": lambda: loaded.append("kokoro")}
    result = asyncio.run(real_warm_up(settings, menu, state, http=http, loaders=fake))
    assert result is state and ready(state) and loaded == ["whisper", "kokoro"]
    assert seen[0][0] == "http://ollama.test/api/generate" and seen[0][1]["keep_alive"] == "24h"
    assert seen[0][1]["model"] == settings.ollama_model
    assert seen[1][0] == "http://piper.test/synthesize" and set(state["steps"]) == {"ollama", "piper", "whisper", "kokoro"}


def test_a_failing_step_is_reported_not_raised_and_the_app_is_not_ready():
    def handler(request):
        return httpx.Response(500)

    def broken():
        raise RuntimeError("speech models not downloaded: Whisper small")

    state: dict = {}
    asyncio.run(real_warm_up(Settings(), load_menu(), state, http=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
                             loaders={"whisper": broken}))
    assert state["done"] and not ready(state)
    assert state["steps"]["ollama"]["ok"] is False and "RuntimeError" in state["steps"]["whisper"]["error"]
    assert not ready({}) and not ready({"done": False, "steps": {}})


def test_the_warm_up_never_downloads_models(monkeypatch):
    from orderline import warmup

    called = []
    monkeypatch.setattr("orderline.voice.models.missing", lambda *a, **k: ["Whisper small (Hugging Face)"])
    monkeypatch.setattr("orderline.voice.models.download", lambda *a, **k: called.append("download"))
    loaders = warmup.load_speech_models(Settings(), load_menu())
    with pytest.raises(RuntimeError, match="not downloaded"):
        loaders["whisper"]()
    assert called == []


def test_waiting_for_readiness_polls_until_ok_or_time_runs_out(tmp_path):
    states = iter([503, 503, 200])

    class Handler:
        pass

    import http.server
    import threading

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            code = next(states, 200)
            self.send_response(code)
            self.end_headers()
            self.wfile.write(json.dumps({"ok": code == 200}).encode())

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        assert wait_until_ready(url, 10, interval=0.05) is True
        states = iter([503] * 1000)
        assert wait_until_ready(url, 0.3, interval=0.05) is False
    finally:
        server.shutdown()
    assert wait_until_ready("http://127.0.0.1:9", 0.2, interval=0.05) is False       # nothing listening


# ---- drain mode ----------------------------------------------------------------------------------------------------------


def test_drain_mode_sends_new_callers_to_the_restaurant_while_calls_on_the_line_carry_on(tmp_path, monkeypatch):
    from orderline.session import CallSession
    from orderline.voice.routes import twilio_signature

    from .test_session import MENU

    settings = Settings(data_dir=tmp_path, demo=False, allowed_hosts=("testserver",), twilio_auth_token="secret",
                        twilio_account_sid="AC1", public_url="https://orders.example.test", staff_phone="+4930123")
    c = TestClient(create_app(settings))
    # (the app's own pre-check is used here: it looks at the drain flag first; "healthy" is stubbed for the rest)
    monkeypatch.setattr("orderline.voice.routes.voice_available", lambda *a, **k: {"available": True})
    live = CallSession(store=c.app.state.store, menu=MENU, channel="twilio", engine="local", phone="+4915112345678")
    c.app.state.live[live.id] = live
    form = {"CallSid": "CA1", "From": "+4915112345678"}
    signature = twilio_signature("secret", "https://orders.example.test/twilio/voice", form)

    def ring():
        return c.post("/twilio/voice", data=form, headers={"X-Twilio-Signature": signature}).text

    drain.set_draining(tmp_path, True)
    answer = ring()
    assert "<Dial " in answer and "<Connect>" not in answer
    assert live.id in c.app.state.live                                           # the call that was on the line is untouched
    drain.set_draining(tmp_path, False)
    assert not drain.is_draining(tmp_path)
    assert "<Connect>" in ring()                                                   # and back to normal when it is switched off


def test_the_drain_command(tmp_path, capsys):
    assert drain.main(["--data-dir", str(tmp_path), "status"]) == 0 and "not draining" in capsys.readouterr().out
    assert drain.main(["--data-dir", str(tmp_path), "on"]) == 0 and drain.is_draining(tmp_path)
    assert drain.main(["--data-dir", str(tmp_path), "status"]) == 0 and "draining" in capsys.readouterr().out.splitlines()[-1]
    assert drain.main(["--data-dir", str(tmp_path), "off"]) == 0 and not drain.is_draining(tmp_path)


def test_waiting_for_the_line_to_empty():
    calls = iter([2, 1, 0])
    waited = []
    import orderline.drain as module

    original = module.live_calls
    module.live_calls = lambda url: next(calls)
    try:
        assert drain.wait_for_quiet("http://x", 60, interval=0, sleep=lambda s: waited.append(s)) is True
        module.live_calls = lambda url: 1
        clock = iter(range(0, 1000, 10))
        assert drain.wait_for_quiet("http://x", 25, interval=0, sleep=lambda s: None, now=lambda: next(clock)) is False
    finally:
        module.live_calls = original
    assert len(waited) == 2


# ---- backups --------------------------------------------------------------------------------------------------------------


def make_data(tmp_path):
    data = tmp_path / "data"
    store = Store(data / "orderline.db")
    add_call(store, "a", age=1, order=True)
    store.close()
    from orderline.auth import Auth

    auth = Auth(data / "users.db")
    auth.add_user("maria", "a long enough password")
    auth.close()
    return data


def test_a_snapshot_is_whole_and_a_restore_can_be_checked(tmp_path):
    data = make_data(tmp_path)
    manifest = backup.snapshot(data, tmp_path / "snap")
    assert set(manifest["databases"]) == {"orderline.db", "users.db"}
    report = backup.verify(tmp_path / "snap")
    assert report["ok"] and report["rows"]["orderline.db"]["calls"] == 1 and report["rows"]["users.db"]["users"] == 1


def test_a_snapshot_taken_while_the_app_is_writing_is_consistent(tmp_path):
    data = make_data(tmp_path)
    live = sqlite3.connect(data / "orderline.db", isolation_level=None)
    live.execute("PRAGMA journal_mode=WAL")
    live.execute("BEGIN")
    live.execute("UPDATE calls SET caller_name = 'uncommitted'")
    backup.snapshot(data, tmp_path / "snap")
    live.execute("ROLLBACK")
    live.close()
    copy = sqlite3.connect(tmp_path / "snap" / "orderline.db")
    assert copy.execute("SELECT caller_name FROM calls").fetchone()[0] == "Lena"
    copy.close()


def test_verify_finds_damaged_missing_and_altered_copies(tmp_path):
    data = make_data(tmp_path)
    backup.snapshot(data, tmp_path / "snap")
    shutil.copytree(tmp_path / "snap", tmp_path / "bad")
    (tmp_path / "bad" / "users.db").unlink()
    assert "users.db is missing" in backup.verify(tmp_path / "bad")["problems"]
    shutil.copytree(tmp_path / "snap", tmp_path / "rot")
    (tmp_path / "rot" / "orderline.db").write_bytes(b"this is not a database" * 100)
    assert any("integrity" in p or "file is not a database" in p for p in backup.verify(tmp_path / "rot")["problems"])
    shutil.copytree(tmp_path / "snap", tmp_path / "changed")
    db = sqlite3.connect(tmp_path / "changed" / "orderline.db")
    db.execute("DELETE FROM turns")
    db.commit()
    db.close()
    assert "different row counts" in " ".join(backup.verify(tmp_path / "changed")["problems"])
    assert backup.verify(tmp_path / "nothing")["ok"] is False
    with pytest.raises(FileNotFoundError):
        backup.snapshot(tmp_path / "empty", tmp_path / "x")


def test_the_backup_command_and_its_marker(tmp_path, capsys):
    data = make_data(tmp_path)
    assert backup.main(["--data-dir", str(data), "snapshot", str(tmp_path / "s")]) == 0
    assert "orderline.db" in capsys.readouterr().out
    assert backup.main(["verify", str(tmp_path / "s")]) == 0
    assert backup.main(["--data-dir", str(data), "mark-ok", "backup"]) == 0
    assert 0 <= backup.age_hours(data, "backup") < 0.1 and backup.age_hours(data, "drill") is None
    assert backup.main(["verify", str(tmp_path / "missing")]) == 1


BASH = shutil.which("bash")
FAKE_RESTIC = """#!/usr/bin/env bash
# A stand-in for restic: the "repository" is a folder; backup copies the folder it is run in, restore puts it back below the
# target with its original path (like restic does).
repo="$RESTIC_REPOSITORY"
cmd="$1"; shift
case "$cmd" in
  snapshots) [ -f "$repo/latest" ] ;;
  init) mkdir -p "$repo" ;;
  backup) id="snap$(date +%s%N)"; mkdir -p "$repo/$id/original/path"; cp -r . "$repo/$id/original/path/"
          echo "$id" > "$repo/latest"; echo "$@" > "$repo/last-backup-args" ;;
  forget) echo "$@" > "$repo/last-forget-args" ;;
  restore) target=""; while [ $# -gt 0 ]; do [ "$1" = "--target" ] && target="$2"; shift; done
           mkdir -p "$target"; cp -r "$repo/$(cat "$repo/latest")/." "$target/" ;;
  check) exit 0 ;;
  *) echo "fake restic: unknown $cmd" >&2; exit 2 ;;
esac
"""


def posix(path: Path) -> str:
    return re.sub(r"^([A-Za-z]):", lambda m: "/" + m.group(1).lower(), path.as_posix())


@pytest.mark.skipif(BASH is None, reason="needs bash")
def test_the_backup_restore_and_drill_scripts_work_end_to_end_with_a_stand_in_for_restic(tmp_path):
    data = make_data(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "restic").write_text(FAKE_RESTIC, encoding="utf-8", newline="\n")
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    env = {"PATH": f"{posix(bin_dir)}:/usr/bin:/bin", "RESTIC_REPOSITORY": posix(tmp_path / "repo"), "RESTIC_PASSWORD_FILE": "x",
           "ORDERLINE_DATA_DIR": posix(data), "ORDERLINE_PYTHON": posix(Path(sys.executable)), "ORDERLINE_BACKUP_TMP": posix(tmp),
           "PYTHONPATH": posix(ROOT), "SYSTEMROOT": "C:/Windows", "BACKUP_KEEP_WITHIN": "14d"}

    def run(script, *args):
        command = [BASH, posix(DEPLOY / "backup" / script), *args]
        return subprocess.run(command, env=env, capture_output=True, text=True, timeout=120)

    first = run("backup.sh")
    assert first.returncode == 0, first.stderr + first.stdout
    assert "backup done" in first.stdout and backup.age_hours(data, "backup") is not None
    assert "--keep-within 14d --prune" in (tmp_path / "repo" / "last-forget-args").read_text()
    assert list(tmp.iterdir()) == []                                           # the temporary snapshot is removed
    restored = run("restore.sh", "latest", posix(tmp_path / "restored"))
    assert restored.returncode == 0, restored.stderr + restored.stdout
    assert "verified" in restored.stdout
    assert run("drill.sh").returncode == 0 and backup.age_hours(data, "drill") is not None
    # A broken backup makes the drill fail: damage the stored database.
    stored = next((tmp_path / "repo").rglob("orderline.db"))
    stored.write_bytes(b"garbage" * 1000)
    broken = run("drill.sh")
    assert broken.returncode != 0 and "integrity" in (broken.stdout + broken.stderr)
    assert run("restore.sh").returncode != 0                                   # missing arguments are refused


@pytest.mark.skipif(BASH is None, reason="needs bash")
def test_the_scripts_refuse_to_run_without_the_repository_settings():
    for script in ("backup.sh", "restore.sh", "drill.sh"):
        bare = subprocess.run([BASH, posix(DEPLOY / "backup" / script), "latest", "x"], env={"PATH": "/usr/bin:/bin"},
                              capture_output=True, text=True)
        assert bare.returncode != 0 and "RESTIC_REPOSITORY" in bare.stderr, script


# ---- the files in deploy/ ----------------------------------------------------------------------------------------------------


def test_the_caddyfile_makes_only_twilio_and_the_login_public():
    text = (DEPLOY / "Caddyfile").read_text(encoding="utf-8")
    public = re.search(r"@public path (.*)", text).group(1).split()
    assert set(public) == {"/twilio/*", "/login", "/api/login", "/api/logout", "/static/*", "/health"}
    internal = re.search(r"@internal path (.*)", text).group(1).split()
    assert set(internal) == {"/health/detail", "/api/voice"}
    assert "respond 404" in text and "remote_ip {$BOARD_ALLOW_IPS:private_ranges}" in text and "respond @outside 403" in text
    assert text.count("reverse_proxy 127.0.0.1:8170") == 2 and "flush_interval -1" in text
    assert "Strict-Transport-Security" in text and "request>headers delete" in text
    # The board handler comes after the public one and is the last: everything not listed falls into the restricted block.
    assert text.index("handle @public") < text.index("@outside")


def test_every_setting_in_the_production_example_is_one_the_app_reads():
    config = (ROOT / "orderline" / "config.py").read_text(encoding="utf-8")
    names = set(re.findall(r'"((?:ORDERLINE|TWILIO|OLLAMA|OPENAI)_[A-Z_]+)"', config))
    names |= {"OLLAMA_URL"}
    example = (DEPLOY / "orderline.env.example").read_text(encoding="utf-8")
    keys = set(re.findall(r"^([A-Z_]+)=", example, flags=re.M))
    assert keys <= names, keys - names
    values = dict(re.findall(r"^([A-Z_]+)=(.*)$", example, flags=re.M))
    assert values["ORDERLINE_DEMO"] == "0" and values["ORDERLINE_RECORD_CALLS"] == "0" and values["ORDERLINE_ENGINE"] == "local"
    assert not any(values[secret] for secret in ("TWILIO_AUTH_TOKEN", "TWILIO_ACCOUNT_SID"))        # no secret is committed


def test_the_systemd_units_fit_together():
    units = {path.name: path.read_text(encoding="utf-8") for path in (DEPLOY / "systemd").iterdir()}
    assert set(units) == {"orderline.service", "orderline-ollama.service", "orderline-piper.service", "orderline-backup.service",
                          "orderline-backup.timer", "orderline-drill.service", "orderline-drill.timer"}
    app = units["orderline.service"]
    assert "--host 127.0.0.1" in app and "--no-proxy-headers" in app and "EnvironmentFile=/etc/orderline/orderline.env" in app
    assert "-m orderline.warmup --wait" in app and "orderline-ollama.service" in app and "orderline-piper.service" in app
    assert "ReadWritePaths=/var/lib/orderline" in app and "NoNewPrivileges=true" in app
    assert "OLLAMA_KEEP_ALIVE=-1" in units["orderline-ollama.service"]
    from orderline.voice.models import piper_server_command

    command = piper_server_command("de_DE-thorsten-medium")
    piper = units["orderline-piper.service"]
    assert all(part in piper for part in ("piper.http_server", "-m de_DE-thorsten-medium", "--host 127.0.0.1", "--port 5000"))
    assert command[command.index("--from") + 1] in piper
    assert "OnCalendar=*-*-* 03:30:00" in units["orderline-backup.timer"] and "Persistent=true" in units["orderline-backup.timer"]
    assert "backup.sh" in units["orderline-backup.service"] and "drill.sh" in units["orderline-drill.service"]
    assert "OnCalendar=monthly" in units["orderline-drill.timer"]
    for name, text in units.items():                                            # every program a unit starts exists
        for path in re.findall(r"(/opt/orderline/deploy/[\w/.-]+)", text):
            assert (ROOT / path.removeprefix("/opt/orderline/")).is_file(), (name, path)
        for module in re.findall(r"-m (orderline\.[\w.]+)", text):
            assert (ROOT / (module.replace(".", "/") + ".py")).is_file(), (name, module)


def test_the_backup_example_keeps_backups_short_and_the_scripts_are_executable():
    example = (DEPLOY / "backup" / "backup.env.example").read_text(encoding="utf-8")
    assert "BACKUP_KEEP_WITHIN=14d" in example and "RESTIC_PASSWORD_FILE" in example
    assert not re.search(r"(?m)^AWS_SECRET_ACCESS_KEY=.+", example)
    for script in ("backup.sh", "restore.sh", "drill.sh"):
        text = (DEPLOY / "backup" / script).read_text(encoding="utf-8")
        assert text.startswith("#!/usr/bin/env bash") and "set -euo pipefail" in text
