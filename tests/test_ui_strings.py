"""The staff screens hold keys, not sentences: every visible word is in locales/{de,en,es}.json."""

import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from orderline.app import create_app
from orderline.config import Settings

from .test_app import PASSWORD, client

STATIC = Path(__file__).resolve().parent.parent / "orderline" / "static"
LANGS = ("de", "en", "es")
LOCALES = {code: json.loads((STATIC / "locales" / f"{code}.json").read_text(encoding="utf-8")) for code in LANGS}
JS = sorted(path for path in STATIC.glob("*.js") if path.name not in ("icons.js", "mic-worklet.js"))
HTML = sorted(STATIC.glob("*.html"))
FIELDS = re.compile(r"{(\w+)}")

# Families of keys the code builds from a value ("state." + the order's state).
DYNAMIC = {
    "day.": range(7), "month.": range(12),
    "state.": ["callback", "preparing", "ready", "picked_up", "rejected"],
    "column.": ["callback", "preparing", "ready", "picked_up", "rejected"],
    "step.": ["taking", "changes", "read_back", "confirmed", "kitchen"],
    "filter.": ["all", "ordered", "staff", "abandoned"],
    "lang.name.": LANGS, "lang.self.": LANGS,
    "category.": ["tacos", "burritos", "quesadillas", "sides", "drinks", "menus"],
    "size.": ["regular", "large"],
    "engine.": ["local", "realtime", "realtime_short", "scripted", "self_hosted"],
    "part.": ["transcribe", "model", "tool", "audio"],
    "alerts.": ["on", "off"],
    "privacy.count.": ["calls", "orders", "turns", "tool_calls", "replies", "interruptions", "recordings"],
}
PLURALS = ["board.callbacks", "board.calls", "board.orders", "board.staff", "calls.ordered", "calls.today", "cart.summary",
           "menu.pickup", "orders.picked_up", "orders.preparing", "orders.ready", "queue.after_yes", "queue.summary",
           "stage.items"]


def strip_comments(source: str) -> str:
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    return re.sub(r"(?m)(^|[\s;{(,])//.*$", r"\1", source)


def literals(source: str):
    """(text, what came just before it) for every string and template literal; ${...} parts are left out."""
    for match in re.finditer(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'|`(?:[^`\\]|\\.)*`', source):
        raw = match.group(0)
        text = re.sub(r"\$\{[^}]*\}", "\0", raw[1:-1]) if raw[0] == "`" else raw[1:-1]
        yield text, source[max(0, match.start() - 24):match.start()]


def looks_like_ui_text(text: str, before: str) -> bool:
    text = text.replace("\0", "").strip()
    if not re.search(r"[A-Za-z]{3}", text) or "class" in before or "console." in before:
        return False
    if re.fullmatch(r"[\w./:#@%?&=+-]*", text) and " " not in text:     # a path, a key, a class name, a header, a unit
        return bool(re.fullmatch(r"[A-Z][a-z]{3,}", text))              # ... but one capitalised word is a label
    if text in ("Content-Type", "now ink"):   # a header name; a CSS class list written as a ternary branch
        return False
    return bool(re.match(r"[A-Z][a-z]+", text) or (re.fullmatch(r"[a-z][a-z' ,.]*", text) and " " in text))


@pytest.mark.parametrize("code", LANGS)
def test_a_locale_file_is_complete_and_consistent(code):
    keys = set(LOCALES["en"])
    assert set(LOCALES[code]) == keys, (set(LOCALES[code]) ^ keys)
    for key, value in LOCALES[code].items():
        assert value.strip() and "TODO" not in value, key
        assert set(FIELDS.findall(value)) == set(FIELDS.findall(LOCALES["en"][key])), key


def test_every_key_the_pages_and_the_code_use_exists_in_every_language():
    used = set()
    for path in JS:
        source = path.read_text(encoding="utf-8")
        used |= set(re.findall(r'\bt\("([\w.]+)"', source)) | set(re.findall(r'\? "([a-z]+\.[a-z_.]+)" :', source))
        used |= set(re.findall(r'\[\s*"([a-z]+\.[a-z_]+)"', source))                       # lists of keys (columns, parts)
        used |= {f"{key}_{form}" for key in re.findall(r'\bplural\("([\w.]+)"', source) for form in ("one", "other")}
    for path in JS:   # a key anywhere in the code counts (t(cond ? "a.b" : "c.d"), lists of keys, template parts)
        source = strip_comments(path.read_text(encoding="utf-8"))
        used |= {key for key in LOCALES["en"] if f'"{key}"' in source}
    for path in HTML:
        used |= set(re.findall(r'data-i18n(?:-aria|-placeholder)?="([\w.]+)"', path.read_text(encoding="utf-8")))
    for prefix, values in DYNAMIC.items():
        used |= {f"{prefix}{value}" for value in values}
    used |= {f"{key}_{form}" for key in PLURALS for form in ("one", "other")}
    for code in LANGS:
        assert used <= set(LOCALES[code]), (code, sorted(used - set(LOCALES[code])))
    unused = set(LOCALES["en"]) - used
    assert unused == set(), sorted(unused)


@pytest.mark.parametrize("path", JS, ids=lambda p: p.name)
def test_the_scripts_hold_no_hard_coded_ui_strings(path):
    source = strip_comments(path.read_text(encoding="utf-8"))
    found = [text.replace("\0", "…") for text, before in literals(source) if looks_like_ui_text(text, before)]
    assert found == [], f"{path.name} has text that belongs in locales/*.json: {found}"


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack: list[tuple[str, dict]] = []
        self.loose: list[str] = []
        self.untranslated: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag not in ("meta", "link", "input", "br", "img"):
            self.stack.append((tag, attrs))
        if "aria-label" in attrs and "data-i18n-aria" not in attrs:
            self.untranslated.append(f"<{tag} aria-label={attrs['aria-label']!r}>")
        for name in ("placeholder", "alt"):
            if name in attrs and f"data-i18n-{name}" not in attrs:
                self.untranslated.append(f"<{tag} {name}={attrs[name]!r}>")

    def handle_endtag(self, tag):
        while self.stack and self.stack[-1][0] != tag:
            self.stack.pop()
        if self.stack:
            self.stack.pop()

    def handle_data(self, data):
        text = data.replace("\xa0", " ").strip()
        if not re.search(r"[A-Za-z]", text) or any(tag in ("script", "style") for tag, _ in self.stack):
            return
        if any("data-i18n" in attrs or "brand" in (attrs.get("class") or "").split() for _, attrs in self.stack):
            return
        self.loose.append(text)


@pytest.mark.parametrize("path", HTML, ids=lambda p: p.name)
def test_the_pages_hold_no_hard_coded_text(path):
    parser = Text()
    parser.feed(path.read_text(encoding="utf-8"))
    assert parser.loose == [] and parser.untranslated == [], (parser.loose, parser.untranslated)


def test_the_lint_itself_catches_hard_coded_strings():
    assert looks_like_ui_text("Sign out", "h(button, ") and looks_like_ui_text("Greeting", "h(b, {}, ")
    assert looks_like_ui_text("none yet", ": ") and looks_like_ui_text("Hello ", "`")
    assert not looks_like_ui_text("stage-name warn", "{ class: ") and not looks_like_ui_text("k-llm", "class: ")
    assert not looks_like_ui_text("/api/board", "api(") and not looks_like_ui_text("ms", ", ")
    assert not looks_like_ui_text("board.title", "t(")
    parser = Text()
    parser.feed('<main><h1>Orders</h1><p data-i18n="x">Fine</p><nav aria-label="Main"></nav></main>')
    assert parser.loose == ["Orders"] and parser.untranslated


# ---- the language of the board, per user ---------------------------------------------------------------------------------


def test_each_user_has_their_own_board_language(tmp_path):
    c = client(tmp_path, demo=False)
    assert c.get("/api/me").json()["language"] is None
    assert c.post("/api/me/language", json={"language": "xx"}).status_code == 422
    assert c.post("/api/me/language", json={"language": "es"}).json() == {"language": "es"}
    assert c.get("/api/me").json()["language"] == "es"
    c.app.state.auth.add_user("jonas", PASSWORD)
    other = TestClient(c.app)
    other.post("/api/login", json={"username": "jonas", "password": PASSWORD})
    assert other.get("/api/me").json()["language"] is None           # not shared with the other account
    other.post("/api/me/language", json={"language": "de"})
    assert c.get("/api/me").json()["language"] == "es" and other.get("/api/me").json()["language"] == "de"
    c.post("/api/logout")
    again = c.post("/api/login", json={"username": "tester", "password": PASSWORD})
    assert again.status_code == 200 and c.get("/api/me").json()["language"] == "es"      # kept across sign-ins


def test_the_choice_is_kept_in_the_open_demo_by_the_browser_only(tmp_path):
    settings = Settings(data_dir=tmp_path, demo=True, allowed_hosts=("127.0.0.1",))
    c = TestClient(create_app(settings), client=("127.0.0.1", 5000), base_url="http://127.0.0.1")
    assert c.post("/api/me/language", json={"language": "de"}).json() == {"language": "de"}
    assert c.get("/api/me").json() == {"user": "demo", "open": True, "admin": True, "language": None}


def test_the_locale_files_are_served_and_old_databases_get_the_language_column(tmp_path):
    import sqlite3

    c = client(tmp_path, demo=False)
    assert c.get("/static/locales/de.json").json()["nav.orders"] == "Bestellungen"
    path = tmp_path / "old" / "users.db"
    path.parent.mkdir()
    old = sqlite3.connect(path)
    old.executescript("CREATE TABLE users (username TEXT PRIMARY KEY, password_hash TEXT NOT NULL, disabled INTEGER NOT NULL "
                      "DEFAULT 0, created_at TEXT NOT NULL); INSERT INTO users VALUES ('maria', 'x', 0, 'then');")
    old.commit()
    old.close()
    from orderline.auth import Auth

    auth = Auth(path)
    auth.set_language("maria", "es")
    assert auth.language("maria") == "es"


# ---- tickets in the staff member's language -------------------------------------------------------------------------------


def live_call(c, language):
    """A call on the app's own clock (the orders list shows the last 12 hours), whenever the tests run."""
    from orderline.session import CallSession

    from .test_session import MENU

    return CallSession(store=c.app.state.store, menu=MENU, channel="browser", engine="scripted", language=language,
                       now=c.app.state.now, enforce_hours=False)


def test_tickets_show_item_names_in_the_staff_language_whatever_the_caller_spoke(tmp_path):
    c = client(tmp_path, demo=False)
    call = live_call(c, "es")
    call.caller_said("Quiero dos tacos al pastor sin cebolla y una horchata grande, eso es todo.", "es")
    call.run_tool("add_item", {"item": "taco al pastor", "quantity": 2, "modifiers": ["sin cebolla"]})
    call.run_tool("add_item", {"item": "horchata", "size": "grande"})
    call.run_tool("read_back")
    call.caller_said("Sí, a nombre de Ana.", "es")
    call.run_tool("confirm_order", {"customer_name": "Ana"})
    c.app.state.live[call.id] = call
    seen = {}
    for language in LANGS:
        order = c.get(f"/api/orders?lang={language}").json()[0]
        assert order["language"] == "es"                                  # the caller's language is still on the ticket
        seen[language] = [(line["name"], line["size_name"], line["modifiers"]) for line in order["lines"]]
    assert seen["de"] == [("Taco al Pastor", None, ["Ohne Zwiebeln"]), ("Horchata", "groß", [])]
    assert seen["en"] == [("Al pastor taco", None, ["No onion"]), ("Horchata", "large", [])]
    assert seen["es"] == [("Taco al pastor", None, ["Sin cebolla"]), ("Horchata", "grande", [])]
    assert c.get("/api/orders?lang=xx").json()[0]["lines"][0]["name"] == "Al pastor taco"          # unknown: English
    board = c.get("/api/board?lang=de").json()
    assert board["queue"][0]["lines"][0]["name"] == "Taco al Pastor"
    detail = c.get(f"/api/calls/{call.id}?lang=de").json()
    assert detail["order"]["lines"][1]["size_name"] == "groß" and detail["call"]["cart"]["lines"][0]["name"] == "Taco al Pastor"
    assert detail["live"]["cart"]["lines"][0]["name"] == "Taco al Pastor"
    assert c.get("/api/menu?lang=de").json()["restaurant"]["facts"][0].startswith("Geöffnet")
    assert c.get("/api/menu?lang=es").json()["restaurant"]["facts"][0].startswith("Abrimos")


def test_combos_show_their_contents_in_the_staff_language(tmp_path):
    c = client(tmp_path, demo=False)
    call = live_call(c, "en")
    call.caller_said("The taco combo with a horchata, that's all.")
    call.run_tool("add_item", {"item": "taco combo", "modifiers": ["horchata"]})
    call.run_tool("read_back")
    call.caller_said("Yes, for Ana.")
    call.run_tool("confirm_order", {"customer_name": "Ana"})
    line = c.get("/api/orders?lang=de").json()[0]["lines"][0]
    assert line["name"] == "Taco-Menü" and line["modifiers"] == ["mit Horchata"]
    assert line["includes"] == [{"quantity": 3, "name": "Taco al Pastor"}]
