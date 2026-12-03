"""In-memory session thread store and sliding window rate limiter.

Keeps `session_id -> thread_id` mappings and tracks per-session request counts in memory.
Thread-safe for concurrent async and threadpool execution.
"""

from __future__ import annotations

import math
import threading
import time


class SessionStore:
    """Thread-safe in-memory store for session thread IDs and rate limiting."""

    def __init__(self, clock: callable = time.time) -> None:
        self._clock = clock
        self._threads: dict[str, str] = {}
        self._requests: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def get_thread_id(self, session_id: str) -> str | None:
        """Get the stored Orchestrate thread ID for a session, if any."""
        with self._lock:
            return self._threads.get(session_id)

    def set_thread_id(self, session_id: str, thread_id: str) -> None:
        """Store the Orchestrate thread ID for a session."""
        with self._lock:
            self._threads[session_id] = thread_id

    def reset(self, session_id: str) -> None:
        """Clear the stored thread ID for a session (starts a new conversation)."""
        with self._lock:
            self._threads.pop(session_id, None)

    def check_rate_limit(
        self,
        session_id: str,
        max_requests: int,
        window_seconds: int,
        now: float | None = None,
    ) -> tuple[bool, int]:
        """Check if a session is within rate limit.

        Returns `(True, 0)` if allowed, or `(False, retry_after_seconds)` if rate limit exceeded.
        """
        current_time = self._clock() if now is None else now
        cutoff = current_time - window_seconds

        with self._lock:
            timestamps = self._requests.setdefault(session_id, [])
            # Drop timestamps older than the sliding window
            timestamps = [t for t in timestamps if t > cutoff]
            self._requests[session_id] = timestamps

            if len(timestamps) >= max_requests:
                oldest = timestamps[0]
                retry_after = max(1, math.ceil(window_seconds - (current_time - oldest)))
                return False, int(retry_after)

            timestamps.append(current_time)
            return True, 0

    def clear(self) -> None:
        """Clear all sessions (useful for tests)."""
        with self._lock:
            self._threads.clear()
            self._requests.clear()
