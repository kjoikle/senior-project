"""Run a batch of example texts through the try_mask CLI and write a readable report.

Run from backend/:  .venv/bin/python scripts/mask_examples.py [-o OUTPUT]
Each example is a separate `python -m privacy_layer.try_mask` call (about 2s each, run in parallel).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent

# (category, note, preset, text)
EXAMPLES: list[tuple[str, str, str, str]] = [
    # --- Basics
    ("basic", "name + city", "default", "Hi, I'm Maya Chen and I live in Boston."),
    ("basic", "several people", "default", "Maya Chen and Jordan Lee met with Priya Patel on Monday."),
    ("basic", "everything at once", "default",
     "I'm Maya Chen, a nurse at Mercy Hospital in Portland. Email maya.chen@gmail.com or call 212-555-0199."),
    # --- Names
    ("names", "repeated name in one message (stable placeholder?)", "default",
     "Maya Chen called me. Later, Maya Chen called again."),
    ("names", "full name then first name only", "default", "Maya Chen is my sister. Maya is visiting next week."),
    ("names", "first name only, little context", "default", "ask maya about it"),
    ("names", "lowercase full name", "default", "i talked to maya chen yesterday"),
    ("names", "ALL CAPS", "default", "MAYA CHEN LIVES IN BOSTON"),
    ("names", "possessive", "default", "Maya's car broke down outside Jordan's house."),
    ("names", "title + hyphenated surname", "default", "Dr. Maya Chen-Rodriguez will see you now."),
    ("names", "names that are common words", "default", "Will and Hope said they will hope for the best."),
    ("names", "same string, two meanings", "default", "Jordan flew to Jordan last week."),
    ("names", "non-ASCII names", "default", "José García and Zoë Müller moved to São Paulo."),
    ("names", "non-Latin script", "default", "My coworker 王伟 lives in 北京."),
    ("names", "emoji next to entity", "default", "Maya 👋 lives in Boston 🏙️ now"),
    ("names", "username / handle", "default", "Follow me @mayachen92 or u/maya_c on reddit."),
    # --- Organizations / groups
    ("orgs", "employer", "default", "I work at Microsoft on the Azure team."),
    ("orgs", "AI assistant names (false positives?)", "default", "Ask Claude or ChatGPT to summarize this."),
    ("orgs", "partial overlap: name inside org name", "default", "I joined the Maya Chen Group last year."),
    ("orgs", "NRP: religion, politics, nationality", "default",
     "As a Muslim Democrat from a Mexican family, I feel out of place."),
    # --- Contact info
    ("contact", "email (URL overlaps the domain)", "default", "Email me at maya.chen@gmail.com"),
    ("contact", "URL with name in path", "default", "See https://example.com/users/maya-chen?id=42"),
    ("contact", "bare domain", "default", "my site is mayachen.dev"),
    ("contact", "phone, with context word", "default", "Call me at 212-555-0199."),
    ("contact", "phone, no context", "default", "212-555-0199"),
    ("contact", "phone, several formats", "default", "(212) 555-0199, +1 212 555 0199, 212.555.0199"),
    ("contact", "international phone", "default", "My UK number is +44 20 7946 0958."),
    ("contact", "street address", "default", "I live at 412 Alder St, Apt 3B, Portland, OR 97201."),
    ("contact", "IP addresses (v4 + v6)", "default", "Server at 192.168.1.10 and 2001:db8::1"),
    # --- Government / financial IDs
    ("ids", "SSN with context", "default", "My social security number is 536-90-4399."),
    ("ids", "SSN without context", "default", "536-90-4399"),
    ("ids", "known-invalid SSN (Presidio rejects it)", "default", "My SSN is 078-05-1120."),
    ("ids", "credit card (valid Luhn)", "default", "Card 4111 1111 1111 1111 exp 12/27"),
    ("ids", "credit card (invalid Luhn)", "default", "Card 4111 1111 1111 1112"),
    ("ids", "IBAN", "default", "Wire it to GB82 WEST 1234 5698 7654 32."),
    ("ids", "passport", "default", "My passport number is 912803456."),
    ("ids", "driver's license", "default", "Driver's license D1234567, state WA."),
    ("ids", "bank account", "default", "My bank account number is 123456789012."),
    # --- Not covered by DEFAULT
    ("not covered", "dates (DATE_TIME excluded)", "default", "My birthday is March 3, 1994."),
    ("not covered", "health info (no entity type)", "default", "I was diagnosed with HIV last spring."),
    ("not covered", "age + job + city (quasi-identifiers)", "default",
     "I'm a 34-year-old night-shift ICU nurse in Duluth."),
    # --- Presets
    ("presets", "dates under high_recall", "high_recall", "My birthday is March 3, 1994."),
    ("presets", "vague time words under high_recall", "high_recall", "Yesterday at night I worked a week of 9am shifts."),
    ("presets", "everything at once under high_recall", "high_recall",
     "I'm Maya Chen, a nurse at Mercy Hospital in Portland. Email maya.chen@gmail.com or call 212-555-0199."),
    # --- Text shape / placeholder edge cases
    ("shape", "empty string", "default", ""),
    ("shape", "whitespace only", "default", "   \n\t "),
    ("shape", "no PII", "default", "What's a good recipe for banana bread?"),
    ("shape", "multiline", "default", "Dear Maya,\n\nPlease send the report to Jordan Lee.\n\nThanks,\nPriya"),
    ("shape", "code snippet", "default", 'user = {"name": "Maya Chen", "email": "maya@x.com", "ip": "10.0.0.1"}'),
    ("shape", "brackets that aren't placeholders", "default", "arr[0] = Maya; see [note] and [unclosed"),
    ("shape", "user text contains a placeholder literal", "default",
     "The template uses [PERSON_1]. Maya Chen wrote it."),
    ("shape", "placeholder-like but lowercase", "default", "Use [person_1] for Maya Chen."),
]


def run(preset: str, text: str) -> str:
    result = subprocess.run(
        [sys.executable, "-m", "privacy_layer.try_mask", "--preset", preset, text],
        cwd=BACKEND, capture_output=True, text=True,
    )
    return result.stdout + result.stderr


def indent(text: str, prefix: str) -> str:
    return "\n".join(prefix + line for line in text.split("\n"))


def show(text: str) -> str:
    # repr for strings whose whitespace would be invisible
    return repr(text) if not text.strip() else text


def format_example(n: int, example: tuple[str, str, str, str], output: str) -> str:
    category, note, preset, text = example
    masked = re.search(r"^masked:   (.*?)\nrestored: ", output, re.S | re.M)
    restored = re.search(r"^restored: (.*?)\nround trip: ", output, re.S | re.M)
    spans = re.search(r"^spans \(before overlap resolution\):\n(.*?)(?=^masked:)", output, re.S | re.M)
    trip = re.search(r"^round trip: (\w+)", output, re.M)

    lines = [f"[{n}] {category} / {note}   (preset: {preset})"]
    if masked is None or trip is None:
        lines.append("  CLI FAILED:")
        lines.append(indent(output.rstrip(), "    "))
        return "\n".join(lines)

    lines.append(indent(show(text), "    "))
    lines.append("  -->")
    lines.append(indent(show(masked.group(1)), "    "))
    span_text = spans.group(1).rstrip() if spans else ""
    lines.append("  spans (type, score, text), before overlap resolution:")
    lines.append(span_text if span_text else "    (none)")
    lines.append(f"  round trip: {trip.group(1)}")
    if trip.group(1) != "OK" and restored is not None:
        lines.append("  restored:")
        lines.append(indent(restored.group(1), "    "))
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-o", "--output", type=Path, default=BACKEND / "scripts" / "mask_examples.out.txt")
    parser.add_argument("-j", "--jobs", type=int, default=6)
    args = parser.parse_args()

    with ThreadPoolExecutor(args.jobs) as pool:
        outputs = list(pool.map(lambda ex: run(ex[2], ex[3]), EXAMPLES))

    blocks = [format_example(i, ex, out) for i, (ex, out) in enumerate(zip(EXAMPLES, outputs), 1)]
    mismatches = sum("round trip: OK" not in b for b in blocks)
    header = (f"try_mask examples: {len(EXAMPLES)} run, {mismatches} round-trip mismatch/failure(s)\n"
              f"Format: original --> masked, then every span the detector returned (overlaps not yet resolved).\n")
    sep = "\n" + "-" * 78 + "\n"
    args.output.write_text(header + sep + sep.join(blocks) + "\n")
    print(f"wrote {args.output} ({len(EXAMPLES)} examples, {mismatches} mismatches)")


if __name__ == "__main__":
    main()
