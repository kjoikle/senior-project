"""Checks applied to every RiskAnalyzer's output, whatever model produced it.

Models invent quotes, so a finding's quote is kept only if it really appears in
the message. The finding itself stays: not every finding maps to one phrase.
"""

from __future__ import annotations

from privacy_layer.core.types import Finding, MaskedText


def check_quotes(findings: list[Finding], message: MaskedText) -> list[Finding]:
    haystack = message.casefold()
    return [
        f
        if f.quote is None or (f.quote.strip() and f.quote.strip().casefold() in haystack)
        else f.model_copy(update={"quote": None})
        for f in findings
    ]
