from __future__ import annotations

from privacy_layer.adapters.fakes import FakeDetector
from privacy_layer.core.vault import Vault
from privacy_layer.steps.masking import mask


def test_longest_overlapping_span_wins() -> None:
    # The URL starts later but sits inside the email; it must not split it.
    detector = FakeDetector({"acme.com": "URL", "john@acme.com": "EMAIL_ADDRESS"})

    masked = mask("Write to john@acme.com today", detector, Vault())

    assert masked == "Write to [EMAIL_ADDRESS_1] today"


def test_longer_span_wins_even_if_it_starts_later() -> None:
    detector = FakeDetector({"Maya": "PERSON", "a Chen Group": "ORGANIZATION"})

    masked = mask("Maya Chen Group", detector, Vault())

    # The partial overlap is merged, so no "May" is left in clear text.
    assert masked == "[ORGANIZATION_1]"


def test_known_entity_is_masked_when_the_detector_misses_it() -> None:
    vault = Vault()
    mask("I'm Maya Chen", FakeDetector({"Maya Chen": "PERSON"}), vault)

    masked = mask("ask maya, or MAYA CHEN, about it", FakeDetector({}), vault)

    assert masked == "ask [PERSON_1], or [PERSON_1], about it"


def test_known_entity_matches_whole_words_only() -> None:
    vault = Vault()
    mask("I'm Maya Chen", FakeDetector({"Maya Chen": "PERSON"}), vault)

    masked = mask("Maya's chenille sweater", FakeDetector({}), vault)

    assert masked == "[PERSON_1]'s chenille sweater"


def test_known_entity_merges_with_a_detected_span() -> None:
    vault = Vault()
    mask("Maya is here", FakeDetector({"Maya": "PERSON"}), vault)

    masked = mask("Maya Chen is here", FakeDetector({"Maya Chen": "PERSON"}), vault)

    assert masked == "[PERSON_1] is here"
    assert vault.original_for("[PERSON_1]") == "Maya Chen"
