"""A very small in-memory rate limiter: at most `limit` calls per `window` seconds for each key."""
import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, limit: int, window_seconds: int):
        self.limit = limit
        self.window = window_seconds
        self.calls: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()  # requests run on several threads

    def allow(self, *keys: str) -> bool:
        """Count one call for every key, unless one of them is already full (then count nothing)."""
        with self.lock:
            now = time.monotonic()
            for key in keys:
                recent = self.calls[key]
                while recent and now - recent[0] > self.window:  # forget calls outside the window
                    recent.popleft()
                if len(recent) >= self.limit:
                    return False
            for key in keys:
                self.calls[key].append(now)
            return True

    def forget(self, *keys: str) -> None:
        """Take back the latest call, for example a login that turned out to be correct."""
        with self.lock:
            for key in keys:
                if self.calls[key]:
                    self.calls[key].pop()
