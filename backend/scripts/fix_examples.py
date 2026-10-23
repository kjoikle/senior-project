"""Run multi-turn cases for the detector and vault fixes and write a PASS/FAIL report.

Run from backend/:  .venv/bin/python scripts/fix_examples.py [-o OUTPUT]
Unlike mask_examples.py, the turns of a case share one Vault, so this shows what a
conversation sees across turns. Runs in-process (one PresidioDetector per preset).
"""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path

from privacy_layer.adapters.fakes import FakeDetector
from privacy_layer.adapters.presidio_detector import PresidioDetector
from privacy_layer.adapters.presidio_presets import PRESETS
from privacy_layer.core.ports import Detector
from privacy_layer.core.types import MaskedText
from privacy_layer.core.vault import PLACEHOLDER_PATTERN, Vault
from privacy_layer.steps.masking import mask
from privacy_layer.steps.unmasking import unmask

BACKEND = Path(__file__).resolve().parent.parent


@dataclass
class Case:
    ticket: str
    note: str
    turns: list[str]
    absent: list[str] = field(default_factory=list)  # must not appear in any masked turn (any case)
    present: list[str] = field(default_factory=list)  # must survive masking (no over-masking)
    counts: dict[str, int] = field(default_factory=dict)  # expected vault.entity_counts() entries
    placeholders: int | None = None  # expected distinct placeholders across all turns
    expect: list[str] | None = None  # exact masked text per turn, for deterministic cases
    known_gap: bool = False  # documents an open ticket: reported, not counted as a failure
    preset: str = "default"
    fake: dict[str, str] | None = None  # FakeDetector literals instead of the preset, for exact spans


CASES: list[Case] = [
    # --- DET-1: passport and bank numbers
    Case("DET-1", "passport with context", ["My passport number is 912803456."],
         absent=["912803456"], expect=["My passport number is [US_PASSPORT_1]."]),
    Case("DET-1", "bank account with context", ["My bank account number is 123456789012."],
         absent=["123456789012"], expect=["My bank account number is [US_BANK_NUMBER_1]."]),
    Case("DET-1", "bare numbers without context stay (no false positives)",
         ["Order 912803456 shipped, ref 123456789012."], present=["912803456", "123456789012"]),
    # --- DET-2: usernames and handles
    Case("DET-2", "@handle and u/name", ["Follow me @mayachen92 or u/maya_c on reddit."],
         absent=["mayachen92", "maya_c"], expect=["Follow me [USERNAME_1] or [USERNAME_2] on reddit."]),
    Case("DET-2", "email is not a handle", ["Email me at maya.chen@gmail.com"],
         counts={"USERNAME": 0}, absent=["gmail"]),
    # --- MASK-2: partial overlaps
    Case("MASK-2", "name inside an org name (real NER)", ["I joined the Maya Chen Group last year."],
         absent=["Maya", "Chen"]),
    Case("MASK-2", "partial overlap (fake detector: 'Maya' PERSON, 'a Chen Group' ORG)", ["Maya Chen Group"],
         absent=["May"], fake={"Maya": "PERSON", "a Chen Group": "ORGANIZATION"}),
    # --- MASK-3: partial names and case variants
    Case("MASK-3", "full name, then first name only", ["I'm Maya Chen.", "ask maya about it"],
         absent=["maya"], counts={"PERSON": 1}),
    Case("MASK-3", "first name, then full name (one person, restores to full)",
         ["Maya is my sister.", "Maya Chen is visiting next week."], absent=["maya"], counts={"PERSON": 1}),
    Case("MASK-3", "same message: full then first name", ["Maya Chen is my sister. Maya is visiting next week."],
         absent=["maya"], counts={"PERSON": 1}),
    Case("MASK-3", "two people sharing a first name stay distinct", ["Maya Chen and Maya Patel are cousins."],
         absent=["Chen", "Patel"], counts={"PERSON": 2}),
    Case("MASK-3", "case variants", ["I talked to Alice yesterday.", "alice said hi", "WHERE IS ALICE?"],
         absent=["alice"], counts={"PERSON": 1}),
    # --- MASK-1: known entities re-masked in later turns
    Case("MASK-1", "first name with little context in a later turn",
         ["Priya Patel is my manager.", "tell priya the deadline moved"], absent=["priya"], counts={"PERSON": 1}),
    Case("MASK-1", "possessive in a later turn", ["I'm Maya Chen.", "Maya's car broke down."],
         absent=["maya"], counts={"PERSON": 1}),
    Case("MASK-1", "word containing a known name is left alone",
         ["I'm Maya Chen.", "I bought a chenille sweater."], present=["chenille"]),
    # --- MASK-5: same string under two entity types
    Case("MASK-5", "PERSON in one turn, LOCATION in the next",
         ["Jordan is my best friend.", "I flew to Jordan last week."], absent=["Jordan"], placeholders=1),
    # --- Known gaps (open tickets)
    Case("DET-9", "names that are common words", ["Will and Hope said they will hope for the best."],
         absent=["Will and", "Hope said"], known_gap=True),
    Case("MASK-8", "shared first name resolves to the first person",
         ["Maya Chen and Maya Patel are cousins.", "Maya called."], placeholders=3, known_gap=True),
]


async def _chunks(text: MaskedText, size: int = 3) -> AsyncIterator[MaskedText]:
    for i in range(0, len(text), size):
        yield MaskedText(text[i : i + size])


def restore(masked: MaskedText, vault: Vault) -> str:
    async def collect() -> str:
        return "".join([part async for part in unmask(_chunks(masked), vault)])

    return asyncio.run(collect())


def check(case: Case, masked: list[str], vault: Vault) -> list[tuple[bool, str]]:
    results: list[tuple[bool, str]] = []
    joined = "\n".join(masked).casefold()
    for s in case.absent:
        results.append((s.casefold() not in joined, f"absent  {s!r}"))
    for s in case.present:
        results.append((s in "\n".join(masked), f"present {s!r}"))
    counts = vault.entity_counts()
    for entity_type, n in case.counts.items():
        got = counts.get(entity_type, 0)
        results.append((got == n, f"count   {entity_type} == {n} (got {got})"))
    if case.placeholders is not None:
        got = len({m.group(0) for text in masked for m in PLACEHOLDER_PATTERN.finditer(text)})
        results.append((got == case.placeholders, f"distinct placeholders == {case.placeholders} (got {got})"))
    if case.expect is not None:
        for want, got_text in zip(case.expect, masked):
            results.append((want == got_text, f"exact   {want!r}"))
    return results


def vault_table(masked: list[str], vault: Vault) -> list[str]:
    placeholders = sorted({m.group(0) for text in masked for m in PLACEHOLDER_PATTERN.finditer(text)})
    aliases: dict[str, list[str]] = {}
    for alias, placeholder in vault.aliases().items():
        aliases.setdefault(placeholder, []).append(alias)
    rows = []
    for p in placeholders:
        also = ", ".join(repr(a) for a in sorted(aliases.get(p, [])))
        rows.append(f"    {p:<22} -> {vault.original_for(p)!r}" + (f"   (matches: {also})" if also else ""))
    return rows or ["    (empty)"]


def run_case(n: int, case: Case, detector: Detector) -> tuple[str, bool]:
    vault = Vault()
    source = "fake detector" if case.fake is not None else f"preset: {case.preset}"
    lines = [f"[{n}] {case.ticket} / {case.note}   ({source})" + ("   KNOWN GAP" if case.known_gap else "")]
    masked: list[str] = []
    for i, text in enumerate(case.turns, 1):
        m = mask(text, detector, vault)
        masked.append(m)
        lines.append(f"  turn {i}:  {text}")
        lines.append(f"    masked:   {m}")
        lines.append(f"    restored: {restore(m, vault)}")
    lines.append("  vault:")
    lines.extend(vault_table(masked, vault))
    results = check(case, masked, vault)
    passed = all(ok for ok, _ in results)
    lines.append("  checks:")
    lines.extend(f"    {'PASS' if ok else 'FAIL'}  {desc}" for ok, desc in results)
    verdict = "PASS" if passed else ("FAIL (known gap)" if case.known_gap else "FAIL")
    lines.append(f"  result: {verdict}")
    return "\n".join(lines), passed or case.known_gap


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-o", "--output", type=Path, default=BACKEND / "scripts" / "fix_examples.out.txt")
    args = parser.parse_args()

    detectors = {name: PresidioDetector(PRESETS[name]) for name in sorted({c.preset for c in CASES})}
    outcomes = [
        run_case(i, c, FakeDetector(c.fake) if c.fake is not None else detectors[c.preset])
        for i, c in enumerate(CASES, 1)
    ]

    failures = sum(not ok for _, ok in outcomes)
    gaps = sum(c.known_gap for c in CASES)
    header = (f"fix_examples: {len(CASES)} cases, {failures} failure(s), {gaps} known gap(s) not counted\n"
              f"Turns of a case share one vault. 'restored' is the masked turn echoed back through unmask.\n")
    sep = "\n" + "-" * 78 + "\n"
    args.output.write_text(header + sep + sep.join(block for block, _ in outcomes) + "\n")
    print(f"wrote {args.output} ({len(CASES)} cases, {failures} failures)")


if __name__ == "__main__":
    main()
