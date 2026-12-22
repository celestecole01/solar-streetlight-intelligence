"""Server-Sent Events hub. Bounded per-subscriber queues (drop-oldest) so a slow browser can never
block ingestion. publish() is safe to call from worker threads once bind_loop() has been called."""
import asyncio
import json
from dataclasses import dataclass, field


def format_sse(event: str, data: dict, event_id: int | None = None) -> str:
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, separators=(',', ':'), default=str)}\n\n"


@dataclass(eq=False)
class Subscriber:
    queue: asyncio.Queue
    data_source: str | None = None
    dropped: int = 0


@dataclass
class EventHub:
    maxsize: int = 200
    _subs: set = field(default_factory=set)
    _loop: asyncio.AbstractEventLoop | None = None
    _next_id: int = 0

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self, data_source: str | None = None) -> Subscriber:
        sub = Subscriber(asyncio.Queue(maxsize=self.maxsize), data_source)
        self._subs.add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        self._subs.discard(sub)

    @property
    def subscriber_count(self) -> int:
        return len(self._subs)

    def publish(self, event: str, data: dict, data_source: str | None = None) -> None:
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if self._loop is not None and running is not self._loop:
            self._loop.call_soon_threadsafe(self._deliver, event, data, data_source)
        else:
            self._deliver(event, data, data_source)

    def _deliver(self, event: str, data: dict, data_source: str | None) -> None:
        self._next_id += 1
        msg = format_sse(event, data, self._next_id)
        for s in list(self._subs):
            if s.data_source and data_source and s.data_source != data_source:
                continue
            if s.queue.full():
                try:
                    s.queue.get_nowait()
                    s.dropped += 1
                except asyncio.QueueEmpty:
                    pass
            s.queue.put_nowait(msg)
