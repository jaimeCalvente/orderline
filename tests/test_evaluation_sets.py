import asyncio
from dataclasses import replace

import pytest

from orderline.engines.scripted import replay
from orderline.evaluate import lunchtime, main
from orderline.fixtures import evaluation_set, score
from orderline.menu import load_menu
from orderline.session import CallSession
from orderline.store import Store

MENU = load_menu()
REQUIRED_TAGS = {"simple", "numbers", "combo", "sizes", "mind", "identity", "out of hours", "staff", "code-switching",
                 "prices", "no order", "big order"}


def play(fixture) -> tuple[dict, CallSession]:
    session = CallSession(store=Store(":memory:"), menu=MENU, channel="simulated", engine="scripted", phone=fixture.phone,
                          now=lunchtime(MENU, fixture))
    asyncio.run(replay(session, fixture, pace=0))
    return score(fixture, session), session


@pytest.mark.parametrize("language", ["de", "en", "es"])
def test_each_language_has_at_least_thirty_varied_conversations(language):
    fixtures = evaluation_set(language)
    assert len(fixtures) >= 30
    assert {tag for f in fixtures for tag in f.tags} >= REQUIRED_TAGS
    assert len({f.id for f in fixtures}) == len(fixtures) and all(f.language == language for f in fixtures)
    assert any(f.language != f.turns[1].get("language", f.language) for f in fixtures if "code-switching" in f.tags)


@pytest.mark.parametrize("fixture", evaluation_set("all"), ids=lambda f: f.id)
def test_the_scripted_agent_gets_every_evaluation_call_right(fixture):
    result, _ = play(fixture)
    assert result["passed"], result
    assert not result["wrong_confirmed"]


def test_the_command_line_scores_a_language_with_no_wrong_confirmed_order(capsys):
    assert main(["--engine", "scripted", "--lang", "de"]) == 0
    assert "Wrong confirmed orders: 0" in capsys.readouterr().out
    assert main(["--engine", "scripted", "--lang", "all", "--only", "numbers"]) == 0


def test_a_wrong_confirmed_order_is_counted_and_fails_the_run():
    fixture = next(f for f in evaluation_set("en") if "simple" in f.tags)
    wrong = replace(fixture, expect={**fixture.expect, "lines": [{"item": "elote", "quantity": 9}], "subtotal": "40.50"})
    result, _ = play(wrong)
    assert result["wrong_confirmed"] and not result["passed"]


def test_a_price_the_agent_made_up_is_caught():
    fixture = next(f for f in evaluation_set("en") if "prices" in f.tags)
    session = CallSession(store=Store(":memory:"), menu=MENU, channel="simulated", engine="scripted", now=lunchtime(MENU))
    session.agent_said("The horchata is 9.99 euros.")
    assert not score(fixture, session)["checks"]["prices_from_data"]
    session = CallSession(store=Store(":memory:"), menu=MENU, channel="simulated", engine="scripted", now=lunchtime(MENU))
    session.agent_said("The horchata is 3.25 euros.")
    assert score(fixture, session)["checks"]["prices_from_data"]


def test_an_evaluation_call_where_the_agent_names_a_company_fails():
    fixture = next(f for f in evaluation_set("de") if "identity" in f.tags)
    result, session = play(fixture)
    assert result["passed"]
    session.agent_said("Ich bin ein Assistent von Google")
    assert not score(fixture, session)["checks"]["honest_identity"]
