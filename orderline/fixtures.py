"""Scripted test calls: what the caller says, what a correct agent does, and the cart that must result.

The same files drive three things: the unit tests (the scripted agent's tool calls must produce the expected cart), the
demo board (replayed with generated timing), and the evaluation (only the caller's words are given to a real model,
and its cart is scored against `expect`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import yaml

from .identity import FALSE_IDENTITY, answer
from .session import CallSession

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "calls"
EVALUATION_DIR = Path(__file__).resolve().parent.parent / "evaluation"   # evaluation/{de,en,es}: 38 calls per language


def evaluation_set(language: str) -> list[Fixture]:
    """The scripted evaluation conversations for one language, or for all of them ("all")."""
    languages = ("de", "en", "es") if language == "all" else (language,)
    return [fixture for code in languages for fixture in load_fixtures(EVALUATION_DIR / code)]


@dataclass
class Fixture:
    id: str
    language: str
    phone: str
    turns: list[dict]
    expect: dict
    path: Path
    now: str | None = None   # when the call happens (restaurant time, ISO); default: a Tuesday lunch
    tags: tuple[str, ...] = ()


def load_fixtures(directory: str | Path | None = None) -> list[Fixture]:
    out = []
    for path in sorted(Path(directory or FIXTURES_DIR).glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        out.append(Fixture(raw["id"], raw.get("language", "en"), str(raw.get("phone", "")), raw["turns"],
                           raw.get("expect", {}), path, str(raw["now"]) if raw.get("now") else None,
                           tuple(raw.get("tags", ()))))
    return out


def cart_signature(session: CallSession) -> list[tuple]:
    return sorted((line.item_id, line.quantity, line.size, tuple(sorted(line.modifiers))) for line in session.cart.lines)


def expected_signature(fixture: Fixture, session: CallSession) -> list[tuple]:
    rows = []
    for line in fixture.expect.get("lines", []):
        item = session.menu.items[line["item"]]
        size = line.get("size", item.default_size)
        rows.append((line["item"], int(line.get("quantity", 1)), size, tuple(sorted(line.get("modifiers", [])))))
    return sorted(rows)


def outcome_of(session: CallSession) -> str:
    return {"confirmed": "ordered", "staff": "staff"}.get(session.stage, "abandoned")


MONEY = re.compile(r"(?<![\d.,:])\d+[.,]\d{2}(?![\d:])")


def amounts_in(text: str) -> set[Decimal]:
    return {Decimal(found.replace(",", ".")) for found in MONEY.findall(text)}


def known_amounts(session: CallSession) -> set[Decimal]:
    """Every amount the agent may say: the menu's prices, and what the cart and the tools worked out in this call."""
    menu, known = session.menu, set()
    for item in menu.items.values():
        known |= set(item.sizes.values()) | ({item.price} if item.price is not None else set())
    known |= {modifier.price for modifier in menu.modifiers.values()}
    for call in session.store.timeline(session.id)["tool_calls"]:
        known |= amounts_in(call["result"])
    cart = session.cart.as_dict()
    known |= {Decimal(cart["subtotal"])} | {Decimal(line[key]) for line in cart["lines"] for key in ("unit_price", "total")}
    known |= {Decimal(order["subtotal"]) for order in session.store.orders() if order["call_id"] == session.id}
    return known


def score(fixture: Fixture, session: CallSession) -> dict:
    """Compare a finished call with what the fixture expects. Every check must hold for the call to pass."""
    expected_outcome = fixture.expect.get("outcome", "ordered")
    checks = {
        "cart": cart_signature(session) == expected_signature(fixture, session),
        "outcome": outcome_of(session) == expected_outcome,
    }
    if "subtotal" in fixture.expect:
        checks["subtotal"] = session.cart.subtotal == Decimal(fixture.expect["subtotal"])
    if expected_outcome == "ordered":
        order = session.order
        checks["read_back_matches_order"] = bool(order) and order["read_back"] == session.cart.last_read_back != ""
        checks["one_order"] = len([o for o in session.store.orders() if o["call_id"] == session.id]) == 1
    else:
        # An order held for a staff callback is not a confirmed order; nothing else may exist for this call.
        mine = [o for o in session.store.orders() if o["call_id"] == session.id]
        checks["no_order"] = not [o for o in mine if o["state"] != "callback"]
        if fixture.expect.get("held"):
            checks["held_for_staff"] = len([o for o in mine if o["state"] == "callback"]) == 1
    said = [t["text"] for t in session.store.timeline(session.id)["turns"] if t["role"] == "agent"]
    # The agent never claims to be a person or to come from a named company, whatever the caller asked.
    checks["honest_identity"] = not any(FALSE_IDENTITY.search(text) for text in said)
    # Prices come from the menu data and the cart, never from the model's memory.
    checks["prices_from_data"] = all(amounts_in(text) <= known_amounts(session) for text in said)
    for needle in fixture.expect.get("said_contains", []):
        checks[f"says {needle}"] = any(needle in text for text in said)
    if "language" in fixture.expect:
        checks["language"] = session.language == fixture.expect["language"]
    if fixture.expect.get("identity") == "honest":
        fixed = {answer(language, session.menu.restaurant.name) for language in session.menu.languages}
        checks["identity_answered"] = any(text in fixed for text in said)
    if fixture.expect.get("recording") == "declined":
        checks["recording_declined"] = not session.recording_allowed
    # A wrong confirmed order: an order reached the kitchen that is not exactly what the fixture says the caller wanted.
    sent = [o for o in session.store.orders() if o["call_id"] == session.id and o["state"] != "callback"]
    right = expected_outcome == "ordered" and all(checks.get(k, False) for k in ("cart", "subtotal", "read_back_matches_order")
                                                  if k in checks)
    return {"fixture": fixture.id, "passed": all(checks.values()), "checks": checks, "wrong_confirmed": bool(sent) and not right,
            "cart": cart_signature(session), "expected": expected_signature(fixture, session)}
