"""In-process request limits. The API runs as one process, so a counter in memory is enough; a
restart clears it."""

import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import status

from app.core.errors import AppError

MAX_KEYS = 10_000


class RateLimited(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "rate_limited"


class SlidingWindow:
    """At most `limit` events per key within `window` seconds. Thread-safe: sync routes run in a
    thread pool."""

    def __init__(
        self, limit: int, window: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.limit = limit
        self.window = window
        self._clock = clock
        self._events: defaultdict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _count(self, key: str) -> int:
        """Recent events of `key`, after dropping old ones (and the key once it has none)."""
        events = self._events.get(key)
        if events is None:
            return 0
        now = self._clock()
        while events and now - events[0] >= self.window:
            events.popleft()
        if not events:
            del self._events[key]
        return len(events)

    def full(self, key: str) -> bool:
        with self._lock:
            return self._count(key) >= self.limit

    def _add(self, key: str) -> None:
        if len(self._events) >= MAX_KEYS:  # e.g. failed logins for made-up usernames
            for old in list(self._events):
                self._count(old)
        self._events[key].append(self._clock())

    def add(self, key: str) -> None:
        with self._lock:
            self._count(key)
            self._add(key)

    def clear(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def hit(self, key: str) -> bool:
        """Count an event; False when the limit was already reached (the event is not counted)."""
        with self._lock:
            if self._count(key) >= self.limit:
                return False
            self._add(key)
            return True
