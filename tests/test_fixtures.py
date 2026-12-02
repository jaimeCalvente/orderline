import asyncio

import pytest

from orderline.engines.scripted import SyntheticLatency, replay
from orderline.evaluate import lunchtime
from orderline.fixtures import load_fixtures, score
from orderline.menu import load_menu
from orderline.session import CallSession
from orderline.store import Store

MENU = load_menu()
FIXTURES = load_fixtures()


def test_there_are_enough_varied_calls():
    assert len(FIXTURES) >= 14
    outcomes = {f.expect.get("outcome", "ordered") for f in FIXTURES}
    assert outcomes == {"ordered", "staff", "abandoned"}
    assert {f.language for f in FIXTURES} == {"de", "en", "es"}


@pytest.mark.parametrize("fixture", FIXTURES, ids=[f.id for f in FIXTURES])
def test_the_scripted_agent_produces_the_expected_cart(fixture):
    store = Store(":memory:")
    session = CallSession(store=store, menu=MENU, channel="simulated", engine="scripted", phone=fixture.phone,
                          now=lunchtime(MENU, fixture))
    asyncio.run(replay(session, fixture, latency=SyntheticLatency(), pace=0))
    result = score(fixture, session)
    assert result["passed"], result
    if fixture.expect.get("outcome") == "ordered":
        assert len(store.timeline(session.id)["replies"]) == len(fixture.turns)
