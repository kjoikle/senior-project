"""The HTTP routers, served on httpx.MockTransport: no network, no provider SDK."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable

import httpx
import pytest

from privacy_layer.adapters.fakes import FakeDetector, FakeRiskAnalyzer
from privacy_layer.adapters.memory_store import InMemoryConversationStore
from privacy_layer.adapters.openai_router import OpenAIRouter
from privacy_layer.adapters.proxy_router import ProxyRouter
from privacy_layer.core.ports import Router
from privacy_layer.core.types import (
    ChatRequest,
    MaskedMessage,
    MaskedPrompt,
    MaskedText,
    TokenEvent,
)
from privacy_layer.pipeline import Pipeline

# Checked by mypy: the routers match the port.
_proxy: type[Router] = ProxyRouter
_openai: type[Router] = OpenAIRouter

PROMPT = MaskedPrompt(
    messages=[MaskedMessage(role="user", content=MaskedText("Hi, I'm [PERSON_1]."))]
)


def recording(
    respond: Callable[[httpx.Request], httpx.Response],
) -> tuple[httpx.MockTransport, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return respond(request)

    return httpx.MockTransport(handler), requests


def collect(router: Router, prompt: MaskedPrompt = PROMPT) -> list[MaskedText]:
    async def run() -> list[MaskedText]:
        return [chunk async for chunk in router.stream(prompt)]

    return asyncio.run(run())


def test_proxy_sends_masked_messages_with_token() -> None:
    transport, requests = recording(lambda _: httpx.Response(200, json={"content": "Hi [PERSON_1]"}))
    router = ProxyRouter("https://proxy.test/", "secret-token", transport=transport)

    assert collect(router) == ["Hi [PERSON_1]"]

    [request] = requests
    assert request.headers["authorization"] == "Bearer secret-token"
    assert json.loads(request.content) == {
        "messages": [{"role": "user", "content": "Hi, I'm [PERSON_1]."}]
    }


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(502, json={"error": "upstream echoed Hi, I'm [PERSON_1]."}),
        httpx.Response(200, json={"nope": 1}),
        httpx.Response(200, text="not json"),
    ],
)
def test_proxy_failure_raises_without_body_or_token(response: httpx.Response) -> None:
    transport, _ = recording(lambda _: response)
    router = ProxyRouter("https://proxy.test/", "secret-token", transport=transport)

    with pytest.raises(RuntimeError) as error:
        collect(router)

    assert "PERSON_1" not in str(error.value)
    assert "secret-token" not in str(error.value)


@pytest.mark.parametrize("url, token", [("", "t"), ("https://proxy.test/", "")])
def test_proxy_requires_url_and_token(url: str, token: str) -> None:
    with pytest.raises(ValueError):
        ProxyRouter(url, token)


def test_openai_request_and_reply() -> None:
    reply = {"choices": [{"message": {"role": "assistant", "content": "Hello [PERSON_1]"}}]}
    transport, requests = recording(lambda _: httpx.Response(200, json=reply))
    router = OpenAIRouter(
        "sk-test", "gpt-test", base_url="https://openrouter.test/api/v1/", transport=transport
    )

    assert collect(router) == ["Hello [PERSON_1]"]

    [request] = requests
    assert str(request.url) == "https://openrouter.test/api/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer sk-test"
    assert json.loads(request.content) == {
        "model": "gpt-test",
        "messages": [{"role": "user", "content": "Hi, I'm [PERSON_1]."}],
        "stream": False,
    }


def test_openai_sends_temperature_only_when_set() -> None:
    reply = {"choices": [{"message": {"role": "assistant", "content": "ok"}}]}
    transport, requests = recording(lambda _: httpx.Response(200, json=reply))

    collect(OpenAIRouter("sk-test", "gpt-test", transport=transport))
    collect(OpenAIRouter("sk-test", "gpt-test", temperature=0, transport=transport))

    default, pinned = (json.loads(r.content) for r in requests)
    assert "temperature" not in default
    assert pinned["temperature"] == 0


def test_openai_failure_raises_without_body_or_key() -> None:
    transport, _ = recording(lambda _: httpx.Response(401, json={"error": "bad key sk-test"}))
    router = OpenAIRouter("sk-test", "gpt-test", transport=transport)

    with pytest.raises(RuntimeError) as error:
        collect(router)

    assert "sk-test" not in str(error.value)


def test_openai_requires_key_and_model() -> None:
    with pytest.raises(ValueError):
        OpenAIRouter("", "gpt-test")
    with pytest.raises(ValueError):
        OpenAIRouter("sk-test", "")


def test_pipeline_over_proxy_never_sends_pii_and_restores_reply() -> None:
    def echo_last(request: httpx.Request) -> httpx.Response:
        last = json.loads(request.content)["messages"][-1]["content"]
        return httpx.Response(200, json={"content": f"You said: {last}"})

    transport, requests = recording(echo_last)
    pipeline = Pipeline(
        detector=FakeDetector({"Alice": "PERSON", "Boston": "LOCATION"}),
        risk=FakeRiskAnalyzer(),
        router=ProxyRouter("https://proxy.test/", "t", transport=transport),
        store=InMemoryConversationStore(),
    )
    conversation = pipeline.create_conversation()

    async def turn(text: str) -> str:
        request = ChatRequest(conversation_id=conversation.id, text=text)
        events = [e async for e in pipeline.handle_turn(request)]
        return "".join(e.text for e in events if isinstance(e, TokenEvent))

    assert asyncio.run(turn("Alice moved to Boston.")) == "You said: Alice moved to Boston."
    asyncio.run(turn("Does Alice like it?"))

    sent = b" ".join(r.content for r in requests).decode()
    assert "Alice" not in sent and "Boston" not in sent
    assert "[PERSON_1]" in sent
