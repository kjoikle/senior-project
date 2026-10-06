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

    assert masked == "May[ORGANIZATION_1]"
