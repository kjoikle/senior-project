"""OllamaRewriter on httpx.MockTransport: no Ollama, no network."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable

import httpx
import pytest

from privacy_layer.adapters.ollama_client import OllamaConfig
from privacy_layer.adapters.ollama_rewriter import REWRITE_PROMPT, OllamaRewriter
from privacy_layer.core.ports import Rewriter

# Checked by mypy: the adapter matches the port.
_ollama: type[Rewriter] = OllamaRewriter

DRAFT = "I'm Maya Chen, an ICU nurse. How do I ask for a shift swap?"


def ollama_reply(content: object) -> httpx.Response:
    text = content if isinstance(content, str) else json.dumps(content)
    return httpx.Response(200, json={"message": {"role": "assistant", "content": text}})


def rewriter(
    respond: Callable[[httpx.Request], httpx.Response],
) -> tuple[OllamaRewriter, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return respond(request)

    return (
        OllamaRewriter(
            OllamaConfig(model="test-model"),
            base_url="http://ollama.test/",
            transport=httpx.MockTransport(handler),
        ),
        requests,
    )


def test_rewrite_sends_the_draft_and_returns_the_rewording() -> None:
    rewritten = "I'm Maya Chen, a nurse. How do I ask for a shift swap?"
    model, requests = rewriter(lambda _: ollama_reply({"rewrite": rewritten}))

    assert asyncio.run(model.rewrite(DRAFT)) == rewritten

    [request] = requests
    assert str(request.url) == "http://ollama.test/api/chat"
    body = json.loads(request.content)
    assert body["model"] == "test-model"
    assert body["messages"] == [
        {"role": "system", "content": REWRITE_PROMPT},
        {"role": "user", "content": DRAFT},
    ]
    assert body["format"]["required"] == ["rewrite"]
    assert list(body["format"]["properties"]) == ["rewrite"]
    assert body["options"]["temperature"] == 0


def test_an_empty_rewrite_falls_back_to_the_draft() -> None:
    model, _ = rewriter(lambda _: ollama_reply({"rewrite": "  "}))
    assert asyncio.run(model.rewrite(DRAFT)) == DRAFT


@pytest.mark.parametrize(
    "response",
    [
        ollama_reply("not json"),
        ollama_reply({"entities": []}),
        httpx.Response(500),
    ],
)
def test_bad_responses_raise_without_quoting_the_draft(response: httpx.Response) -> None:
    model, _ = rewriter(lambda _: response)

    with pytest.raises(RuntimeError) as exc:
        asyncio.run(model.rewrite(DRAFT))

    assert "Maya" not in str(exc.value)
