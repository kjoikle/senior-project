"""OllamaRiskAnalyzer on httpx.MockTransport: no Ollama, no network."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable

import httpx
import pytest

from privacy_layer.adapters.ollama_risk import OllamaRiskAnalyzer, RiskConfig
from privacy_layer.core.ports import RiskAnalyzer
from privacy_layer.core.types import Finding, Inference, MaskedMessage, MaskedText

# Checked by mypy: the adapter matches the port.
_ollama: type[RiskAnalyzer] = OllamaRiskAnalyzer

MESSAGE = MaskedText("I'm an ICU nurse at [ORGANIZATION_1].")
FINDING = {
    "category": "quasi_identifier",
    "description": "Your job title narrows down who you are.",
    "severity": "medium",
    "quote": "ICU nurse",
    "suggestion": "a healthcare worker",
}


def ollama_reply(content: object) -> httpx.Response:
    text = content if isinstance(content, str) else json.dumps(content)
    return httpx.Response(200, json={"message": {"role": "assistant", "content": text}})


def analyzer(
    respond: Callable[[httpx.Request], httpx.Response],
) -> tuple[OllamaRiskAnalyzer, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return respond(request)

    risk = OllamaRiskAnalyzer(
        RiskConfig(model="test-model"),
        base_url="http://ollama.test/",
        transport=httpx.MockTransport(handler),
    )
    return risk, requests


def test_analyze_sends_the_masked_message_and_parses_findings() -> None:
    risk, requests = analyzer(lambda _: ollama_reply({"findings": [FINDING]}))

    findings = asyncio.run(risk.analyze(MESSAGE))

    assert findings == [Finding.model_validate(FINDING)]
    [request] = requests
    assert str(request.url) == "http://ollama.test/api/chat"
    body = json.loads(request.content)
    assert body["model"] == "test-model"
    assert body["stream"] is False
    assert body["options"]["temperature"] == 0
    assert body["messages"][-1] == {"role": "user", "content": MESSAGE}
    assert "findings" in body["format"]["properties"]


def test_infer_sends_a_transcript_without_the_system_prompt() -> None:
    profile = {
        "inferences": [
            {"attribute": "Occupation", "value": "ICU nurse", "confidence": "high", "rationale": "Stated."}
        ]
    }
    risk, requests = analyzer(lambda _: ollama_reply(profile))
    messages = [
        MaskedMessage(role="system", content=MaskedText("placeholder rules")),
        MaskedMessage(role="user", content=MESSAGE),
        MaskedMessage(role="assistant", content=MaskedText("Thanks, [PERSON_1].")),
    ]

    inferences = asyncio.run(risk.infer(messages))

    assert inferences == [Inference.model_validate(profile["inferences"][0])]
    transcript = json.loads(requests[0].content)["messages"][-1]["content"]
    assert transcript == f"User: {MESSAGE}\n\nAssistant: Thanks, [PERSON_1]."


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500, text=f"model crashed on {MESSAGE}"),
        ollama_reply("not json, but mentions ICU nurse"),
        ollama_reply({"findings": [{**FINDING, "category": "made_up"}]}),
        httpx.Response(200, json={"unexpected": True}),
    ],
)
def test_bad_responses_raise_without_leaking_text(response: httpx.Response) -> None:
    risk, _ = analyzer(lambda _: response)

    with pytest.raises(RuntimeError) as error:
        asyncio.run(risk.analyze(MESSAGE))

    assert "ICU" not in str(error.value) and "nurse" not in str(error.value)
    assert error.value.__cause__ is None


@pytest.mark.parametrize(
    "exc", [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")]
)
def test_transport_errors_raise_runtime_error(exc: httpx.HTTPError) -> None:
    def fail(_: httpx.Request) -> httpx.Response:
        raise exc

    risk, _ = analyzer(fail)

    with pytest.raises(RuntimeError):
        asyncio.run(risk.analyze(MESSAGE))
