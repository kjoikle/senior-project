"""OllamaDetector on httpx.MockTransport: no Ollama, no network."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from privacy_layer.adapters.ollama_client import OllamaConfig
from privacy_layer.adapters.ollama_detector import DETECT_PROMPT, OllamaDetector
from privacy_layer.core.ports import Detector
from privacy_layer.core.vault import Vault
from privacy_layer.steps.masking import mask

# Checked by mypy: the adapter matches the port.
_d: type[Detector] = OllamaDetector

TEXT = "I'm Maya Chen. maya@x.com is mine; Mayabelle is not. Tell MAYA hi."


def ollama_reply(content: object) -> httpx.Response:
    text = content if isinstance(content, str) else json.dumps(content)
    return httpx.Response(200, json={"message": {"role": "assistant", "content": text}})


def entities(*pairs: tuple[str, str]) -> httpx.Response:
    return ollama_reply({"entities": [{"text": t, "entity_type": e} for t, e in pairs]})


def detector(
    respond: Callable[[httpx.Request], httpx.Response],
) -> tuple[OllamaDetector, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return respond(request)

    return (
        OllamaDetector(
            OllamaConfig(model="test-model"),
            base_url="http://ollama.test/",
            transport=httpx.MockTransport(handler),
        ),
        requests,
    )


def test_entities_become_whole_word_spans_in_any_case() -> None:
    model, _ = detector(lambda _: entities(("Maya Chen", "PERSON"), ("maya", "PERSON")))

    spans = model.detect(TEXT)

    assert [(TEXT[s.start : s.end], s.entity_type, s.score) for s in spans] == [
        ("Maya Chen", "PERSON", 1.0),
        ("Maya", "PERSON", 1.0),
        ("maya", "PERSON", 1.0),  # the email's local part is a whole word too
        ("MAYA", "PERSON", 1.0),
    ]


def test_missing_and_blank_entities_are_skipped() -> None:
    model, _ = detector(lambda _: entities(("Boston", "LOCATION"), (" ", "ID"), ("maya@x.com", "EMAIL_ADDRESS")))

    [span] = model.detect(TEXT)

    assert (TEXT[span.start : span.end], span.entity_type) == ("maya@x.com", "EMAIL_ADDRESS")


def test_request_shape() -> None:
    model, requests = detector(lambda _: entities())

    assert model.detect(TEXT) == []

    [request] = requests
    assert str(request.url) == "http://ollama.test/api/chat"
    body = json.loads(request.content)
    assert body["model"] == "test-model"
    assert body["messages"] == [
        {"role": "system", "content": DETECT_PROMPT},
        {"role": "user", "content": TEXT},
    ]
    assert body["format"]["required"] == ["entities"]
    assert body["stream"] is False
    assert body["options"]["temperature"] == 0


@pytest.mark.parametrize(
    "response",
    [
        ollama_reply("not json"),
        ollama_reply({"rewrite": "x"}),
        httpx.Response(500),
    ],
)
def test_bad_responses_raise_without_quoting_the_text(response: httpx.Response) -> None:
    model, _ = detector(lambda _: response)

    with pytest.raises(RuntimeError) as exc:
        model.detect(TEXT)

    assert "Maya" not in str(exc.value)


def test_unreachable_ollama_raises() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    model, _ = detector(refuse)

    with pytest.raises(RuntimeError, match="unreachable"):
        model.detect(TEXT)


def test_mask_over_the_llm_detector() -> None:
    text = "hello my name is kaitlyn oikle, kaitlyn for short"
    model, _ = detector(lambda _: entities(("kaitlyn oikle", "PERSON"), ("kaitlyn", "PERSON")))

    assert mask(text, model, Vault()) == "hello my name is [PERSON_1], [PERSON_1] for short"
