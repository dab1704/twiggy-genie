"""A very small in-memory rate limiter: at most `limit` calls per `window` seconds for each key."""
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, limit: int, window_seconds: int):
        self.limit = limit
        self.window = window_seconds
        self.calls: dict[str, deque] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        recent = self.calls[key]
        while recent and now - recent[0] > self.window:  # forget calls outside the window
            recent.popleft()
        if len(recent) >= self.limit:
            return False
        recent.append(now)
        return True
