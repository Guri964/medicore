"""
Small thread-safe in-memory sliding-window rate limiter.

Used for public authentication endpoints (per client IP and per login
identifier). It needs no extra dependency and is sufficient for the
single-process deployment this project uses (``python app.py``). If the app
is ever run with several worker processes, replace it with a shared store
(e.g. Redis / Flask-Limiter) - see CHANGES.md.
"""
import math
import threading
import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    def __init__(self, clock=time.monotonic):
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()
        self._clock = clock

    def hit(self, key, limit, window_seconds):
        """
        Record an attempt for *key*. Returns ``(allowed, retry_after_seconds)``.
        Rejected attempts are not recorded (so waiting always helps).
        """
        now = self._clock()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] >= window_seconds:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, math.ceil(window_seconds - (now - q[0])))
                return False, retry_after
            q.append(now)
            if len(self._hits) > 50000:  # bound memory under abuse
                self._prune(now, window_seconds)
            return True, 0

    def check_many(self, rules):
        """
        Check several ``(key, limit, window)`` rules atomically-enough: if any
        rule rejects, nothing is recorded for the remaining rules.
        Returns ``(allowed, retry_after)``.
        """
        now = self._clock()
        with self._lock:
            worst = 0
            for key, limit, window in rules:
                q = self._hits[key]
                while q and now - q[0] >= window:
                    q.popleft()
                if len(q) >= limit:
                    worst = max(worst, max(1, math.ceil(window - (now - q[0]))))
            if worst:
                return False, worst
            for key, _limit, _window in rules:
                self._hits[key].append(now)
            return True, 0

    def _prune(self, now, window_seconds):
        for key in [k for k, q in self._hits.items() if not q or now - q[-1] >= window_seconds]:
            del self._hits[key]

    def reset(self):
        with self._lock:
            self._hits.clear()
