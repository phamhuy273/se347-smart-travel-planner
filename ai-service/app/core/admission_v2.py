"""Instance-level concurrency admission control for /api/v2/plans (SCRUM-26)."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from app.core.errors import RequestLimitReached


class PlanAdmissionController:
    """Enforces max_concurrent_plans=2 per instance without unbounded queuing."""

    def __init__(
        self,
        *,
        max_concurrent_plans: int = 2,
        retry_after_seconds: int = 5,
    ) -> None:
        if max_concurrent_plans < 1:
            raise ValueError("max_concurrent_plans must be at least 1")
        if retry_after_seconds < 1:
            raise ValueError("retry_after_seconds must be at least 1")
        self.max_concurrent_plans = max_concurrent_plans
        self.retry_after_seconds = retry_after_seconds
        self._lock = threading.Lock()
        self._active_count = 0

    @property
    def active_count(self) -> int:
        with self._lock:
            return self._active_count

    @contextmanager
    def acquire_slot(self) -> Iterator[None]:
        """Acquire a concurrency slot or fail immediately with HTTP 429 REQUEST_LIMIT_REACHED."""
        with self._lock:
            if self._active_count >= self.max_concurrent_plans:
                raise RequestLimitReached(retry_after_seconds=self.retry_after_seconds)
            self._active_count += 1
        try:
            yield
        finally:
            with self._lock:
                self._active_count = max(0, self._active_count - 1)

    def admit(self) -> Iterator[None]:
        """Alias compatible with AdmissionLimiter.admit()."""
        return self.acquire_slot()
