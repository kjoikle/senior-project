"""DecisionDetector on httpx.MockTransport and a fixed finder: no Ollama, no Presidio."""

from __future__ import annotations

import json
import math
from collections.abc import Callable

import httpx
import pytest

from privacy_layer.adapters.decision_detector import (
    CATEGORIES,
    DECIDE_PROMPT,
    DecisionConfig,
    DecisionDetector,
)
from privacy_layer.core.ports import Detector
from privacy_layer.core.types import Span
from privacy_layer.core.vault import Vault
from privacy_layer.steps.masking import mask

# Checked by mypy: the adapter matches the port.
_d: type[Detector] = DecisionDetector

TEXT = "During my work at Acme I wrote about Japan. My name is Maya Chen, maya@x.com. Japan again."


class Finder:
    """Spans at every occurrence of each (text, entity type) pair."""

    def __init__(self, *pairs: tuple[str, str]) -> None:
        self.pairs = pairs

    def detect(self, text: str) -> list[Span]:
        spans = []
        for value, entity_type in self.pairs:
            start = text.find(value)
            while start != -1:
                spans.append(Span(start=start, end=start + len(value), entity_type=entity_type))
                start = text.find(value, start + 1)
        return spans


FINDER = Finder(
    ("Acme", "ORGANIZATION"),
    ("Japan", "LOCATION"),
    ("Maya Chen", "PERSON"),
    ("maya@x.com", "EMAIL_ADDRESS"),
)


def reply(answers: dict[str, str], logprobs: list[dict[str, object]] | None = None) -> httpx.Response:
    body: dict[str, object] = {"message": {"role": "assistant", "content": json.dumps(answers)}}
    if logprobs is not None:
        body["logprobs"] = logprobs
    return httpx.Response(200, json=body)


def token(text: str, top: dict[str, float] | None = None) -> dict[str, object]:
    """A logprob entry; `top` holds probabilities, stored as logprobs."""
    alternatives = top or {text: 1.0}
    return {
        "token": text,
        "logprob": math.log(alternatives.get(text, 1.0)),
        "top_logprobs": [{"token": t, "logprob": math.log(p)} for t, p in alternatives.items()],
    }


def answer_tokens(key: str, first: str, rest: str, top: dict[str, float]) -> list[dict[str, object]]:
    """The tokens Ollama generates for `"key": "<first><rest>"`."""
    return [token(' "'), token(key), token('":'), token(' "'), token(first, top), token(rest), token('",\n')]


def detector(
    respond: Callable[[httpx.Request], httpx.Response],
    finder: Detector = FINDER,
    threshold: float = 0.3,
    batch_size: int = 0,  # one request for the whole message, so one canned reply covers it
) -> tuple[DecisionDetector, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return respond(request)

    return (
        DecisionDetector(
            finder,
            DecisionConfig(model="test-model", threshold=threshold, batch_size=batch_size),
            base_url="http://ollama.test/",
            transport=httpx.MockTransport(handler),
        ),
        requests,
    )


def masked_values(text: str, spans: list[Span]) -> list[str]:
    """The spans that would be masked: detect() also returns ones it suggests keeping clear."""
    return [text[s.start : s.end] for s in spans if s.decision != "clear"]


def test_categories_decide_without_logprobs() -> None:
    model, _ = detector(lambda _: reply({"w1": "users_own_connection", "w2": "topic_only"}))

    decision = model.decide(TEXT)

    assert masked_values(TEXT, decision.spans) == ["Acme", "Maya Chen", "maya@x.com"]
    assert decision.p_mask == {"acme": 1.0, "japan": 0.0}
    assert decision.kept == ["Japan"]
    assert not decision.fell_back


def test_only_ner_spans_are_asked_and_each_spelling_once() -> None:
    model, requests = detector(lambda _: reply({"w1": "private_person", "w2": "generic_word"}))

    model.detect(TEXT)

    [request] = requests
    body = json.loads(request.content)
    user = body["messages"][1]["content"]
    # "Japan" twice is asked once; the email and the self-introduced name are never asked.
    assert user.endswith('Flagged words:\nw1: "Acme"\nw2: "Japan"')
    assert TEXT in user
    assert body["format"]["required"] == ["w1", "w2"]
    assert body["format"]["properties"]["w1"]["enum"] == list(CATEGORIES)
    assert body["messages"][0] == {"role": "system", "content": DECIDE_PROMPT}
    assert body["logprobs"] is True
    assert body["options"]["temperature"] == 0
    assert body["stream"] is False


def test_logprobs_and_threshold_decide() -> None:
    # Acme: p(mask) = 0.6 + 0.1 = 0.7. Japan: p(mask) = 0.2 / (0.2 + 0.7) ≈ 0.22.
    tokens = (
        [token("{\n")]
        + answer_tokens("w1", "users", "_own_connection", {"users": 0.6, "private": 0.1, "topic": 0.3})
        + answer_tokens("w2", "topic", "_only", {"topic": 0.7, "user": 0.2})
        + [token("}")]
    )
    respond = lambda _: reply({"w1": "users_own_connection", "w2": "topic_only"}, tokens)  # noqa: E731

    lenient, _ = detector(respond, threshold=0.3)
    strict, _ = detector(respond, threshold=0.2)

    decision = lenient.decide(TEXT)
    assert decision.p_mask["acme"] == pytest.approx(0.7)
    assert decision.p_mask["japan"] == pytest.approx(0.2 / 0.9)
    assert decision.kept == ["Japan"]
    assert strict.decide(TEXT).kept == []  # 0.22 >= 0.2: Japan masked too


def test_unaligned_logprobs_fall_back_to_categories() -> None:
    tokens = [token("{\n"), token("}")]  # no answer tokens found
    model, _ = detector(lambda _: reply({"w1": "topic_only", "w2": "topic_only"}, tokens))

    assert model.decide(TEXT).p_mask == {"acme": 0.0, "japan": 0.0}


def test_nothing_to_ask_makes_no_request() -> None:
    finder = Finder(("maya@x.com", "EMAIL_ADDRESS"), ("Maya Chen", "PERSON"))
    model, requests = detector(lambda _: reply({}), finder=finder)

    assert sorted(masked_values(TEXT, model.detect(TEXT))) == ["Maya Chen", "maya@x.com"]
    assert requests == []


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500),
        httpx.Response(200, json={"message": {"content": "not json"}}),
        reply({"w1": "topic_only"}),  # w2 missing
        reply({"w1": "topic_only", "w2": "maybe"}),  # not a category
    ],
)
def test_bad_responses_mask_every_candidate(response: httpx.Response) -> None:
    model, _ = detector(lambda _: response)

    decision = model.decide(TEXT)

    assert decision.fell_back
    assert decision.spans == FINDER.detect(TEXT)


def test_unreachable_ollama_masks_every_candidate() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    model, _ = detector(refuse)

    assert model.decide(TEXT).fell_back


def test_mask_keeps_the_topic_clear() -> None:
    model, _ = detector(lambda _: reply({"w1": "users_own_connection", "w2": "topic_only"}))

    masked = mask(TEXT, model, Vault())

    assert "Acme" not in masked and "Maya" not in masked and "maya@x.com" not in masked
    assert masked.count("Japan") == 2


def test_default_asks_one_spelling_per_request() -> None:
    assert DecisionConfig(model="m").batch_size == 1

    def respond(request: httpx.Request) -> httpx.Response:
        user = json.loads(request.content)["messages"][1]["content"]
        return reply({"w1": "topic_only" if user.endswith('"Japan"') else "users_own_connection"})

    model, requests = detector(respond, batch_size=1)

    decision = model.decide(TEXT)

    assert [json.loads(r.content)["messages"][1]["content"].rsplit("\n", 1)[-1] for r in requests] == [
        'w1: "Acme"',
        'w1: "Japan"',
    ]
    # The message comes first in every request, so Ollama can reuse the cached prefix.
    assert all(TEXT in json.loads(r.content)["messages"][1]["content"] for r in requests)
    assert decision.kept == ["Japan"]
    assert masked_values(TEXT, decision.spans) == ["Acme", "Maya Chen", "maya@x.com"]


@pytest.mark.parametrize(
    ("url", "asked"),
    [
        ("gelato.com", True),
        ("www.Gelato.co.uk", True),
        ("https://gelato.com", False),
        ("gelato.com/u/maya", False),
        ("gelato.com?id=123", False),
        ("linkedin.com:8080", False),
    ],
)
def test_only_bare_domain_urls_are_asked(url: str, asked: bool) -> None:
    text = f"Write a resume for {url} please."
    model, requests = detector(lambda _: reply({"w1": "topic_only"}), finder=Finder((url, "URL")))

    spans = model.detect(text)

    assert len(requests) == int(asked)
    assert masked_values(text, spans) == ([] if asked else [url])


def test_think_is_sent_only_when_set() -> None:
    bodies = []
    for think in (None, False):
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return reply({"w1": "topic_only", "w2": "topic_only"})

        DecisionDetector(
            FINDER,
            DecisionConfig(model="m", batch_size=0, think=think),
            base_url="http://ollama.test/",
            transport=httpx.MockTransport(handler),
        ).detect(TEXT)
        bodies.append(json.loads(requests[0].content))

    assert "think" not in bodies[0]
    assert bodies[1]["think"] is False


@pytest.mark.parametrize(
    ("text", "name", "kept"),
    [
        ("describe the person Rujing Tang", "Rujing Tang", True),
        ("who is lualhati lamorin se?", "lualhati lamorin", True),
        ("Who's Maya Chen", "Maya Chen", True),
        ("tell me about Acme.", "Acme", True),
        ("who is Maya Chen and why did she email me at work", "Maya Chen", False),  # not only a lookup
        ("Write to Maya Chen: who is the right contact?", "Maya Chen", False),
    ],
)
def test_lookup_subject_is_kept_clear_without_asking(text: str, name: str, kept: bool) -> None:
    model, requests = detector(lambda _: reply({"w1": "private_person"}), finder=Finder((name, "PERSON")))

    decision = model.decide(text)

    assert masked_values(text, decision.spans) == ([] if kept else [name])
    assert (decision.kept == [name]) is kept
    assert len(requests) == int(not kept)


def test_lookup_does_not_keep_pattern_spans_clear() -> None:
    model, requests = detector(lambda _: reply({}), finder=Finder(("maya@x.com", "EMAIL_ADDRESS")))

    assert masked_values("who is maya@x.com", model.detect("who is maya@x.com")) == ["maya@x.com"]
    assert requests == []


def tags(text: str, spans: list[Span]) -> dict[str, str | None]:
    return {text[s.start : s.end]: s.decision for s in spans}


def test_detect_tags_every_candidate() -> None:
    model, _ = detector(lambda _: reply({"w1": "users_own_connection", "w2": "topic_only"}))

    assert tags(TEXT, model.detect(TEXT)) == {
        "Acme": "mask",
        "Japan": "clear",
        "Maya Chen": None,  # self-introduced: never asked
        "maya@x.com": None,  # pattern span: never asked
    }


def test_fallback_tags_asked_spans_unavailable() -> None:
    model, _ = detector(lambda _: httpx.Response(500))

    found = tags(TEXT, model.detect(TEXT))

    assert found["Acme"] == found["Japan"] == "unavailable"
    assert found["maya@x.com"] is None


def test_lookup_subject_is_tagged_clear() -> None:
    model, _ = detector(lambda _: reply({}), finder=Finder(("Maya Chen", "PERSON")))

    assert tags("who is Maya Chen?", model.detect("who is Maya Chen?")) == {"Maya Chen": "clear"}


def test_detect_reuses_the_decision_for_the_same_text() -> None:
    model, requests = detector(lambda _: reply({"w1": "users_own_connection", "w2": "topic_only"}))

    first = model.detect(TEXT)
    second = model.detect(TEXT)

    assert first == second
    assert len(requests) == 1
    model.detect(TEXT + " More.")  # any edit asks again
    assert len(requests) == 2


def test_a_failure_is_not_cached() -> None:
    responses = iter([httpx.Response(500), reply({"w1": "users_own_connection", "w2": "topic_only"})])
    model, requests = detector(lambda _: next(responses))

    assert tags(TEXT, model.detect(TEXT))["Japan"] == "unavailable"
    assert tags(TEXT, model.detect(TEXT))["Japan"] == "clear"
    assert len(requests) == 2
