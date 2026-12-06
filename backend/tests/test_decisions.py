"""A deciding detector's suggestions: kept clear by default, maskable anyway, never
unmasking a vault entry; the fast pass, the decide toggle and the fallback flag."""

from __future__ import annotations

import asyncio

from privacy_layer.adapters.fakes import EchoRouter, FakeDetector, FakeRiskAnalyzer
from privacy_layer.adapters.memory_store import InMemoryConversationStore
from privacy_layer.core.types import (
    ChatRequest,
    DecisionUnavailableEvent,
    Event,
    MaskedEvent,
    PreviewRequest,
)
from privacy_layer.core.vault import Vault
from privacy_layer.pipeline import Pipeline
from privacy_layer.steps.masking import analyze, mask

PII = {"Acme": "ORGANIZATION", "Japan": "LOCATION"}
TEXT = "I work at Acme. Tell me about Japan."
DECIDER = FakeDetector(PII, {"Acme": "mask", "Japan": "clear"})


# --- analyze() / mask() -------------------------------------------------------


def test_suggested_clear_span_is_kept_clear_and_stays_out_of_the_vault() -> None:
    vault = Vault()

    masked = mask(TEXT, DECIDER, vault)

    assert masked == "I work at [ORGANIZATION_1]. Tell me about Japan."
    assert not vault.knows("Japan")


def test_mask_anyway_overrides_the_suggestion() -> None:
    masked = mask(TEXT, DECIDER, Vault(), mask_anyway={"JAPAN"})

    assert masked == "I work at [ORGANIZATION_1]. Tell me about [LOCATION_1]."


def test_planned_span_reports_the_suggestion() -> None:
    planned = {p.spelling: p for p in analyze(TEXT, DECIDER, Vault(), mask_anyway={"japan"})}

    assert planned["japan"].suggested_clear and not planned["japan"].kept_clear
    assert not planned["acme"].suggested_clear


def test_a_suggestion_never_unmasks_a_known_entity() -> None:
    vault = Vault()
    mask("I moved from Japan.", FakeDetector(PII), vault)

    masked = mask(TEXT, DECIDER, vault)

    assert masked.endswith("Tell me about [LOCATION_1].")


def test_merged_span_is_clear_only_if_every_member_is() -> None:
    detector = FakeDetector(
        {"Acme": "ORGANIZATION", "Acme Tokyo": "LOCATION"}, {"Acme": "clear", "Acme Tokyo": "mask"}
    )

    assert mask("Visit Acme Tokyo.", detector, Vault()) == "Visit [LOCATION_1]."


def test_unavailable_span_is_masked_and_flagged() -> None:
    detector = FakeDetector(PII, {"Acme": "unavailable", "Japan": "unavailable"})

    planned = analyze(TEXT, detector, Vault())

    assert all(p.undecided and not p.kept_clear for p in planned)


# --- Pipeline -----------------------------------------------------------------


def make_pipeline(decider: FakeDetector = DECIDER) -> Pipeline:
    return Pipeline(
        detector=decider,
        fast_detector=FakeDetector(PII),
        risk=FakeRiskAnalyzer(),
        router=EchoRouter(),
        store=InMemoryConversationStore(),
    )


def run_turn(pipeline: Pipeline, request: ChatRequest) -> list[Event]:
    async def run() -> list[Event]:
        return [e async for e in pipeline.handle_turn(request)]

    return asyncio.run(run())


def test_preview_shows_the_suggestion_and_decide_false_is_the_fast_pass() -> None:
    pipeline = make_pipeline()
    cid = pipeline.create_conversation().id

    full = asyncio.run(pipeline.preview(cid, PreviewRequest(text=TEXT)))
    fast = asyncio.run(pipeline.preview(cid, PreviewRequest(text=TEXT, decide=False)))

    assert full.decided and not fast.decided
    japan = next(s for s in full.spans if s.spelling == "japan")
    assert japan.suggested_clear and japan.kept_clear and japan.placeholder is None
    assert all(not s.suggested_clear and not s.kept_clear for s in fast.spans)
    assert pipeline.decision_available


def test_turn_with_decide_false_masks_everything_detected() -> None:
    pipeline = make_pipeline()
    cid = pipeline.create_conversation().id

    events = run_turn(pipeline, ChatRequest(conversation_id=cid, text=TEXT, decide=False))

    masked = next(e.text for e in events if isinstance(e, MaskedEvent))
    assert masked == "I work at [ORGANIZATION_1]. Tell me about [LOCATION_1]."


def test_auto_kept_spelling_is_not_stored_as_a_user_choice() -> None:
    pipeline = make_pipeline()
    cid = pipeline.create_conversation().id

    run_turn(pipeline, ChatRequest(conversation_id=cid, text=TEXT))

    view = pipeline.view(cid)
    assert view.kept_clear == []  # the user chose nothing
    assert view.turns[0].kept_clear == ["japan"]  # but the turn shows it was sent as is


def test_masked_anyway_spelling_stays_masked_in_later_turns() -> None:
    pipeline = make_pipeline()
    cid = pipeline.create_conversation().id
    run_turn(pipeline, ChatRequest(conversation_id=cid, text=TEXT, mask_anyway=["japan"]))

    events = run_turn(pipeline, ChatRequest(conversation_id=cid, text="More about Japan."))

    assert next(e.text for e in events if isinstance(e, MaskedEvent)) == "More about [LOCATION_1]."


def test_unavailable_decision_is_reported_on_preview_and_turn() -> None:
    pipeline = make_pipeline(FakeDetector(PII, {"Acme": "unavailable", "Japan": "unavailable"}))
    cid = pipeline.create_conversation().id

    preview = asyncio.run(pipeline.preview(cid, PreviewRequest(text=TEXT)))
    events = run_turn(pipeline, ChatRequest(conversation_id=cid, text=TEXT))

    assert preview.decision_unavailable
    assert any(isinstance(e, DecisionUnavailableEvent) for e in events)
    assert pipeline.view(cid).turns[0].decision_unavailable


def test_without_a_fast_detector_decide_changes_nothing() -> None:
    pipeline = Pipeline(
        detector=FakeDetector(PII),
        risk=FakeRiskAnalyzer(),
        router=EchoRouter(),
        store=InMemoryConversationStore(),
    )
    cid = pipeline.create_conversation().id

    preview = asyncio.run(pipeline.preview(cid, PreviewRequest(text=TEXT)))

    assert not pipeline.decision_available and not preview.decided
