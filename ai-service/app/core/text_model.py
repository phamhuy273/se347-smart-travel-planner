"""TextModel port (system-design-v1 §2). Optional: callers degrade to template text with a
MODEL_UNAVAILABLE warning when it is disabled or failing (api-contract-v1 §7)."""

from dataclasses import dataclass
from typing import Protocol

from app.core.errors import ProviderNotConfigured


@dataclass(frozen=True)
class ModelResult:
    text: str
    input_tokens: int
    output_tokens: int


class TextModel(Protocol):
    name: str

    def generate(
        self,
        prompt: str,
        *,
        max_output_tokens: int,
        temperature: float | None = None,
        top_p: float | None = None,
    ) -> ModelResult: ...


class DisabledTextModel:
    name = "disabled"

    def generate(
        self,
        prompt: str,
        *,
        max_output_tokens: int,
        temperature: float | None = None,
        top_p: float | None = None,
    ) -> ModelResult:
        del prompt, max_output_tokens, temperature, top_p
        raise ProviderNotConfigured()
