"""Shared outbound HTTP for provider adapters: budget, timeout, one retry, safe errors.

Every attempt is charged to the active RequestBudget before it is sent. Upstream failures
become contract errors (api-contract-v1 §7); upstream bodies, URLs and keys never reach the
client or the exception message.
"""

import logging
import math
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

from app.core.budget import CallKind, current_budget
from app.core.errors import (
    ApiError,
    ProviderQuotaExhausted,
    ProviderTimeout,
    ProviderUnavailable,
)

logger = logging.getLogger("se214.providers")

RETRYABLE_STATUS = frozenset({500, 502, 503})
MAX_ATTEMPTS = 2  # contract: at most one retry per call


def parse_retry_after(value: str | None) -> int | None:
    """Seconds from a Retry-After header (delta-seconds or HTTP date); None if unknown."""
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return int(value)
    try:
        moment = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return max(0, math.ceil((moment - datetime.now(UTC)).total_seconds()))


def default_error(provider: str, response: httpx.Response) -> ApiError:
    """Map a non-success upstream response to a contract error."""
    status = response.status_code
    if status == 429:
        return ProviderQuotaExhausted(
            retry_after=parse_retry_after(response.headers.get("Retry-After"))
        )
    if status == 403 and "quota" in response.text.casefold():
        # Daily quota known to be exhausted: retrying today cannot succeed.
        return ProviderQuotaExhausted(retryable=False)
    if status in (401, 403):
        logger.warning("%s rejected credentials (HTTP %s)", provider, status)
        return ProviderUnavailable(retryable=False)
    if status == 504:
        return ProviderTimeout()
    if status >= 500:
        return ProviderUnavailable(
            retry_after=parse_retry_after(response.headers.get("Retry-After"))
        )
    logger.warning("%s returned unexpected HTTP %s", provider, status)
    return ProviderUnavailable(retryable=False)


class ProviderHttp:
    def __init__(
        self,
        provider: str,
        client: httpx.Client,
        *,
        timeout_seconds: float = 10.0,
        classify: Callable[[httpx.Response], ApiError | None] | None = None,
    ) -> None:
        self.provider = provider
        self.client = client
        self.timeout_seconds = timeout_seconds
        # Provider-specific mapping tried before default_error (e.g. Gemini RetryInfo).
        self.classify = classify

    def request(
        self,
        kind: CallKind,
        method: str,
        url: str,
        *,
        accept_status: frozenset[int] = frozenset(),
        **kwargs,
    ) -> httpx.Response:
        """Send with budget/timeout/retry. Returns 2xx responses and any `accept_status`."""
        budget = current_budget()
        for attempt in range(1, MAX_ATTEMPTS + 1):
            budget.charge_http(kind)
            total_timeout = max(0.1, min(self.timeout_seconds, budget.remaining_seconds()))
            timeout = httpx.Timeout(total_timeout, connect=min(5.0, total_timeout))
            try:
                response = self.client.request(method, url, timeout=timeout, **kwargs)
            except httpx.ConnectTimeout:
                # Failed TCP SYN should recover quickly with the remaining single retry.
                logger.warning("%s connect timed out (attempt %s)", self.provider, attempt)
                if attempt < MAX_ATTEMPTS:
                    continue
                raise ProviderTimeout() from None
            except httpx.TimeoutException:
                # No retry on read/pool timeouts: a second full wait would eat the plan deadline.
                logger.warning("%s timed out (attempt %s)", self.provider, attempt)
                raise ProviderTimeout() from None
            except httpx.TransportError:
                logger.warning("%s transport error (attempt %s)", self.provider, attempt)
                if attempt < MAX_ATTEMPTS:
                    continue
                raise ProviderUnavailable() from None
            if response.is_success or response.status_code in accept_status:
                return response
            if response.status_code in RETRYABLE_STATUS and attempt < MAX_ATTEMPTS:
                logger.warning("%s HTTP %s, retrying once", self.provider, response.status_code)
                continue
            error = (self.classify(response) if self.classify else None) or default_error(
                self.provider, response
            )
            raise error from None
        raise ProviderUnavailable()  # pragma: no cover - loop always returns or raises


def json_body(response: httpx.Response) -> dict | list:
    try:
        return response.json()
    except ValueError:
        raise ProviderUnavailable(retryable=False) from None
