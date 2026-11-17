"""User-controlled masking: spellings the user chose to send as is, and the dry-run preview."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest

from privacy_layer.adapters.fakes import EchoRouter, FakeDetector, FakeRiskAnalyzer
from privacy_layer.adapters.memory_store import InMemoryConversationStore
from privacy_layer.core.types import (
    ChatRequest,
    MaskedEvent,
    MaskedPrompt,
    MaskedText,
    PreviewRequest,
)
from privacy_layer.core.vault import Vault
from privacy_layer.pipeline import Pipeline
from privacy_layer.steps.masking import mask

PII = {"Alice": "PERSON", "Apple": "ORGANIZATION", "Spanish": "NRP"}


# --- mask() -------------------------------------------------------------------


def test_kept_clear_spelling_is_sent_as_is_in_any_case() -> None:
    vault = Vault()

    masked = mask("Alice asked who runs Apple.", FakeDetector(PII), vault, {"APPLE"})

    assert masked == "[PERSON_1] asked who runs Apple."
    # Kept-clear text never enters the vault.
    assert not vault.knows("Apple")
    assert vault.entity_counts() == {"PERSON": 1}


def test_kept_clear_overrides_a_spelling_the_vault_already_knows() -> None:
    vault = Vault()
    mask("I work at Apple.", FakeDetector(PII), vault)

    # The detector misses it now, but the vault would re-mask it; keep_clear wins.
    masked = mask("Who runs Apple?", FakeDetector({}), vault, {"apple"})

    assert masked == "Who runs Apple?"


def test_merged_span_stays_masked_unless_its_whole_text_is_kept() -> None:
    detector = FakeDetector({"Apple": "ORGANIZATION", "Apple Park": "LOCATION"})

    masked = mask("Meet at Apple Park.", detector, Vault(), {"apple"})

    assert masked == "Meet at [LOCATION_1]."


# --- Pipeline -----------------------------------------------------------------


def make_pipeline(router: EchoRouter | None = None) -> Pipeline:
    return Pipeline(
        detector=FakeDetector(PII),
        risk=FakeRiskAnalyzer(),
        router=router or EchoRouter(),
        store=InMemoryConversationStore(),
    )


def turn(pipeline: Pipeline, conversation_id: str, text: str, keep_clear: list[str]) -> str:
    async def run() -> str:
        request = ChatRequest(conversation_id=conversation_id, text=text, keep_clear=keep_clear)
        events = [e async for e in pipeline.handle_turn(request)]
        return next(e.text for e in events if isinstance(e, MaskedEvent))

    return asyncio.run(run())


def test_preview_matches_the_send_and_commits_nothing() -> None:
    pipeline = make_pipeline()
    conversation_id = pipeline.create_conversation().id
    text = "Alice asked who runs Apple, in Spanish."

    preview = asyncio.run(
        pipeline.preview(conversation_id, PreviewRequest(text=text, keep_clear=["spanish"]))
    )

    assert [(s.spelling, s.placeholder, s.kept_clear) for s in preview.spans] == [
        ("alice", "[PERSON_1]", False),
        ("apple", "[ORGANIZATION_1]", False),
        ("spanish", None, True),
    ]
    assert text[preview.spans[1].start : preview.spans[1].end] == "Apple"
    state = pipeline.store.get(conversation_id)
    assert state.vault.entity_counts() == {} and state.kept_clear == set()

    assert turn(pipeline, conversation_id, text, ["spanish"]) == preview.masked


def test_preview_flags_spellings_masked_in_earlier_turns() -> None:
    pipeline = make_pipeline()
    conversation_id = pipeline.create_conversation().id
    turn(pipeline, conversation_id, "I work at Apple.", [])

    preview = asyncio.run(
        pipeline.preview(
            conversation_id, PreviewRequest(text="Who runs Apple?", keep_clear=["apple"])
        )
    )

    [span] = preview.spans
    assert span.kept_clear and span.previously_masked


def test_router_sees_only_the_approved_spelling_in_clear() -> None:
    router = EchoRouter()
    pipeline = make_pipeline(router)
    conversation_id = pipeline.create_conversation().id

    turn(pipeline, conversation_id, "Alice asked who runs Apple.", ["Apple"])

    sent = " ".join(m.content for p in router.received for m in p.messages)
    assert "Apple" in sent and "Alice" not in sent


def test_keep_clear_is_committed_with_the_turn_and_shown_in_the_view() -> None:
    pipeline = make_pipeline()
    conversation_id = pipeline.create_conversation().id

    turn(pipeline, conversation_id, "Translate to Spanish: hi Alice", ["Spanish", "Apple"])
    # The next turn keeps the set by sending it again; Apple was never in a message.
    turn(pipeline, conversation_id, "Now in Spanish again", ["spanish", "apple"])

    view = pipeline.view(conversation_id)
    assert view.kept_clear == ["apple", "spanish"]
    assert [t.kept_clear for t in view.turns] == [["spanish"], ["spanish"]]


def test_failed_turn_does_not_commit_keep_clear() -> None:
    class BrokenRouter:
        async def stream(self, prompt: MaskedPrompt) -> AsyncIterator[MaskedText]:
            yield MaskedText("partial")
            raise RuntimeError("provider down")

    pipeline = Pipeline(
        detector=FakeDetector(PII),
        risk=FakeRiskAnalyzer(),
        router=BrokenRouter(),
        store=InMemoryConversationStore(),
    )
    conversation_id = pipeline.create_conversation().id

    with pytest.raises(RuntimeError):
        turn(pipeline, conversation_id, "Who runs Apple?", ["apple"])

    assert pipeline.view(conversation_id).kept_clear == []


def test_preview_of_unknown_conversation_raises() -> None:
    with pytest.raises(KeyError):
        asyncio.run(make_pipeline().preview("nope", PreviewRequest(text="hi")))
