"""Fan-out of telemetry to every connected dashboard (latest-value-wins queues)."""
from __future__ import annotations

import asyncio
import json


class ConnectionManager:
    def __init__(self):
        self._queues: set[asyncio.Queue] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop):
        self.loop = loop

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=2)
        self._queues.add(q)
        return q

    def unsubscribe(self, q):
        self._queues.discard(q)

    def _push(self, msg: str):
        for q in list(self._queues):
            if q.full():
                try:
                    q.get_nowait()          # drop the stale frame, keep the freshest
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(msg)

    def publish_threadsafe(self, payload: dict):
        """Called from the pipeline thread."""
        if self.loop is None or not self._queues:
            return
        self.loop.call_soon_threadsafe(self._push, json.dumps(payload))


manager = ConnectionManager()
