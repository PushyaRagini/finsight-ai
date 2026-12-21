"""Pick the LLM provider from settings."""

from __future__ import annotations

from finsight.config import LLMProvider as ProviderName
from finsight.config import Settings
from finsight.llm.anthropic_provider import AnthropicProvider
from finsight.llm.base import LLMProvider
from finsight.llm.demo_provider import DemoProvider
from finsight.llm.openai_compatible import OpenAICompatibleProvider


def build_llm(settings: Settings) -> LLMProvider:
    if settings.llm_provider is ProviderName.ANTHROPIC:
        return AnthropicProvider(
            api_key=settings.anthropic_api_key.get_secret_value()
            if settings.anthropic_api_key
            else None,
            model=settings.anthropic_model,
            effort=settings.anthropic_effort,
            max_tokens=settings.llm_max_tokens,
            use_fallbacks=settings.anthropic_fallbacks,
            max_retries=settings.http_max_retries,
        )
    if settings.llm_provider is ProviderName.OPENAI_COMPATIBLE:
        if not (
            settings.openai_compatible_api_key
            and settings.openai_compatible_base_url
            and settings.openai_compatible_model
        ):
            raise ValueError("openai_compatible provider needs API key, base URL and model")
        return OpenAICompatibleProvider(
            base_url=settings.openai_compatible_base_url,
            api_key=settings.openai_compatible_api_key.get_secret_value(),
            model=settings.openai_compatible_model,
        )
    return DemoProvider(
        inject_error_on_first_draft=settings.demo_mode and settings.demo_show_revision
    )
