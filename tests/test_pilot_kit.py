import csv
import re
from decimal import Decimal
from pathlib import Path

import pytest

from orderline import pilot_results
from orderline.cart import Cart
from orderline.menu import load_menu
from orderline.pilot_results import COLUMNS, SCENARIOS, main, read_sheet, summarise
from orderline.store import Store

from .test_privacy import add_call

TESTING = Path(__file__).resolve().parent.parent / "docs" / "testing"
MENU = load_menu()


def row(**overrides):
    base = dict(call_id="call_x", date="2026-12-10", tester="Ana", language="de", scenario="simple", line="mobile-good",
                background="", disclosure_heard="yes", order_confirmed="yes", wrong_confirmed_order="no", asked_for_person="no",
                transfer_ok="na", silence="no", identity_honest="na", language_followed="na", notes="")
    return base | overrides


def sheet(tmp_path, rows, name="sheet.csv"):
    path = tmp_path / name
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return path


def good_calls(language, n=30):
    rows = [row(language=language, call_id=f"c{language}{i}", scenario=SCENARIOS[i % len(SCENARIOS)]) for i in range(n)]
    for r in rows:
        if r["scenario"] == "person":
            r.update(asked_for_person="yes", transfer_ok="yes")
        if r["scenario"] == "identity":
            r.update(identity_honest="yes")
    return rows


def test_the_blank_sheet_has_the_columns_the_scorer_reads():
    with open(TESTING / "results-sheet.csv", encoding="utf-8", newline="") as handle:
        assert next(csv.reader(handle)) == COLUMNS
    assert read_sheet(TESTING / "results-sheet.csv") == ([], [])


def test_a_clean_run_passes_the_gate_in_every_language(tmp_path, capsys):
    rows = [r for language in ("de", "en", "es") for r in good_calls(language)]
    path = sheet(tmp_path, rows)
    summary = summarise(read_sheet(path)[0])
    assert all(info["passed"] and info["enough_calls"] and info["missing_scenarios"] == [] for info in summary.values())
    assert main([str(path), "--data-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert out.count("[pass]") == 15 and "FAIL" not in out and "not measured" in out


@pytest.mark.parametrize(("change", "gate"), [
    ({"wrong_confirmed_order": "yes"}, "no wrong confirmed order"),
    ({"silence": "yes"}, "no call ended in silence"),
    ({"disclosure_heard": "no"}, "the AI disclosure was heard on every call"),
])
def test_one_bad_call_fails_its_gate(tmp_path, change, gate, capsys):
    rows = good_calls("de")
    rows[0].update(change)
    path = sheet(tmp_path, rows)
    assert main([str(path), "--data-dir", str(tmp_path)]) == 1
    assert f"[FAIL] {gate}" in capsys.readouterr().out


def test_a_person_who_asked_and_was_not_connected_fails_and_an_untruthful_identity_answer_fails(tmp_path):
    rows = good_calls("en")
    next(r for r in rows if r["scenario"] == "person")["transfer_ok"] = "no"
    next(r for r in rows if r["scenario"] == "identity")["identity_honest"] = "no"
    gate = summarise(read_sheet(sheet(tmp_path, rows))[0])["en"]["gate"]
    assert gate["everyone who asked for a person got staff or an SMS"] is False
    assert gate["the identity answer was always honest"] is False


def test_an_invalid_sheet_is_refused_with_the_row_and_the_reason(tmp_path):
    rows = [row(language="fr"), row(scenario="person"), row(scenario="identity"), row(asked_for_person="yes", transfer_ok="na"),
            row(call_id="", wrong_confirmed_order="maybe")]
    problems = read_sheet(sheet(tmp_path, rows))[1]
    text = "\n".join(problems)
    assert "row 2: language is 'fr'" in text and "row 3: a 'person' call must have asked_for_person" in text
    assert "row 4: an 'identity' call must say whether" in text and "row 5: someone asked for a person" in text
    assert "row 6: no call_id" in text and "row 6: wrong_confirmed_order is 'maybe'" in text
    assert main([str(sheet(tmp_path, rows, "bad.csv")), "--data-dir", str(tmp_path)]) == 1
    wrong_columns = tmp_path / "wrong.csv"
    wrong_columns.write_text("a,b\n1,2\n", encoding="utf-8")
    assert "the columns must be exactly" in read_sheet(wrong_columns)[1][0]


def test_latency_per_language_is_read_from_the_call_records(tmp_path):
    data = tmp_path / "data"
    store = Store(data / "orderline.db")
    for call_id, totals in (("c1", (900, 1100)), ("c2", (1000, 3000))):
        add_call(store, call_id, age=1)
        for total_ms in totals:
            store.add_reply(call_id, 50, total_ms=total_ms, engine="local", at="2026-12-10T12:00:00.000+01:00")
    summary = summarise([row(call_id="c1"), row(call_id="c2"), row(call_id="gone")], store)
    store.close()
    latency = summary["de"]["latency_ms"]
    assert latency["replies"] >= 4 and latency["p50"] is not None and latency["p95"] >= 3000
    assert summary["en"]["calls"] == 0 and summary["en"]["passed"] is False


# ---- the scripts ------------------------------------------------------------------------------------------------------------


EXPECTED_LINES = {   # the right cart for each scenario in the scripts: (item, quantity, size)
    "simple": [("chicken-taco", 2, None), ("horchata", 1, "large")],
    "numbers": [("chicken-burrito", 1, None), ("mexican-coke", 2, None)],
    "combo": [("taco-menu", 1, None)],
    "change": [("carnitas-taco", 4, None)],
    "missing_size": [("horchata", 1, None)],
    "identity": [("elote", 1, None)],
    "noisy": [("mushroom-taco", 3, None)],
    "bad_line": [("cheese-quesadilla", 1, None), ("chips-and-salsa", 1, None)],
    "mixed": [("chicken-taco", 2, None), ("agua-de-jamaica", 1, "large")],
    "big_order": [("al-pastor-taco", 16, None)],
}


def total(lines):
    cart = Cart(MENU)
    for item, quantity, size in lines:
        cart.add_item(item, quantity, size, modifiers=["horchata"] if item == "taco-menu" else None)
    return cart.subtotal


@pytest.mark.parametrize(("language", "money"), [
    ("en", lambda d: f"EUR {d:.2f}"),
    ("de", lambda d: f"{d:.2f}".replace(".", ",") + " Euro"),
    ("es", lambda d: f"{d:.2f}".replace(".", ",") + " euros"),
])
def test_every_script_has_the_twelve_scenarios_and_the_right_totals(language, money):
    text = (TESTING / f"scripts-{language}.md").read_text(encoding="utf-8")
    rows = {match.group(1): match.group(0) for match in re.finditer(r"^\| \d+ \| `(\w+)` .*$", text, flags=re.M)}
    assert set(rows) == set(SCENARIOS)
    for scenario, lines in EXPECTED_LINES.items():
        assert money(total(lines) if scenario != "big_order" else Decimal("60.00")) in rows[scenario], (language, scenario)


def test_the_guide_lists_every_scenario_and_the_call_counts_add_up():
    text = (TESTING / "README.md").read_text(encoding="utf-8")
    for scenario in SCENARIOS:
        assert f"| `{scenario}` |" in text and f"| {scenario} |" in text
    counts = re.findall(r"^\| \w+ \| (\d+) \| (\d+) \| (\d+) \|$", text, flags=re.M)
    assert tuple(sum(int(c[i]) for c in counts) for i in range(3)) == (30, 40, 50)


def test_the_operations_runbook_covers_what_the_plan_asks_for():
    text = (TESTING.parent / "operations.md").read_text(encoding="utf-8").lower()
    for needle in ("onboarding a restaurant", "menu_import", "menu_check", "/twilio/voice", "/twilio/fallback", "users add",
                   "orderline.drain on", "rollback", "rotating keys and secrets", "restore.sh", "drill",
                   "restore into the live system", "health/detail", "orderline.privacy"):
        assert needle in text, needle
    assert pilot_results.MINIMUM_CALLS == 30
