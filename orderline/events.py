"""In-process publish/subscribe for the dashboard's live updates (server-sent events)."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator


class EventBus:
    def __init__(self, maxsize: int = 500):
        self._subscribers: set[asyncio.Queue] = set()
        self._maxsize = maxsize
        self._loop: asyncio.AbstractEventLoop | None = None

    def publish(self, kind: str, **data) -> None:
        """Safe to call from the event loop or from another thread; slow subscribers drop old events, never block."""
        message = {"kind": kind, **data}
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if self._loop is not None and loop is not self._loop:
            self._loop.call_soon_threadsafe(self._deliver, message)
        else:
            self._deliver(message)

    def _deliver(self, message: dict) -> None:
        for queue in list(self._subscribers):
            if queue.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            queue.put_nowait(message)

    def open(self) -> asyncio.Queue:
        """A queue that receives every event from now on; close it with close(). Waiting on queue.get() with a
        timeout is safe, unlike an async generator, which a cancelled anext() would end."""
        self._loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue(self._maxsize)
        self._subscribers.add(queue)
        return queue

    def close(self, queue: asyncio.Queue) -> None:
        self._subscribers.discard(queue)

    async def subscribe(self) -> AsyncIterator[dict]:
        queue = self.open()
        try:
            while True:
                yield await queue.get()
        finally:
            self.close(queue)

    @staticmethod
    def sse(message: dict) -> str:
        return f"event: {message['kind']}\ndata: {json.dumps(message, ensure_ascii=False, default=str)}\n\n"
