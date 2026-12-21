"""Claude via the official Anthropic Python SDK.

* Structured output: ``client.beta.messages.parse(..., output_format=Model)`` sends the
  Pydantic model's JSON schema and returns a validated ``parsed_output``.
* Adaptive thinking with an explicit effort level (Claude Opus 5.5 defaults to ``medium``,
  so we set it).
* Server-side fallbacks (beta ``server-side-fallback-2026-07-01``, ``fallbacks="default"``):
  if the model declines for policy reasons, Anthropic re-runs the request on its recommended
  fallback model inside the same call. Disable with ``FINSIGHT_ANTHROPIC_FALLBACKS=false``.
* ``stop_reason`` is checked before reading the output (refusals and truncation).
* The SDK already retries rate limits, overloads and network errors (``max_retries``).
"""

from __future__ import annotations

from typing import Any

import anthropic
from pydantic import BaseModel

from finsight.llm.base import LLMError, T
from finsight.logging_config import get_logger

log = get_logger("llm.anthropic")

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str,
        effort: str = "high",
        max_tokens: int = 16000,
        use_fallbacks: bool = True,
        max_retries: int = 3,
        client: Any | None = None,
    ) -> None:
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.use_fallbacks = use_fallbacks
        self._client = client or anthropic.AsyncAnthropic(api_key=api_key, max_retries=max_retries)

    async def generate(
        self, *, purpose: str, system: str, prompt: str, schema: type[T], context: BaseModel
    ) -> T:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
            "output_format": schema,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": self.effort},
        }
        if self.use_fallbacks:
            kwargs["betas"] = [FALLBACK_BETA]
            kwargs["fallbacks"] = "default"
        try:
            response = await self._client.beta.messages.parse(**kwargs)
        except anthropic.AuthenticationError as exc:
            raise LLMError("Anthropic authentication failed: check ANTHROPIC_API_KEY") from exc
        except anthropic.BadRequestError as exc:
            raise LLMError(f"Anthropic rejected the request: {exc.message}") from exc
        except anthropic.RateLimitError as exc:
            raise LLMError("Anthropic rate limit still exceeded after retries") from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Anthropic API error {exc.status_code}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("could not reach the Anthropic API") from exc

        usage = getattr(response, "usage", None)
        log.info(
            "%s: model=%s stop=%s in=%s out=%s",
            purpose,
            getattr(response, "model", "?"),
            response.stop_reason,
            getattr(usage, "input_tokens", "?"),
            getattr(usage, "output_tokens", "?"),
        )
        if response.stop_reason == "refusal":
            category = getattr(getattr(response, "stop_details", None), "category", None)
            raise LLMError(f"model declined the {purpose} request (category: {category})")
        if response.stop_reason == "max_tokens":
            raise LLMError(f"{purpose} output was cut off at max_tokens={self.max_tokens}")
        parsed = getattr(response, "parsed_output", None)
        if parsed is None:
            raise LLMError(f"{purpose} returned no structured output")
        if not isinstance(parsed, schema):
            parsed = schema.model_validate(parsed)
        return parsed
