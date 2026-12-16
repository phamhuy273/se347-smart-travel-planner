"""Gemini API (Free tier, no billing) adapter for the TextModel port.

REST `models/{model}:generateContent` with the key in the `x-goog-api-key` header. Each
attempt is a model call and an HTTP call; tokens are reserved conservatively before the call
(UTF-8 bytes of the prompt + max output) and settled to the reported usage afterwards.
"""

import json

import httpx

from app.adapters.http import ProviderHttp, json_body
from app.core.budget import current_budget
from app.core.errors import ApiError, ProviderQuotaExhausted, ProviderUnavailable
from app.core.text_model import ModelResult

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODEL = "gemini-2.5-flash"


def _seconds(delay: str) -> int | None:
    # google.rpc.RetryInfo.retryDelay is a Duration string like "17s" or "0.5s".
    if not delay.endswith("s"):
        return None
    try:
        return max(1, round(float(delay[:-1])))
    except ValueError:
        return None


def classify_gemini_error(response: httpx.Response) -> ApiError | None:
    """Gemini signals both minute and daily quota with 429 RESOURCE_EXHAUSTED."""
    try:
        error = response.json().get("error", {})
    except (ValueError, AttributeError):
        return None
    details = error.get("details") or []
    if response.status_code == 429:
        retry_after = None
        daily = False
        for detail in details:
            kind = detail.get("@type", "")
            if kind.endswith("RetryInfo"):
                retry_after = _seconds(str(detail.get("retryDelay", "")))
            if kind.endswith("QuotaFailure"):
                ids = " ".join(v.get("quotaId", "") for v in detail.get("violations", []))
                daily = "PerDay" in ids
        return ProviderQuotaExhausted(
            retryable=not daily, retry_after=None if daily else retry_after
        )
    if response.status_code == 400 and any(
        d.get("reason") == "API_KEY_INVALID" for d in details if isinstance(d, dict)
    ):
        return ProviderUnavailable(retryable=False)
    return None


class GeminiTextModel:
    def __init__(
        self,
        http: ProviderHttp,
        *,
        model: str = DEFAULT_MODEL,
        base_url: str = DEFAULT_BASE_URL,
    ) -> None:
        self.http = http
        # Gemini reports minute and daily quota as the same 429; read its RetryInfo/QuotaFailure.
        self.http.classify = self.http.classify or classify_gemini_error
        self.name = model
        self.base_url = base_url.rstrip("/")

    def generate(
        self,
        prompt: str,
        *,
        max_output_tokens: int,
        temperature: float | None = None,
        top_p: float | None = None,
        json_schema: dict | None = None,
    ) -> ModelResult:
        budget = current_budget()
        reserved = len(prompt.encode("utf-8")) + max_output_tokens
        if json_schema:
            reserved += len(json.dumps(json_schema).encode())
        budget.reserve_tokens(reserved)
        generation_config: dict = {"maxOutputTokens": max_output_tokens}
        if json_schema:
            generation_config.update(responseMimeType="application/json", responseJsonSchema=json_schema)
        if temperature is not None:
            generation_config["temperature"] = temperature
        if top_p is not None:
            generation_config["topP"] = top_p
        response = self.http.request(
            "model",
            "POST",
            f"{self.base_url}/models/{self.name}:generateContent",
            json={
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": generation_config,
            },
        )
        body = json_body(response)
        usage = body.get("usageMetadata") or {}
        input_tokens = int(usage.get("promptTokenCount", 0))
        output_tokens = int(usage.get("candidatesTokenCount", 0)) + int(
            usage.get("thoughtsTokenCount", 0)
        )
        if usage:
            budget.settle_tokens(reserved, input_tokens + output_tokens)
        candidates = body.get("candidates") or []
        parts = (candidates[0].get("content") or {}).get("parts", []) if candidates else []
        text = "".join(part.get("text", "") for part in parts).strip()
        if not text:
            # Blocked/empty generation: the caller falls back to template text.
            raise ProviderUnavailable(retryable=False)
        return ModelResult(text=text, input_tokens=input_tokens, output_tokens=output_tokens)
