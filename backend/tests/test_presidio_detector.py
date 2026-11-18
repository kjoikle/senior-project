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


def test_passport_and_bank_numbers_need_a_context_word() -> None:
    config = PresidioConfig(
        entities=["US_PASSPORT", "US_BANK_NUMBER"],
        threshold=0.5,
        thresholds={"US_PASSPORT": 0.4, "US_BANK_NUMBER": 0.4},
    )

    assert types_found(config, "My passport number is 912803456.") == {"US_PASSPORT"}
    assert types_found(config, "My bank account number is 123456789012.") == {"US_BANK_NUMBER"}
    assert types_found(config, "Order 912803456 shipped, ref 123456789012.") == set()


def test_usernames_are_detected_but_email_domains_are_not() -> None:
    detector = PresidioDetector(PresidioConfig(entities=["USERNAME", "EMAIL_ADDRESS"], threshold=0.5))
    text = "Follow @mayachen92 or u/maya_c, or email maya.chen@gmail.com"

    found = {(s.entity_type, text[s.start : s.end]) for s in detector.detect(text)}

    assert found == {
        ("USERNAME", "@mayachen92"),
        ("USERNAME", "u/maya_c"),
        ("EMAIL_ADDRESS", "maya.chen@gmail.com"),
    }


def test_trf_preset_detects_the_same_types() -> None:
    if not spacy.util.is_package("en_core_web_trf"):
        pytest.skip("spaCy model en_core_web_trf not installed")
    from privacy_layer.adapters.presidio_presets import TRF

    assert {"PERSON", "ORGANIZATION", "EMAIL_ADDRESS", "PHONE_NUMBER"} <= types_found(TRF)


def _gliner_detector() -> PresidioDetector:
    pytest.importorskip("gliner")
    from huggingface_hub import try_to_load_from_cache

    from privacy_layer.adapters.presidio_presets import GLINER

    assert GLINER.gliner is not None
    # Never download in tests: run only when the model is already cached.
    if not isinstance(try_to_load_from_cache(GLINER.gliner.model, "gliner_config.json"), str):
        pytest.skip(f"GLiNER model {GLINER.gliner.model} not in the local Hugging Face cache")
    return PresidioDetector(GLINER)


def test_gliner_preset_detects_the_same_types() -> None:
    found = {span.entity_type for span in _gliner_detector().detect(TEXT)}

    assert {"PERSON", "ORGANIZATION", "EMAIL_ADDRESS", "PHONE_NUMBER"} <= found


def test_gliner_replaces_spacy_ner() -> None:
    names = {type(r).__name__ for r in _gliner_detector()._engine.registry.recognizers}

    assert "GLiNERRecognizer" in names
    assert "SpacyRecognizer" not in names
