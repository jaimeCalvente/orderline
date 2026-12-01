"""The scripted engine: replays a fixture's agent actions through a real CallSession.

No model and no audio: the agent's tool calls come from the fixture. It exercises the cart rules, the store, the live
board and the call screen exactly as a real engine would, and powers the demo. Reply timings in demo mode come from
SyntheticLatency and are stored with demo=1, so they are never mistaken for measurements.
"""

from __future__ import annotations

import asyncio
import math
import random
from collections.abc import Awaitable, Callable

from ..fixtures import Fixture
from ..session import CallSession


class SyntheticLatency:
    """Plausible reply timings for the demo only: log-normal around a 560 ms median, slower when the GPU is busy."""

    def __init__(self, seed: int = 1043):
        self.rng = random.Random(seed)

    def sample(self, busy: float = 0.0, tool: bool = False, long_reply: bool = False) -> dict:
        rng = self.rng
        transcribe = rng.lognormvariate(math.log(135), 0.18)
        model = rng.lognormvariate(math.log(250), 0.25) * (1 + 0.35 * busy)
        tool_ms = rng.uniform(4, 14) if tool else 0.0
        audio = rng.lognormvariate(math.log(165), 0.2) * (1.6 if long_reply else 1.0)
        return {"transcribe_ms": round(transcribe), "model_ms": round(model), "tool_ms": round(tool_ms, 1),
                "audio_ms": round(audio), "total_ms": round(transcribe + model + tool_ms + audio)}


def _say_from(results: list[dict]) -> str | None:
    for result in reversed(results):
        if "say" in result:
            return result["say"]
    return None


async def replay(session: CallSession, fixture: Fixture, *, customer_name: str | None = None,
                 latency: SyntheticLatency | None = None, busy: Callable[[], float] = lambda: 0.0,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep, pace: float = 1.0,
                 advance: Callable[[float], None] | None = None) -> CallSession:
    """Play the call turn by turn. `sleep` waits in real time (live demo); `advance` moves a simulated clock instead."""

    async def wait(seconds: float) -> None:
        if advance:
            advance(seconds)
        if pace:
            await sleep(seconds * pace)

    rng = random.Random(fixture.id + (customer_name or ""))
    # When the demo gives the caller another name, the caller says that name too.
    scripted_name = next((args.get("customer_name") for turn in fixture.turns
                          for tool, args in (turn.get("agent") or {}).get("tools", []) if tool == "confirm_order"), None)

    def as_caller(text: str) -> str:
        return text.replace(scripted_name, customer_name) if scripted_name and customer_name else text

    session.agent_said(session.greeting())
    await wait(4.5)
    for index, turn in enumerate(fixture.turns):
        words = len(turn["caller"].split())
        await wait(1.2 + words * 0.32)
        # Speech recognition tells the session which language the caller answered the greeting in.
        session.caller_said(as_caller(turn["caller"]), turn.get("language") or (fixture.language if index == 0 else None))
        agent = turn.get("agent") or {}
        results = []
        for name, arguments in agent.get("tools", []):
            arguments = dict(arguments)
            if name == "confirm_order" and customer_name:
                arguments["customer_name"] = customer_name
            results.append(session.run_tool(name, arguments))
        say = agent.get("say") or _say_from(results)
        if latency:
            timing = latency.sample(busy(), tool=bool(agent.get("tools")), long_reply=bool(say and len(say) > 110))
            await wait(timing["total_ms"] / 1000)
            session.record_reply(**timing)
        if not say:
            continue
        turn_id = session.agent_said(say)
        cut = agent.get("cut_after")
        if cut and cut in say:
            spoken = say[: say.index(cut) + len(cut)]
            await wait(len(spoken.split()) * 0.3)
            session.agent_interrupted(turn_id, silence_ms=round(rng.uniform(140, 210)), spoken_text=spoken)
        else:
            await wait(len(say.split()) * 0.33)
    await wait(1.5)
    session.end()
    return session
