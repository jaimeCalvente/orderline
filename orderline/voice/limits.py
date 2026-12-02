"""The in-call watchdog: enforces the call's length and idle limits (the rules live in CallSession.tick).

Kept free of Pipecat imports so it can be tested with a fake clock; the pipeline passes in how to speak and hang up.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from ..session import CallSession


async def watch(session: CallSession, *, say: Callable[[str], Awaitable[None]],
                hang_up: Callable[[], Awaitable[None]],
                transfer: Callable[[str | None], Awaitable[bool]] | None = None, interval: float = 1.0,
                sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
    """Until the call ends: say the idle prompt once, and say goodbye and hang up when a limit is reached."""
    while not session.ended:
        action = session.tick()
        if action:
            kind, words = action
            if kind == "transfer":
                # To the restaurant's phone; if that can't be done, a callback is promised and the call ends.
                if transfer and await transfer(words or None):
                    return
                await say(session.callback_words())
                await hang_up()
                return
            await say(words)
            if kind == "hangup":
                await hang_up()
                return
        await sleep(interval)
