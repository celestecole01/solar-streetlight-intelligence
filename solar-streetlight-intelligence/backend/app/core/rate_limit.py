import time
from collections import deque


class SlidingWindowLimiter:
    """In-memory per-key sliding window. Single-process only (matches the local-first design)."""

    def __init__(self, limit: int, window_sec: float = 60.0, clock=time.monotonic):
        self.limit, self.window, self._clock = limit, window_sec, clock
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str) -> bool:
        now = self._clock()
        q = self._hits.setdefault(key, deque())
        while q and now - q[0] >= self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True

    def retry_after(self, key: str) -> float:
        q = self._hits.get(key)
        return max(0.0, self.window - (self._clock() - q[0])) if q else 0.0

    def prune(self) -> None:
        now = self._clock()
        for k in [k for k, q in self._hits.items() if not q or now - q[-1] >= self.window]:
            del self._hits[k]
