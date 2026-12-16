"""Safe public error codes; do not expose upstream payloads or secrets."""

from typing import Any


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
        retry_after: int | None = None,
        retry_after_seconds: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = details or {}
        effective_retry = retry_after if retry_after is not None else retry_after_seconds
        # Seconds for the Retry-After header; only set when the wait is actually known.
        self.retry_after = effective_retry
        self.retry_after_seconds = effective_retry

    @property
    def headers(self) -> dict[str, str]:
        return {"Retry-After": str(self.retry_after)} if self.retry_after is not None else {}


class ProviderNotConfigured(ApiError):
    def __init__(self) -> None:
        super().__init__(
            503,
            "PROVIDER_UNAVAILABLE",
            "Nguồn dữ liệu thực chưa được cấu hình; không thể tạo lịch trình live.",
            retryable=False,
        )


class ProviderQuotaExhausted(ApiError):
    """Upstream rate limit (minute 429) or known-exhausted quota (daily 403/429).

    A known-exhausted daily quota is not retryable; a short rate limit is, with Retry-After.
    """

    def __init__(self, *, retryable: bool = True, retry_after: int | None = None) -> None:
        super().__init__(
            503,
            "PROVIDER_QUOTA_EXHAUSTED",
            "Nguồn dữ liệu đã hết hạn mức miễn phí. Vui lòng thử lại sau."
            if retryable
            else "Nguồn dữ liệu đã hết hạn mức miễn phí trong hôm nay.",
            retryable=retryable,
            retry_after=retry_after,
        )


class ProviderUnavailable(ApiError):
    """Configured provider is down, rejected the key, or returned an unusable payload."""

    def __init__(self, *, retryable: bool = True, retry_after: int | None = None) -> None:
        super().__init__(
            503,
            "PROVIDER_UNAVAILABLE",
            "Nguồn dữ liệu tạm thời không phản hồi. Vui lòng thử lại sau."
            if retryable
            else "Nguồn dữ liệu từ chối yêu cầu; cần kiểm tra cấu hình máy chủ.",
            retryable=retryable,
            retry_after=retry_after,
        )


class ProviderTimeout(ApiError):
    def __init__(self) -> None:
        super().__init__(
            504,
            "PROVIDER_TIMEOUT",
            "Nguồn dữ liệu phản hồi quá chậm. Vui lòng thử lại sau.",
            retryable=True,
        )


class RequestDeadlineExceeded(ApiError):
    def __init__(self) -> None:
        super().__init__(
            504,
            "REQUEST_DEADLINE_EXCEEDED",
            "Yêu cầu vượt quá thời gian xử lý cho phép. Vui lòng gửi lại.",
            retryable=True,
        )


class ResourceBudgetExhausted(ApiError):
    """A per-request cap was reached; caps are never raised silently."""

    def __init__(self, resource: str | None = None, limit: int | None = None) -> None:
        details = {"resource": resource, "limit": limit} if resource is not None and limit is not None else {}
        super().__init__(
            503,
            "RESOURCE_BUDGET_EXHAUSTED",
            "Yêu cầu đã dùng hết giới hạn tài nguyên trước khi đủ dữ liệu để lập lịch.",
            retryable=False,
            details=details,
        )


class RequestLimitReached(ApiError):
    """Admission control: too many plans running on this instance."""

    def __init__(self, retry_after: int | None = None, *, retry_after_seconds: int = 5) -> None:
        seconds = retry_after if retry_after is not None else retry_after_seconds
        super().__init__(
            429,
            "REQUEST_LIMIT_REACHED",
            "Máy chủ đang xử lý tối đa số lịch trình cùng lúc. Vui lòng thử lại sau ít giây.",
            retryable=True,
            details={"retry_after_seconds": seconds},
            retry_after=seconds,
        )


class LocationAmbiguous(ApiError):
    def __init__(self, field: str) -> None:
        super().__init__(
            422,
            "LOCATION_AMBIGUOUS",
            "Tên địa điểm chưa đủ rõ. Hãy thêm tỉnh hoặc quận/huyện.",
            details={"field": field},
        )


class LocationNeedsClarification(ApiError):
    """v2 ambiguity error; details match the frontend disambiguation modal."""

    def __init__(self, field: str, query: str, suggestions: list[dict[str, str]]) -> None:
        if suggestions:
            message = (
                f"Địa danh '{query}' có nhiều kết quả phù hợp. "
                "Vui lòng chọn một địa điểm cụ thể để tiếp tục."
            )
        else:
            message = (
                f"Không tìm thấy địa danh '{query}'. "
                "Hãy kiểm tra chính tả hoặc thêm tỉnh/thành phố."
            )
        super().__init__(
            422,
            "LOCATION_AMBIGUOUS",
            message,
            details={"field": field, "ambiguous_query": query, "suggestions": suggestions},
        )


class OutsideVietnam(ApiError):
    def __init__(self, field: str) -> None:
        super().__init__(
            422,
            "OUTSIDE_VIETNAM",
            "Điểm xuất phát và điểm đến phải thuộc Việt Nam.",
            details={"field": field},
        )
