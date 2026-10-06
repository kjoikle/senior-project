"""PresidioDetector against the real analyzer. Skipped when Presidio or the
spaCy model is not installed, so the core suite stays vendor-free."""

from __future__ import annotations

import pytest

pytest.importorskip("presidio_analyzer")
spacy = pytest.importorskip("spacy")
if not spacy.util.is_package("en_core_web_lg"):
    pytest.skip("spaCy model en_core_web_lg not installed", allow_module_level=True)

from privacy_layer.adapters.presidio_detector import PresidioConfig, PresidioDetector  # noqa: E402

TEXT = "I'm Maya Chen, I work at Microsoft. Email maya.chen@gmail.com or call 212-555-0199."


def types_found(config: PresidioConfig, text: str = TEXT) -> set[str]:
    return {span.entity_type for span in PresidioDetector(config).detect(text)}


def test_detects_requested_entities() -> None:
    config = PresidioConfig(
        entities=["PERSON", "ORGANIZATION", "EMAIL_ADDRESS", "PHONE_NUMBER"],
        threshold=0.5,
        thresholds={"PHONE_NUMBER": 0.4},
    )

    assert types_found(config) == {"PERSON", "ORGANIZATION", "EMAIL_ADDRESS", "PHONE_NUMBER"}


def test_unrequested_entities_are_not_returned() -> None:
    assert types_found(PresidioConfig(entities=["EMAIL_ADDRESS"], threshold=0.5)) == {"EMAIL_ADDRESS"}


def test_per_entity_threshold_overrides_global() -> None:
    strict = PresidioConfig(entities=["PHONE_NUMBER"], threshold=0.5)
    relaxed = PresidioConfig(entities=["PHONE_NUMBER"], threshold=0.5, thresholds={"PHONE_NUMBER": 0.4})

    assert types_found(strict) == set()
    assert types_found(relaxed) == {"PHONE_NUMBER"}


def test_unknown_entity_fails_at_construction() -> None:
    with pytest.raises(ValueError, match="NOT_A_THING"):
        PresidioDetector(PresidioConfig(entities=["PERSON", "NOT_A_THING"], threshold=0.5))
