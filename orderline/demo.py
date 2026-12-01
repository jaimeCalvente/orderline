"""Demo mode: a simulated lunch service so the board has something to show without a phone line.

The past two hours are replayed instantly on a simulated clock; then up to three calls at a time are replayed in real
time, so the board moves. Every row written here is marked demo=1 and the pages say so. The calls themselves go through
the real cart, tools and store; only the caller's words, the agent's choices and the reply timings are scripted.
"""

from __future__ import annotations

import asyncio
import contextlib
import random
from datetime import datetime, timedelta

from .engines.scripted import SyntheticLatency, replay
from .fixtures import load_fixtures
from .session import CallSession

NAMES = {
    "de": ["Lena", "Jonas", "Anna", "Felix", "Sophie", "Lukas", "Marie", "Mehmet", "Paul", "Emma", "Leon", "Hannah",
           "Ayşe", "Tobias", "Clara", "Niklas"],
    "en": ["Jen", "Rob", "Sam", "Priya", "Tom", "Grace", "Chris", "Marcus", "Kev", "Mia"],
    "es": ["Marisol", "Ana", "Lucía", "Diego", "Carmen", "José", "Luis", "Rosa", "Valeria", "Sofía"],
}


class SimClock:
    """A clock that only moves when told to, for replaying the past service instantly."""

    def __init__(self, start: datetime):
        self.at = start
        self.t = 0.0

    def advance(self, seconds: float) -> None:
        self.at += timedelta(seconds=seconds)
        self.t += seconds

    def monotonic(self) -> float:
        return self.t

    def now(self) -> datetime:
        return self.at


# A Berlin taquería hears mostly German, then English, then Spanish.
WEIGHTS = {"de": 3, "en": 1, "es": 1}


def _caller(rng: random.Random, language: str) -> tuple[str, str]:
    """A name that fits the caller's language and a Berlin number from the range reserved for fiction (030 23125)."""
    name = rng.choice(NAMES.get(language, NAMES["en"]))
    return name, f"+493023125{rng.randint(100, 999)}"


async def seed_service(store, menu, events, *, now: datetime, minutes: int = 125, seed: int = 7) -> int:
    """Replay the last `minutes` of a lunch service. Returns the number of calls."""
    fixtures = load_fixtures()
    rng = random.Random(seed)
    latency = SyntheticLatency(seed)
    start = now - timedelta(minutes=minutes)
    at = start + timedelta(minutes=2)
    count = 0
    while at < now - timedelta(minutes=4):
        fixture = rng.choices(fixtures, weights=[WEIGHTS.get(f.language, 1) for f in fixtures])[0]
        name, phone = _caller(rng, fixture.language)
        clock = SimClock(at)
        rush = 2.718 ** (-(((at - start).total_seconds() / 60 - minutes * 0.62) / 30) ** 2)
        session = CallSession(store=store, menu=menu, events=events, channel="simulated", engine="scripted",
                              phone=phone, demo=True, clock=clock.monotonic, now=clock.now)
        await replay(session, fixture, customer_name=name, latency=latency, busy=lambda r=rush: r, pace=0,
                     advance=clock.advance)
        count += 1
        at += timedelta(minutes=rng.expovariate(0.2 + 0.75 * rush))
    age_orders(store, now)
    return count


def age_orders(store, now: datetime) -> None:
    """Move demo orders along the kitchen: preparing, ready after 15 minutes, picked up after 25."""
    for order in store.orders(limit=500):
        if not order["demo"] or order["state"] == "picked_up":
            continue
        age = (now - datetime.fromisoformat(order["created_at"])).total_seconds() / 60
        state = "picked_up" if age >= 25 else "ready" if age >= 15 else "preparing"
        if state != order["state"]:
            store.set_order_state(order["number"], state)


class LiveDemo:
    """Keeps up to three simulated calls on the line, in real time."""

    def __init__(self, store, menu, events, live: dict, *, now, max_calls: int = 3, seed: int = 11):
        self.store, self.menu, self.events, self.live, self.now = store, menu, events, live, now
        self.max_calls = max_calls
        self.rng = random.Random(seed)
        self.latency = SyntheticLatency(seed)
        self.fixtures = load_fixtures()
        self.tasks: set[asyncio.Task] = set()
        self.runner: asyncio.Task | None = None

    def start(self) -> None:
        self.runner = asyncio.create_task(self._run())

    async def stop(self) -> None:
        for task in [self.runner, *self.tasks]:
            if task:
                task.cancel()
        for task in [self.runner, *self.tasks]:
            if task:
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    async def _run(self) -> None:
        # Start with calls at different stages, then keep the line busy.
        for delay in (0, 9, 18):
            await asyncio.sleep(delay and 3)
            self._start_call()
        while True:
            await asyncio.sleep(self.rng.uniform(5, 14))
            age_orders(self.store, self.now())
            if sum(1 for s in self.live.values() if s.demo) < self.max_calls:
                self._start_call()

    def _start_call(self) -> None:
        playing = {getattr(s, "fixture_id", None) for s in self.live.values()}
        choices = [f for f in self.fixtures if f.id not in playing] or self.fixtures
        fixture = self.rng.choices(choices, weights=[WEIGHTS.get(f.language, 1) for f in choices])[0]
        name, phone = _caller(self.rng, fixture.language)
        session = CallSession(store=self.store, menu=self.menu, events=self.events, channel="simulated",
                              engine="scripted", phone=phone, demo=True, now=self.now)
        session.fixture_id = fixture.id
        self.live[session.id] = session
        busy =lambda: max(0.0, (len(self.live) - 1) / 2)  # noqa: E731

        async def run() -> None:
            try:
                await replay(session, fixture, customer_name=name, latency=self.latency, busy=busy)
                await asyncio.sleep(4)
            finally:
                self.live.pop(session.id, None)
                if not session.ended:
                    session.end()

        task = asyncio.create_task(run())
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
