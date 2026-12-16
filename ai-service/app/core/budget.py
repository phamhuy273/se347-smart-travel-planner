"""Per-request resource ledger (api-contract-v1 §6, system-design-v1 §7).

One RequestBudget lives for one plan/search request and is never reset (not even between
repair rounds). Adapters charge it *before* every outbound HTTP attempt, retries included,
so a cap is enforced instead of silently truncating results.
"""

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Literal

from app.core.errors import RequestDeadlineExceeded, RequestLimitReached, ResourceBudgetExhausted

CallKind = Literal["search", "route", "model"]


@dataclass(frozen=True)
class BudgetLimits:
    external_http_calls: int = 32
    # Geocode + POI queries; a subset of external_http_calls (system-design-v1 §7: "6 POI HTTP").
    search_calls: int = 6
    model_calls: int = 5
    total_tokens: int = 16_000
    deadline_seconds: float = 90.0


@dataclass
class RequestBudget:
    limits: BudgetLimits = field(default_factory=BudgetLimits)
    external_http_calls: int = 0
    search_calls: int = 0
    model_calls: int = 0
    total_tokens: int = 0
    started_at: float = field(default_factory=time.monotonic)
    # Request-scoped memo for adapters (resolved coordinates, route pairs). Never shared.
    cache: dict[Any, Any] = field(default_factory=dict)

    def remaining_seconds(self) -> float:
        return self.limits.deadline_seconds - (time.monotonic() - self.started_at)

    def charge_http(self, kind: CallKind) -> None:
        """Count one outbound attempt; raise before the call when a cap would be exceeded."""
        if self.remaining_seconds() <= 0:
            raise RequestDeadlineExceeded()
        if self.external_http_calls >= self.limits.external_http_calls:
            raise ResourceBudgetExhausted("external_http_calls", self.limits.external_http_calls)
        if kind == "search" and self.search_calls >= self.limits.search_calls:
            raise ResourceBudgetExhausted("search_calls", self.limits.search_calls)
        if kind == "model" and self.model_calls >= self.limits.model_calls:
            raise ResourceBudgetExhausted("model_calls", self.limits.model_calls)
        self.external_http_calls += 1
        if kind == "search":
            self.search_calls += 1
        elif kind == "model":
            self.model_calls += 1

    def reserve_tokens(self, tokens: int) -> None:
        if self.total_tokens + tokens > self.limits.total_tokens:
            raise ResourceBudgetExhausted("total_tokens", self.limits.total_tokens)
        self.total_tokens += tokens

    def settle_tokens(self, reserved: int, actual: int) -> None:
        """Replace a reservation with reported usage; failed calls keep the reservation."""
        self.total_tokens += actual - reserved


_current: ContextVar[RequestBudget | None] = ContextVar("se214_request_budget", default=None)


def current_budget() -> RequestBudget:
    """Budget of the active request; a lone call outside any scope gets a throwaway budget."""
    budget = _current.get()
    return budget if budget is not None else RequestBudget()


@contextmanager
def request_scope(budget: RequestBudget | None = None) -> Iterator[RequestBudget]:
    budget = budget or RequestBudget()
    token = _current.set(budget)
    try:
        yield budget
    finally:
        _current.reset(token)


@contextmanager
def ensure_request_scope() -> Iterator[RequestBudget]:
    """Reuse the active RequestBudget if already inside request_scope(), else open a fresh one."""
    active = _current.get()
    if active is not None:
        yield active
        return
    with request_scope() as budget:
        yield budget


class AdmissionLimiter:
    """At most N plans in flight per instance; a full instance answers 429, never queues."""

    def __init__(self, max_concurrent: int = 2, retry_after_seconds: int = 5) -> None:
        self._slots = threading.BoundedSemaphore(max_concurrent)
        self.retry_after_seconds = retry_after_seconds

    @contextmanager
    def admit(self) -> Iterator[None]:
        if not self._slots.acquire(blocking=False):
            raise RequestLimitReached(self.retry_after_seconds)
        try:
            yield
        finally:
            self._slots.release()
