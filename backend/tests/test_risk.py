"""Checks applied to every RiskAnalyzer's output (steps/risk.py)."""

from __future__ import annotations

from privacy_layer.core.types import Finding, MaskedText
from privacy_layer.steps.risk import check_quotes

MESSAGE = MaskedText("I'm an ICU nurse at [ORGANIZATION_1] and work nights.")


def finding(quote: str | None) -> Finding:
    return Finding(category="quasi_identifier", description="job", quote=quote)


def test_verbatim_quote_is_kept_ignoring_case() -> None:
    [checked] = check_quotes([finding("icu Nurse")], MESSAGE)
    assert checked.quote == "icu Nurse"


def test_invented_quote_is_dropped_but_the_finding_stays() -> None:
    [checked] = check_quotes([finding("registered nurse")], MESSAGE)
    assert checked.quote is None
    assert checked.description == "job"


def test_blank_quote_is_dropped() -> None:
    [checked] = check_quotes([finding("   ")], MESSAGE)
    assert checked.quote is None


def test_finding_without_quote_is_unchanged() -> None:
    assert check_quotes([finding(None)], MESSAGE) == [finding(None)]
