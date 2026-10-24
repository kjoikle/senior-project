"""The HTTP layer, served on fakes (no Presidio needed)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi.testclient import TestClient

from privacy_layer.adapters.fakes import EchoRouter, FakeDetector, FakeRiskAnalyzer
from privacy_layer.adapters.memory_store import InMemoryConversationStore
from privacy_layer.api import create_app
from privacy_layer.core.ports import Router
from privacy_layer.core.types import Finding, MaskedPrompt, MaskedText
from privacy_layer.pipeline import Pipeline


def make_client(router: Router | None = None) -> TestClient:
    pipeline = Pipeline(
        detector=FakeDetector({"Alice": "PERSON", "Boston": "LOCATION"}),
        risk=FakeRiskAnalyzer([Finding(category="location", description="city named")]),
        router=router or EchoRouter(chunk_size=3),
        store=InMemoryConversationStore(),
    )
    return TestClient(create_app(pipeline, cors_origins=["http://localhost:5173"]))


def sse_events(body: str) -> list[dict[str, Any]]:
    frames = [f for f in body.split("\n\n") if f.strip()]
    assert all(f.startswith("data: ") for f in frames)
    return [json.loads(f.removeprefix("data: ")) for f in frames]


def new_conversation(client: TestClient) -> str:
    response = client.post("/conversations")
    assert response.status_code == 200
    conversation_id: str = response.json()["id"]
    return conversation_id


def test_health() -> None:
    assert make_client().get("/health").json() == {"status": "ok"}


def test_chat_streams_masked_then_restored_tokens() -> None:
    client = make_client()
    conversation_id = new_conversation(client)

    response = client.post("/chat", json={"conversation_id": conversation_id, "text": "Alice moved to Boston."})

    assert response.headers["content-type"].startswith("text/event-stream")
    events = sse_events(response.text)
    assert [e["type"] for e in (events[0], events[-2], events[-1])] == ["masked", "masked_reply", "done"]
    assert events[0]["text"] == "[PERSON_1] moved to [LOCATION_1]."
    assert "".join(e["text"] for e in events if e["type"] == "token") == "Alice moved to Boston."
    assert events[-2]["text"] == "[PERSON_1] moved to [LOCATION_1]."
    assert any(e["type"] == "finding" for e in events)


def test_view_after_a_turn() -> None:
    client = make_client()
    conversation_id = new_conversation(client)
    events = sse_events(client.post("/chat", json={"conversation_id": conversation_id, "text": "Hi, I'm Alice"}).text)

    view = client.get(f"/conversations/{conversation_id}").json()

    [turn] = view["turns"]
    assert turn["id"] == events[0]["turn_id"]
    assert turn["user"] == {"role": "user", "clear": "Hi, I'm Alice", "masked": "Hi, I'm [PERSON_1]"}
    assert turn["assistant"]["clear"] == "Hi, I'm Alice"
    assert turn["findings"] == [{"category": "location", "description": "city named", "severity": "low"}]
    assert view["entity_counts"] == {"PERSON": 1}
    assert view["inferences"] == []


def test_unknown_conversation_is_404() -> None:
    client = make_client()

    assert client.get("/conversations/nope").status_code == 404
    assert client.post("/chat", json={"conversation_id": "nope", "text": "hi"}).status_code == 404


def test_router_failure_sends_error_and_commits_nothing() -> None:
    class BrokenRouter:
        async def stream(self, prompt: MaskedPrompt) -> AsyncIterator[MaskedText]:
            yield MaskedText("partial ")
            raise RuntimeError("provider down")

    client = make_client(router=BrokenRouter())
    conversation_id = new_conversation(client)

    events = sse_events(client.post("/chat", json={"conversation_id": conversation_id, "text": "Alice"}).text)

    assert events[-1] == {"type": "error", "message": "provider down"}
    assert not any(e["type"] == "done" for e in events)
    assert client.get(f"/conversations/{conversation_id}").json()["turns"] == []


def test_cors_allows_the_configured_origin() -> None:
    response = make_client().get("/health", headers={"Origin": "http://localhost:5173"})

    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_preview_returns_spans_and_commits_nothing() -> None:
    client = make_client()
    conversation_id = new_conversation(client)

    response = client.post(
        f"/conversations/{conversation_id}/preview",
        json={"text": "Alice moved to Boston.", "keep_clear": ["boston"]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["masked"] == "[PERSON_1] moved to Boston."
    assert [s["kept_clear"] for s in body["spans"]] == [False, True]
    view = client.get(f"/conversations/{conversation_id}").json()
    assert view["entity_counts"] == {} and view["kept_clear"] == []


def test_preview_of_unknown_conversation_is_404() -> None:
    response = make_client().post("/conversations/nope/preview", json={"text": "hi"})
    assert response.status_code == 404
