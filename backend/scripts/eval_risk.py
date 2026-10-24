"""Score risk presets against labeled messages (scripts/risk_cases.json).

Run from backend/ with Ollama running:
    .venv/bin/python scripts/eval_risk.py [--preset NAME ...] [--model NAME ...] [-v]

Cases are already masked, so this measures the risk model alone, not Presidio.
Per preset it reports:
  category recall   expected categories that got at least one finding
  false positives   negative cases (expect: []) that got any finding
  extra categories  findings in a category the case didn't expect (may still be fair)
  valid quotes      quotes that check_quotes kept (verbatim in the message)
  latency           median and max seconds per message
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from privacy_layer.adapters.ollama_risk import OllamaRiskAnalyzer, RiskConfig
from privacy_layer.adapters.risk_presets import PRESETS
from privacy_layer.core.types import Finding, MaskedText
from privacy_layer.steps.risk import check_quotes

CASES = Path(__file__).resolve().parent / "risk_cases.json"


async def evaluate(name: str, risk: OllamaRiskAnalyzer, cases: list[dict[str, Any]], verbose: bool) -> None:
    expected_total = found = extra = negatives = false_positives = quotes = valid_quotes = errors = 0
    latencies: list[float] = []
    for case in cases:
        message = MaskedText(str(case["text"]))
        expect: set[str] = set(case["expect"])
        start = time.perf_counter()
        try:
            raw = await risk.analyze(message)
        except RuntimeError as e:
            errors += 1
            print(f"  {case['id']}: ERROR {e}")
            continue
        latencies.append(time.perf_counter() - start)
        checked = check_quotes(raw, message)
        got: set[str] = {f.category for f in raw}

        expected_total += len(expect)
        found += len(expect & got)
        extra += len(got - expect)
        if not expect:
            negatives += 1
            false_positives += bool(raw)
        quotes += sum(f.quote is not None for f in raw)
        valid_quotes += sum(f.quote is not None for f in checked)
        if verbose or expect - got or (not expect and raw):
            _show(case, expect, got, checked)

    print(f"\n=== {name} ({risk.config.model}) ===")
    print(f"  category recall   {found}/{expected_total}")
    print(f"  false positives   {false_positives}/{negatives} negatives")
    print(f"  extra categories  {extra}")
    print(f"  valid quotes      {valid_quotes}/{quotes}")
    if latencies:
        print(f"  latency           median {statistics.median(latencies):.1f}s, max {max(latencies):.1f}s")
    if errors:
        print(f"  errors            {errors}")


def _show(case: dict[str, Any], expect: set[str], got: set[str], findings: list[Finding]) -> None:
    missing = ", ".join(sorted(expect - got)) or "-"
    print(f"  {case['id']}: missing [{missing}], got [{', '.join(sorted(got)) or '-'}]")
    for f in findings:
        quote = f" {f.quote!r}" if f.quote else ""
        print(f"      {f.severity:<6} {f.category}{quote}: {f.description}")


def main(presets: list[str], models: list[str], verbose: bool) -> int:
    cases = json.loads(CASES.read_text())
    analyzers = [(name, OllamaRiskAnalyzer(PRESETS[name])) for name in presets]
    analyzers += [(model, OllamaRiskAnalyzer(RiskConfig(model=model))) for model in models]
    for name, risk in analyzers:
        print(f"\nrunning {name} on {len(cases)} cases...")
        asyncio.run(evaluate(name, risk, cases, verbose))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--preset", choices=sorted(PRESETS), action="append", default=[])
    parser.add_argument("--model", action="append", default=[])
    parser.add_argument("-v", "--verbose", action="store_true", help="show every case, not just misses")
    args = parser.parse_args()
    presets = args.preset or ([] if args.model else sorted(PRESETS))
    sys.exit(main(presets, args.model, args.verbose))
