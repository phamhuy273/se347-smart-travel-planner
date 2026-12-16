"""Environment configuration with a fail-closed fixture boundary."""

import os
from dataclasses import dataclass, field
from typing import Literal

DEFAULT_RUNTIME_GEMINI_MODEL = "gemini-3.5-flash-lite"


@dataclass(frozen=True)
class Settings:
    environment: Literal["production", "development", "test"] = "production"
    data_mode: Literal["live", "fixture"] = "live"
    allowed_origins: tuple[str, ...] = ()
    # Provider secrets come from the environment only; repr=False keeps them out of logs.
    ors_api_key: str | None = field(default=None, repr=False)
    ors_base_url: str = "https://api.heigit.org"
    gemini_api_key: str | None = field(default=None, repr=False)
    gemini_model: str = DEFAULT_RUNTIME_GEMINI_MODEL
    enable_preference_interpreter: bool = False
    scooter_url: str | None = None
    enable_trip_matrix: bool = False
    provider_timeout_seconds: float = 35.0

    def __post_init__(self) -> None:
        if self.environment not in ("production", "development", "test"):
            raise ValueError("SE214_ENV must be production, development, or test")
        if self.data_mode not in ("live", "fixture"):
            raise ValueError("SE214_DATA_MODE must be live or fixture")
        if self.environment == "production" and self.data_mode == "fixture":
            raise ValueError("Fixture data is forbidden in production")
        if not 0 < self.provider_timeout_seconds <= 60:
            raise ValueError("SE214_PROVIDER_TIMEOUT_SECONDS must be in (0, 60]")

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            environment=os.getenv("SE214_ENV", "production"),
            data_mode=os.getenv("SE214_DATA_MODE", "live"),
            allowed_origins=tuple(
                origin.strip()
                for origin in os.getenv("SE214_ALLOWED_ORIGINS", "").split(",")
                if origin.strip()
            ),
            ors_api_key=os.getenv("SE214_ORS_API_KEY") or None,
            ors_base_url=os.getenv("SE214_ORS_BASE_URL") or "https://api.heigit.org",
            gemini_api_key=os.getenv("SE214_GEMINI_API_KEY") or None,
            gemini_model=os.getenv("SE214_GEMINI_MODEL") or DEFAULT_RUNTIME_GEMINI_MODEL,
            enable_preference_interpreter=os.getenv("SE214_PREFERENCE_INTERPRETER") == "1",
            scooter_url=os.getenv("SE214_SCOOTER_URL") or None,
            enable_trip_matrix=os.getenv("SE214_TRIP_MATRIX") == "1",
            provider_timeout_seconds=float(os.getenv("SE214_PROVIDER_TIMEOUT_SECONDS") or 35),
        )
