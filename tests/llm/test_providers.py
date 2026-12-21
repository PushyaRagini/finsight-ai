"""LLM providers. The Anthropic client is replaced by a fake: no network, no API key."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from finsight.config import LLMProvider as ProviderName
from finsight.config import Settings
from finsight.llm import LLMError, build_llm
from finsight.llm.anthropic_provider import FALLBACK_BETA, AnthropicProvider
from finsight.llm.demo_provider import DemoProvider
from finsight.llm.openai_compatible import OpenAICompatibleProvider


class Answer(BaseModel):
    answer: str


class Ctx(BaseModel):
    pass


class FakeMessages:
    def __init__(self, response: Any) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    async def parse(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return self.response


def _fake_client(response: Any) -> Any:
    return SimpleNamespace(beta=SimpleNamespace(messages=FakeMessages(response)))


def _response(stop_reason: str = "end_turn", parsed: Any = None, **extra: Any) -> Any:
    return SimpleNamespace(
        stop_reason=stop_reason,
        parsed_output=parsed,
        model="claude-opus-5-5",
        usage=SimpleNamespace(input_tokens=10, output_tokens=5),
        **extra,
    )


async def _ask(provider: Any) -> Answer:
    result: Answer = await provider.generate(
        purpose="test", system="sys", prompt="hi", schema=Answer, context=Ctx()
    )
    return result


async def test_anthropic_request_shape_and_parsed_output() -> None:
    client = _fake_client(_response(parsed=Answer(answer="ok")))
    provider = AnthropicProvider(
        api_key=None, model="claude-opus-5-5", effort="high", client=client
    )
    assert (await _ask(provider)).answer == "ok"
    [call] = client.beta.messages.calls
    assert call["model"] == "claude-opus-5-5"
    assert call["output_format"] is Answer
    assert call["thinking"] == {"type": "adaptive"}
    assert call["output_config"] == {"effort": "high"}
    assert call["betas"] == [FALLBACK_BETA] and call["fallbacks"] == "default"
    assert call["system"] == "sys"


async def test_anthropic_fallbacks_can_be_disabled() -> None:
    client = _fake_client(_response(parsed={"answer": "dict is validated"}))
    provider = AnthropicProvider(api_key=None, model="m", use_fallbacks=False, client=client)
    assert (await _ask(provider)).answer == "dict is validated"
    assert "fallbacks" not in client.beta.messages.calls[0]


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (_response("refusal", stop_details=SimpleNamespace(category="cyber")), "declined"),
        (_response("max_tokens"), "cut off"),
        (_response("end_turn", parsed=None), "no structured output"),
    ],
)
async def test_anthropic_bad_stop_reasons_raise(response: Any, message: str) -> None:
    provider = AnthropicProvider(api_key=None, model="m", client=_fake_client(response))
    with pytest.raises(LLMError, match=message):
        await _ask(provider)


async def test_anthropic_api_errors_become_llm_errors() -> None:
    import anthropic

    class Failing:
        async def parse(self, **kwargs: Any) -> Any:
            raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://x"))

    provider = AnthropicProvider(
        api_key=None, model="m", client=SimpleNamespace(beta=SimpleNamespace(messages=Failing()))
    )
    with pytest.raises(LLMError, match="could not reach"):
        await _ask(provider)


async def test_openai_compatible_provider() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        seen["auth"] = request.headers["authorization"]
        content = json.dumps({"answer": "ok"})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    provider = OpenAICompatibleProvider(
        base_url="https://llm.example/v1",
        api_key="k",
        model="some-model",
        transport=httpx.MockTransport(handler),
    )
    assert (await _ask(provider)).answer == "ok"
    assert seen["response_format"]["json_schema"]["name"] == "Answer"
    assert seen["auth"] == "Bearer k"


async def test_openai_compatible_invalid_output_and_http_error() -> None:
    bad = httpx.MockTransport(
        lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "not json"}}]})
    )
    with pytest.raises(LLMError, match="invalid structured output"):
        await _ask(
            OpenAICompatibleProvider(base_url="https://x", api_key="k", model="m", transport=bad)
        )
    down = httpx.MockTransport(lambda r: httpx.Response(503))
    with pytest.raises(LLMError, match="HTTP 503"):
        await _ask(
            OpenAICompatibleProvider(base_url="https://x", api_key="k", model="m", transport=down)
        )


async def test_demo_provider_rejects_unknown_requests() -> None:
    with pytest.raises(LLMError):
        await _ask(DemoProvider())


def test_factory_picks_provider() -> None:
    assert isinstance(build_llm(Settings()), DemoProvider)
    live = Settings(
        demo_mode=False,
        llm_provider=ProviderName.ANTHROPIC,
        ANTHROPIC_API_KEY="sk-test",
        sec_user_agent="Test test@example.com",
    )
    provider = build_llm(live)
    assert isinstance(provider, AnthropicProvider)
    assert provider.model == "claude-opus-5-5" and provider.effort == "high"
