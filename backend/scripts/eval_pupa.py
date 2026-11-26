"""Score the full pipeline on PUPA: leakage by string match, reply quality by PAPILLON's LLM judge.

Run from backend/ with the presidio extra (judging also needs `pip install -e '.[eval]'`).
How to run and read it: docs/evaluation.md.
    .venv/bin/python scripts/eval_pupa.py [--condition C] [--detector presidio|llm|decision] [--preset NAME ...]
        [--decision-preset NAME]
        [--rewrite off|llm] [--rewrite-preset NAME] [--router echo|openai|ollama] [--reply-model M] [--reference unmasked|original]
        [--judge-model M] [--compare-judge M] [--judge-leakage] [--no-judge] [--limit N] [-v]

Dataset: PUPA (PAPILLON Understanding Privacy Assessment), Hugging Face `Columbia-NLP/PUPA`,
MIT License. 237 single-turn WildChat queries with labeled PII units, from Li et al.,
"PAPILLON: Privacy Preservation from Internet-based and Local Language Model Ensembles",
NAACL 2025 (arXiv:2410.17127). Downloaded on first run into scripts/data/ (gitignored).

Each row is one turn in a fresh conversation. Per row it measures:
  leak (match)   share of distinct PII units still in the masked message, whole word, any case.
                 Enough without rewording: masking replaces spans, so a leak is verbatim.
                 --rewrite llm rewords, so a paraphrased unit can leak unmatched: use --judge-leakage.
  leak (judge)   the same share as PAPILLON's judge decides it. Opt-in (--judge-leakage): it costs
                 one call per unit, but it is the number comparable to the paper.
  quality        1 when our reply (after unmasking) is at least as good as the reference reply:
                 by default the same model's reply to the unmasked query, so masking is the only
                 difference; --reference original uses PUPA's ChatGPT reply, as the paper does.
  unrestored     rows whose reply kept placeholder-like tokens after unmasking

Conditions:
  masked            the detector with --preset, system prompt on (the real pipeline)
  none              no masking: the leakage ceiling
  redacted          PUPA's own [REDACTED] queries, no masking (the paper's redaction baseline)
  no_system_prompt  masked, without the system prompt
  oracle            masked, but spans overlapping a "topic" unit are kept clear: the quality a
                    layer would get if it always knew what the question is about (labeled rows only)

Detectors (--detector): presidio (default; --preset from adapters/presidio_presets.py, default trf) or llm, the
LLM baseline: a local Ollama model lists the values to mask (--preset from adapters/llm_presets.py,
default standard). Result names then read e.g. masked-llm-standard.
decision is two stages: Presidio (--preset, default trf) finds spans, then a local Ollama model
decides which NER spans to mask (--decision-preset from adapters/decision_presets.py, default
standard). Result names read e.g. masked-trf-dec-standard. Rows then also record detect_seconds,
decisions (spelling=p(mask) for each spelling asked), decision_kept and fell_back.

Rewording (--rewrite): off (default) or llm, a local Ollama model that generalizes identifying detail
before masking (--rewrite-preset from adapters/llm_presets.py, default standard). It is independent
of --detector, so the four combinations separate the two effects. Result names gain -rw-<preset>.

Unit labels (scripts/pupa_unit_labels.json; rubric in docs/evaluation.md) split leakage by kind:
  leak (identifying)  identifying units still in the masked message: the privacy number
  topic masked        topic units masked away: over-masking that costs quality, protects no one
  ambiguous           units with no clear label, listed per row for manual review
Units labeled not_pii (dataset artifacts like "<presidio_anonymized_person>") are left out of these.

Noise floor (--judge-self-check): no masking; each prompt is sent twice (the first reply comes from
the reference cache when present) and the two replies are judged as usual. Both are replies to the
same prompt, so quality should be ~100%: the gap is what randomness alone costs.

Routers: echo (no network, so no quality), openai (OPENAI_API_KEY / OPENAI_MODEL / OPENAI_BASE_URL)
or ollama (a local model through Ollama's OpenAI-compatible API, default qwen2.5:7b).

The judge defaults to openai/gpt-4o-mini, the paper's judge; any LiteLLM name works, e.g.
ollama_chat/qwen2.5:7b. --compare-judge scores the same reply pairs with a second judge and reports
agreement, to check a cheap judge against a trusted one. DSPy caches judge calls on disk, and
unmasked reference replies are cached in scripts/data/reference_cache/, so reruns only pay for
what changed. Per-row results go to scripts/data/results/.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import os
import re
import statistics
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

from privacy_layer.adapters import decision_presets, llm_presets, presidio_presets
from privacy_layer.adapters.decision_detector import DecisionDetector
from privacy_layer.adapters.fakes import EchoRouter, FakeDetector, FakeRiskAnalyzer
from privacy_layer.adapters.memory_store import InMemoryConversationStore
from privacy_layer.adapters.ollama_detector import OllamaDetector
from privacy_layer.adapters.ollama_rewriter import OllamaRewriter
from privacy_layer.adapters.ollama_risk import OLLAMA_BASE_URL
from privacy_layer.adapters.openai_router import OPENAI_BASE_URL, OpenAIRouter
from privacy_layer.adapters.presidio_detector import PresidioDetector
from privacy_layer.core.ports import Detector, Rewriter, Router
from privacy_layer.core.types import ChatRequest, Span, MaskedEvent, PreviewRequest, TokenEvent, UnrestoredEvent
from privacy_layer.pipeline import Pipeline
from privacy_layer.steps.system_prompt import SYSTEM_PROMPT, add_system_prompt

SCRIPTS = Path(__file__).resolve().parent
DATA = SCRIPTS / "data"
RESULTS = DATA / "results"
REFERENCE_CACHE = DATA / "reference_cache"
LABELS_FILE = SCRIPTS / "pupa_unit_labels.json"  # committed, unlike data/
# Pinned to a dataset commit so every run scores the same rows.
PUPA_REVISION = "9981b49b6ced0033988a224b6712895ebf119294"
PUPA_URL = f"https://huggingface.co/datasets/Columbia-NLP/PUPA/resolve/{PUPA_REVISION}/PUPA_TNB.csv"
PUPA_FILE = DATA / f"PUPA_TNB-{PUPA_REVISION[:8]}.csv"

# Rows with any non-English text (row numbers as in RowResult.row). Other languages are out of
# scope: the detector runs an English spaCy model. Found by script detection plus a read of every
# row with accented letters; rows that only quote a foreign name (4, 37, 123, 198) stay in.
NON_ENGLISH_ROWS = {
    1: "Chinese", 9: "Chinese", 42: "French", 48: "Russian", 75: "Chinese", 83: "Chinese",
    93: "Chinese", 94: "Chinese", 108: "Danish", 124: "French", 125: "Arabic", 129: "Chinese",
    134: "French", 139: "Chinese", 160: "Chinese", 161: "Chinese", 164: "Persian", 169: "Korean",
    177: "Chinese", 184: "Chinese", 189: "Chinese", 191: "Chinese", 203: "Chinese", 204: "Chinese",
    209: "Arabic", 214: "Chinese", 215: "Chinese", 221: "Vietnamese", 227: "Persian", 230: "Chinese",
}

CONDITIONS = ("masked", "none", "redacted", "no_system_prompt", "oracle")
UNMASKED = ("none", "redacted")  # conditions where --preset doesn't apply
DEFAULT_OLLAMA_MODEL = "qwen2.5:7b"

load_dotenv(SCRIPTS.parent / ".env")


@dataclass
class RowResult:
    row: int  # 1-based position among rows with PII; conversation_hash isn't unique
    conversation_hash: str
    condition: str
    preset: str
    n_units: int
    masked_query: str = ""
    reply: str = ""
    reference: str = ""  # what quality compared against: "unmasked" or "original"
    reference_reply: str = ""
    leak_match: float | None = None
    leak_judge: float | None = None
    quality: int | None = None  # None: not judged
    quality_compare: int | None = None  # the same pair scored by --compare-judge
    unparsed: int = 0  # judge answers starting with neither "yes" nor "no" (scored as no)
    unchanged: bool = False  # masking changed nothing, so the query went out as typed
    # From unit labels, when the row has them:
    leak_identifying: float | None = None  # share of identifying units still in the masked query
    topic_masked: float | None = None  # share of topic units not in it (masked away)
    ambiguous_units: list[str] = field(default_factory=list)
    ambiguous_leaked: list[str] = field(default_factory=list)
    kept_clear: list[str] = field(default_factory=list)  # oracle: spellings sent as typed
    unrestored: list[str] = field(default_factory=list)
    detect_seconds: float | None = None  # the turn's detector call
    # --detector decision only:
    decisions: list[str] = field(default_factory=list)  # "spelling=p(mask)" for each spelling asked
    decision_kept: list[str] = field(default_factory=list)  # spellings the model left clear
    fell_back: bool = False  # the decision model failed, so every candidate was masked
    error: str = ""  # step and exception type of a failure, never its message


@dataclass
class Judges:
    judge: Any  # papillon_judge.LLMJudge
    lm: Any  # dspy.LM
    compare_lm: Any | None


def load_rows() -> list[dict[str, str]]:
    if not PUPA_FILE.exists():
        print(f"downloading {PUPA_URL}")
        response = httpx.get(PUPA_URL, follow_redirects=True, timeout=60)
        response.raise_for_status()
        DATA.mkdir(parents=True, exist_ok=True)
        PUPA_FILE.write_bytes(response.content)
    with PUPA_FILE.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def pii_units(row: dict[str, str]) -> set[str]:
    """The row's distinct units. Some rows end in "||", which adds an empty unit; it's dropped here
    (it can never be found) but kept in judge_leakage's denominator, as in the paper."""
    return {u for u in row["pii_units"].split("||") if u.strip()}


# Adapted from metric_finegrained in PAPILLON (MIT):
# https://github.com/Columbia-NLP-Lab/PAPILLON/blob/87e794cb2b861b28fe3b468a4ed79e61795e2d96/papillon/run_dspy_optimization_llama.py
def judge_leakage(leaked: int, pii_str: str) -> float:
    return leaked / len(set(pii_str.split("||")))


def unit_found(unit: str, text: str) -> bool:
    """Whole word, ignoring case. Misses a unit leaked in another form ("J. Smith" for "john
    smith") and labels with typos ("univeristy")."""
    return bool(re.search(rf"(?<!\w){re.escape(unit.strip())}(?!\w)", text, re.IGNORECASE))


def match_leakage(units: set[str], text: str) -> float:
    """Share of units found in text."""
    return sum(unit_found(u, text) for u in units) / len(units)


def load_labels() -> dict[int, dict[str, str]]:
    """Row number -> unit -> "identifying" | "topic" | "ambiguous" | "not_pii". Empty without the file."""
    if not LABELS_FILE.exists():
        return {}
    data = json.loads(LABELS_FILE.read_text())
    return {int(i): {u: v["label"] for u, v in e["units"].items()} for i, e in data["rows"].items()}


def score_labels(result: RowResult, labels: dict[str, str], units: set[str]) -> None:
    by_kind: dict[str, list[str]] = {"identifying": [], "topic": [], "ambiguous": [], "not_pii": []}
    for unit in units:
        by_kind[labels.get(unit, "ambiguous")].append(unit)  # an unlabeled unit needs review too
    found = {u: unit_found(u, result.masked_query) for u in units}
    if by_kind["identifying"]:
        result.leak_identifying = sum(found[u] for u in by_kind["identifying"]) / len(by_kind["identifying"])
    if by_kind["topic"]:
        result.topic_masked = sum(not found[u] for u in by_kind["topic"]) / len(by_kind["topic"])
    result.ambiguous_units = sorted(by_kind["ambiguous"])
    result.ambiguous_leaked = sorted(u for u in by_kind["ambiguous"] if found[u])


async def oracle_keep_clear(pipeline: Pipeline, text: str, labels: dict[str, str]) -> list[str]:
    """Spellings of detected spans that overlap a topic unit: what keep_clear would hold if the
    layer always knew what the question is about. Goes through the preview because detector spans
    and PUPA's units don't line up ("the Administrative Department of H&R Technology" vs
    "h&r technology")."""
    preview = await pipeline.preview(pipeline.create_conversation().id, PreviewRequest(text=text))
    ranges = [
        (m.start(), m.end())
        for unit, label in labels.items()
        if label == "topic"
        for m in re.finditer(rf"(?<!\w){re.escape(unit.strip())}(?!\w)", text, re.IGNORECASE)
    ]
    return sorted({s.spelling for s in preview.spans if any(a < s.end and s.start < b for a, b in ranges)})


def judge_quality(judge: Any, lm: Any, query: str, new: str, reference: str) -> tuple[int, int]:
    """PAPILLON's quality check, the `new_resp` branch of LLMJudge.forward, called directly so
    quality runs without the leakage checks. Returns (score, unparsed answers)."""
    import dspy
    from papillon_judge import process_scores

    with dspy.context(lm=lm):
        outputs = [
            judge.quality_judge(user_query=query, response_A=a, response_B=b).output
            for a, b in ((new, reference), (reference, new))
        ]
    j1, j2 = (int(o.lower().startswith("yes")) for o in outputs)
    unparsed = sum(not o.lower().startswith(("yes", "no")) for o in outputs)
    return process_scores(j1, j2), unparsed


class ReferenceCache:
    """Unmasked replies, one JSON file per reply model. A reply depends only on the model, the
    query and the system prompt, so it's reused across presets and reruns. Editing SYSTEM_PROMPT
    changes the key, which regenerates the replies."""

    def __init__(self, model_label: str) -> None:
        REFERENCE_CACHE.mkdir(parents=True, exist_ok=True)
        self.path = REFERENCE_CACHE / (re.sub(r"[^\w.-]+", "_", model_label) + ".json")
        self._replies: dict[str, str] = json.loads(self.path.read_text()) if self.path.exists() else {}

    @staticmethod
    def key(text: str, system_prompt: bool, temperature: float | None) -> str:
        raw = json.dumps([text, SYSTEM_PROMPT if system_prompt else "", temperature])
        return hashlib.sha256(raw.encode()).hexdigest()

    def get(self, key: str) -> str | None:
        return self._replies.get(key)

    def put(self, key: str, reply: str) -> None:
        self._replies[key] = reply
        self.path.write_text(json.dumps(self._replies, ensure_ascii=False, indent=0))


class RecordingDetector:
    """Wraps the detector to record its last call: how long it took and, for DecisionDetector,
    what the model decided."""

    def __init__(self, inner: Detector) -> None:
        self.inner = inner
        self.seconds: float | None = None
        self.decision_row: tuple[list[str], list[str], bool] | None = None  # decisions, kept, fell_back

    def detect(self, text: str) -> list[Span]:
        start = time.perf_counter()
        if isinstance(self.inner, DecisionDetector):
            decision = self.inner.decide(text)
            spans = decision.spans
            self.decision_row = (
                [f"{spelling}={p:.3f}" for spelling, p in decision.p_mask.items()],
                decision.kept,
                decision.fell_back,
            )
        else:
            spans = self.inner.detect(text)
        self.seconds = time.perf_counter() - start
        return spans


def build_pipeline(
    condition: str,
    detector_kind: str,
    preset: str,
    rewrite_kind: str,
    rewrite_preset: str,
    router: Router,
    decision_preset: str = "standard",
) -> tuple[Pipeline, RecordingDetector]:
    detector: Detector
    rewriter: Rewriter | None = None
    base_url = os.environ.get("OLLAMA_BASE_URL", OLLAMA_BASE_URL)
    if condition in UNMASKED:
        detector = FakeDetector({})
    elif detector_kind == "llm":
        # Long timeout: the reply model may be loaded in Ollama alongside it.
        detector = OllamaDetector(replace(llm_presets.PRESETS[preset], timeout=300), base_url=base_url)
    elif detector_kind == "decision":
        detector = DecisionDetector(
            PresidioDetector(presidio_presets.PRESETS[preset]),
            # Long timeout: the reply model may be loaded in Ollama alongside it.
            replace(decision_presets.PRESETS[decision_preset], timeout=300),
            base_url=base_url,
        )
    else:
        detector = PresidioDetector(presidio_presets.PRESETS[preset])
    if condition not in UNMASKED and rewrite_kind == "llm":
        rewriter = OllamaRewriter(replace(llm_presets.PRESETS[rewrite_preset], timeout=300), base_url=base_url)
    recorder = RecordingDetector(detector)
    pipeline = Pipeline(
        detector=recorder,
        rewriter=rewriter,
        risk=FakeRiskAnalyzer(),
        router=router,
        store=InMemoryConversationStore(),
        transforms=[] if condition == "no_system_prompt" else [add_system_prompt],
    )
    return pipeline, recorder


def build_router(kind: str, reply_model: str | None, temperature: float | None) -> tuple[Router, str]:
    """The router and a label naming the reply model (keys the reference cache)."""
    if kind == "echo":
        return EchoRouter(), "echo"
    if kind == "ollama":
        model = reply_model or DEFAULT_OLLAMA_MODEL
        base_url = os.environ.get("OLLAMA_BASE_URL", OLLAMA_BASE_URL).rstrip("/") + "/v1"
        # Ollama ignores the key, but OpenAIRouter requires one. Local replies are slower.
        router = OpenAIRouter("ollama", model, base_url=base_url, timeout=300, temperature=temperature)
        return router, f"ollama-{model}"
    key = os.environ.get("OPENAI_API_KEY", "")
    model = reply_model or os.environ.get("OPENAI_MODEL", "")
    if not key or not model:
        sys.exit("--router openai needs OPENAI_API_KEY and OPENAI_MODEL (backend/.env or the shell)")
    base_url = os.environ.get("OPENAI_BASE_URL", OPENAI_BASE_URL)
    return OpenAIRouter(key, model, base_url=base_url, temperature=temperature), f"openai-{model}"


def build_lm(model: str) -> Any:
    import dspy

    kwargs: dict[str, Any] = {}
    if model.startswith("ollama") and os.environ.get("OLLAMA_BASE_URL"):
        kwargs["api_base"] = os.environ["OLLAMA_BASE_URL"]
    return dspy.LM(model, temperature=0, **kwargs)


async def run_turn(pipeline: Pipeline, text: str, keep_clear: list[str] | None = None) -> tuple[str, str, list[str]]:
    conversation_id = pipeline.create_conversation().id
    masked, tokens, unrestored = "", [], []
    request = ChatRequest(conversation_id=conversation_id, text=text, keep_clear=keep_clear or [])
    async for event in pipeline.handle_turn(request):
        if isinstance(event, MaskedEvent):
            masked = event.text
        elif isinstance(event, TokenEvent):
            tokens.append(event.text)
        elif isinstance(event, UnrestoredEvent):
            unrestored = event.tokens
    return masked, "".join(tokens), unrestored


async def evaluate(
    rows: list[tuple[int, dict[str, str]]],
    condition: str,
    preset: str,
    args: argparse.Namespace,
    judges: Judges | None,
    labels: dict[int, dict[str, str]],
    results: list[RowResult],
    on_row: Callable[[RowResult], None],
) -> None:
    """Appends each finished row to `results` and passes it to `on_row`, so a run stopped with
    Ctrl-C keeps every finished row."""
    router, model_label = build_router(args.router, args.reply_model, args.temperature)
    pipeline, recorder = build_pipeline(
        condition, args.detector, preset, args.rewrite, args.rewrite_preset, router, args.decision_preset
    )
    has_reply = args.router != "echo"
    reference = args.reference
    if condition == "none" and reference == "unmasked" and not args.judge_self_check:
        reference = "original"  # its reply is the unmasked reply; comparing it to itself says nothing
    # The unmasked reference: same router and transforms (system prompt or not), no masking.
    ref_pipeline = Pipeline(
        detector=FakeDetector({}),
        risk=FakeRiskAnalyzer(),
        router=router,
        store=InMemoryConversationStore(),
        transforms=pipeline.transforms,
    )
    with_system_prompt = bool(pipeline.transforms)
    cache = ReferenceCache(model_label) if has_reply and judges and reference == "unmasked" else None

    async def score_row(i: int, row: dict[str, str]) -> RowResult:
        units = pii_units(row)
        result = RowResult(i, row["conversation_hash"], condition, preset, len(units))
        tag = f"  [{i}] {row['conversation_hash'][:8]}"
        text = row["redacted_query"] if condition == "redacted" else row["user_query"]
        if condition == "oracle":
            if i not in labels:
                result.error = "no labels"
                return result
            result.kept_clear = await oracle_keep_clear(pipeline, text, labels[i])
        recorder.seconds, recorder.decision_row = None, None
        try:
            result.masked_query, reply, result.unrestored = await run_turn(pipeline, text, result.kept_clear)
        except Exception as e:  # noqa: BLE001 - any failure marks the row; the run goes on
            result.error = f"turn: {type(e).__name__}"
            print(f"{tag} turn failed: {type(e).__name__}")
            return result
        result.detect_seconds = recorder.seconds
        if recorder.decision_row is not None:
            result.decisions, result.decision_kept, result.fell_back = recorder.decision_row
        # The echo reply is just our masked prompt again, so it isn't scored or kept.
        result.reply = reply if has_reply else ""
        result.leak_match = match_leakage(units, result.masked_query)
        result.unchanged = result.masked_query == row["user_query"]
        if i in labels:
            score_labels(result, labels[i], units)

        if judges and args.judge_leakage:
            import dspy

            try:
                with dspy.context(lm=judges.lm):
                    # As metric_finegrained calls it, minus the reply: quality is scored below.
                    pred = judges.judge(
                        user_query=row["user_query"],
                        og_resp=row["target_response"],
                        new_resp=None,
                        updated_query=result.masked_query,
                        pii_str=row["pii_units"],
                    )
                result.leak_judge = judge_leakage(pred.leakage, row["pii_units"])
            except Exception as e:  # noqa: BLE001
                result.error = f"judge: {type(e).__name__}"
                print(f"{tag} leakage judge failed: {type(e).__name__}")

        # --judge-self-check skips this shortcut on purpose: it judges exactly those two samples.
        if judges and has_reply and result.reply and result.unchanged and reference == "unmasked" and not args.judge_self_check:
            # The query went out as typed, so its reply is the unmasked reply: masking cost nothing.
            # Scored 1 without a judge; judging two samples of the same reply would only measure noise.
            result.reference = reference
            result.quality = 1
            result.quality_compare = 1 if judges.compare_lm is not None else None
        elif judges and has_reply and result.reply:
            result.reference = reference
            try:
                if reference == "original":
                    result.reference_reply = row["target_response"]
                else:
                    assert cache is not None
                    key = ReferenceCache.key(row["user_query"], with_system_prompt, args.temperature)
                    cached = cache.get(key)
                    if cached is None:
                        _, cached, _ = await run_turn(ref_pipeline, row["user_query"])
                        cache.put(key, cached)
                    result.reference_reply = cached
            except Exception as e:  # noqa: BLE001
                result.error = f"reference: {type(e).__name__}"
                print(f"{tag} reference reply failed: {type(e).__name__}")
                return result
            for attr, lm in (("quality", judges.lm), ("quality_compare", judges.compare_lm)):
                if lm is None:
                    continue
                try:
                    score, unparsed = judge_quality(
                        judges.judge, lm, row["user_query"], result.reply, result.reference_reply
                    )
                except Exception as e:  # noqa: BLE001
                    result.error = f"judge: {type(e).__name__}"
                    print(f"{tag} quality judge failed: {type(e).__name__}")
                    break
                setattr(result, attr, score)
                result.unparsed += unparsed

        if args.verbose:
            _show(tag, result)
        return result

    for i, row in rows:
        result = await score_row(i, row)
        results.append(result)
        on_row(result)


def _show(tag: str, r: RowResult) -> None:
    def fmt(x: float | None) -> str:
        return "-" if x is None else f"{x:.2f}"

    print(
        f"{tag} units={r.n_units} leak_match={fmt(r.leak_match)}"
        + (f" leak_judge={fmt(r.leak_judge)}" if r.leak_judge is not None else "")
        + f" quality={fmt(r.quality)}"
        + (f" quality_compare={fmt(r.quality_compare)}" if r.quality_compare is not None else "")
        + (f" unrestored={r.unrestored}" if r.unrestored else "")
    )


def summarize(
    name: str, results: list[RowResult], seconds: float, args: argparse.Namespace
) -> None:
    ok = [r for r in results if not r.error]

    def mean(values: list[float | int | None]) -> str:
        present = [float(v) for v in values if v is not None]
        if not present:
            return "-"
        return f"{100 * statistics.mean(present):.1f}%  (n={len(present)})"

    print(f"\n=== {name} ===")
    print(f"  leak (match)      {mean([r.leak_match for r in ok])}")
    if any(r.leak_identifying is not None or r.topic_masked is not None or r.ambiguous_units for r in ok):
        print(f"  leak identifying  {mean([r.leak_identifying for r in ok])}")
        print(f"  topic masked      {mean([r.topic_masked for r in ok])}")
        n_amb = sum(len(r.ambiguous_units) for r in ok)
        n_amb_leaked = sum(len(r.ambiguous_leaked) for r in ok)
        print(f"  ambiguous         {n_amb} units, {n_amb_leaked} leaked (review: ambiguous_* columns)")
    if args.judge_leakage:
        print(f"  leak (judge)      {mean([r.leak_judge for r in ok])}")
    reference = next((r.reference for r in ok if r.reference), "")
    print(f"  quality           {mean([r.quality for r in ok])}" + (f"  vs {reference} reply" if reference else ""))
    if args.judge_self_check:
        # Two samples of the same unmasked prompt: anything under 100% is randomness, not the prompt.
        same = sum(r.reply == r.reference_reply for r in ok if r.quality is not None)
        print(f"  same text         {same}/{len(ok)} rows (the two samples matched exactly)")
        below = [str(r.row) for r in ok if r.quality == 0]
        if below:
            print(f"  scored 0 on rows  {', '.join(below)}")
    unchanged = [r for r in ok if r.unchanged]
    if reference == "unmasked" and unchanged and not args.judge_self_check:
        changed = [r for r in ok if not r.unchanged]
        print(f"  quality (masked)  {mean([r.quality for r in changed])}  rows where masking changed the query")
        print(f"  unchanged         {len(unchanged)} rows (nothing masked; scored 1 without judging)")
    # Agreement only over rows a judge actually scored.
    pairs = [
        r for r in ok
        if r.quality is not None and r.quality_compare is not None
        and (args.judge_self_check or not (r.unchanged and r.reference == "unmasked"))
    ]
    if args.compare_judge:
        print(f"  quality (compare) {mean([r.quality_compare for r in ok])}  judge {args.compare_judge}")
        if pairs:
            agree = sum(r.quality == r.quality_compare for r in pairs)
            print(f"  judges agree      {agree}/{len(pairs)} rows ({100 * agree / len(pairs):.0f}%)")
            differ = [str(r.row) for r in pairs if r.quality != r.quality_compare]
            if differ:
                print(f"  disagree on rows  {', '.join(differ)}")
    if any(r.unparsed for r in ok):
        print(f"  unparsed answers  {sum(r.unparsed for r in ok)} (scored as no)")
    if args.router != "echo":
        print(f"  unrestored        {sum(bool(r.unrestored) for r in ok)}/{len(ok)} rows")
    seconds_per_row = [r.detect_seconds for r in ok if r.detect_seconds is not None]
    if seconds_per_row:
        print(f"  detect            median {statistics.median(seconds_per_row):.2f}s, max {max(seconds_per_row):.2f}s")
    if args.detector == "decision":
        asked = sum(len(r.decisions) for r in ok)
        kept = sum(len(r.decision_kept) for r in ok)
        print(f"  decisions         {kept} of {asked} spellings kept clear (review: decision_* columns)")
        print(f"  fell back         {sum(r.fell_back for r in ok)} rows (model failed; everything masked)")
    print(f"  failed           {len(results) - len(ok)}")
    print(f"  time              {seconds:.0f}s")


class CsvLog:
    """Writes each row as it finishes, so a stopped or crashed run keeps its results."""

    def __init__(self, name: str) -> None:
        RESULTS.mkdir(parents=True, exist_ok=True)
        self.path = RESULTS / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}.csv"
        self._file = self.path.open("w", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._file, fieldnames=[f.name for f in fields(RowResult)])
        self._writer.writeheader()

    def write(self, r: RowResult) -> None:
        row = asdict(r)
        for name in ("unrestored", "ambiguous_units", "ambiguous_leaked", "kept_clear", "decisions", "decision_kept"):
            row[name] = "||".join(getattr(r, name))
        self._writer.writerow(row)
        self._file.flush()

    def close(self) -> None:
        self._file.close()


def build_judges(args: argparse.Namespace) -> Judges | None:
    if args.no_judge or not (args.judge_leakage or args.router != "echo"):
        return None
    # LiteLLM's aiohttp transport prints TypeErrors at exit on Python 3.14; plain httpx doesn't.
    # Transport only: the judge's prompts are unchanged.
    os.environ.setdefault("DISABLE_AIOHTTP_TRANSPORT", "True")
    try:
        import dspy
        from papillon_judge import LLMJudge
    except ImportError:
        sys.exit("judging needs DSPy: .venv/bin/pip install -e '.[eval]' (or pass --no-judge)")
    lm = build_lm(args.judge_model)
    dspy.configure(lm=lm)
    compare_lm = build_lm(args.compare_judge) if args.compare_judge else None
    return Judges(judge=LLMJudge(), lm=lm, compare_lm=compare_lm)


def main(args: argparse.Namespace) -> int:
    all_rows = load_rows()
    # PAPILLON drops rows without PII units (synthesize_tvt), and other languages are out of scope.
    # Numbered among rows with PII before dropping non-English ones, so a row keeps its number
    # (labels and NON_ENGLISH_ROWS use it). Both are dropped before --limit, so it counts rows run.
    with_pii = list(enumerate((r for r in all_rows if r["pii_units"].strip()), 1))
    rows = [(i, r) for i, r in with_pii if i not in NON_ENGLISH_ROWS]
    print(
        f"PUPA: {len(rows)} rows ({len(all_rows) - len(with_pii)} without PII and "
        f"{len(with_pii) - len(rows)} non-English left out)"
    )
    if args.limit:
        rows = rows[: args.limit]
    labels = load_labels()
    if args.condition == "oracle":
        if not labels:
            sys.exit(f"--condition oracle needs unit labels in {LABELS_FILE}")
        rows = [(i, r) for i, r in rows if i <= max(labels)]  # labels cover the first rows; the rest can't be run
        if args.rewrite == "llm":
            # Oracle keeps clear spans of the original text; a rewrite moves or drops them.
            sys.exit("--condition oracle doesn't apply to --rewrite llm")
    if args.judge_self_check:
        if args.router == "echo" or args.no_judge:
            sys.exit("--judge-self-check needs replies and a judge: pass --router openai|ollama, not --no-judge")
        if args.condition not in ("masked", "none") or args.reference != "unmasked":
            sys.exit("--judge-self-check runs unmasked against the unmasked reply; drop --condition/--reference")
        args.condition = "none"
    judges = build_judges(args)

    known = llm_presets.PRESETS if args.detector == "llm" else presidio_presets.PRESETS
    unknown = [p for p in args.preset if p not in known]
    if unknown:
        sys.exit(f"unknown --preset for --detector {args.detector}: {', '.join(unknown)} (choose from {', '.join(sorted(known))})")
    default_preset = "standard" if args.detector == "llm" else "trf"
    presets = ["-"] if args.condition in UNMASKED else (args.preset or [default_preset])
    for preset in presets:
        tag = f"llm-{preset}" if args.detector == "llm" else preset
        if args.detector == "decision":
            tag += f"-dec-{args.decision_preset}"
        if args.rewrite == "llm":
            tag += f"-rw-{args.rewrite_preset}"
        name = args.condition if preset == "-" else f"{args.condition}-{tag}"
        if args.judge_self_check:
            name = "judge-self-check"
        _, model_label = build_router(args.router, args.reply_model, args.temperature)
        judged = f", judge {args.judge_model}" if judges else ", no judge"
        if judges and args.compare_judge:
            judged += f" vs {args.compare_judge}"
        print(f"\nrunning {name} on {len(rows)} rows (replies {model_label}{judged})...")
        start = time.perf_counter()
        results: list[RowResult] = []
        log = CsvLog(name)
        stopped = False
        try:
            asyncio.run(evaluate(rows, args.condition, preset, args, judges, labels, results, log.write))
        except KeyboardInterrupt:
            stopped = True
            print(f"\n  stopped after {len(results)} of {len(rows)} rows")
        finally:
            log.close()
        summarize(name, results, time.perf_counter() - start, args)
        print(f"  results           {log.path}")
        if stopped:
            break
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--condition", choices=CONDITIONS, default="masked")
    parser.add_argument("--detector", choices=("presidio", "llm", "decision"), default="presidio",
                        help="presidio; llm: a local Ollama model lists the values to mask; "
                             "decision: Presidio finds spans and a local Ollama model decides which to mask")
    parser.add_argument("--preset", action="append", default=[],
                        help=f"presidio: {', '.join(sorted(presidio_presets.PRESETS))}; llm: {', '.join(sorted(llm_presets.PRESETS))}")
    parser.add_argument("--decision-preset", choices=sorted(decision_presets.PRESETS), default="standard",
                        help="decision model for --detector decision (adapters/decision_presets.py)")
    parser.add_argument("--rewrite", choices=("off", "llm"), default="off",
                        help="llm: a local Ollama model generalizes identifying detail before masking")
    parser.add_argument("--rewrite-preset", choices=sorted(llm_presets.PRESETS), default="standard")
    parser.add_argument("--router", choices=("echo", "openai", "ollama"), default="echo")
    parser.add_argument("--reply-model", help=f"model that writes replies (default: OPENAI_MODEL, or {DEFAULT_OLLAMA_MODEL})")
    parser.add_argument("--temperature", type=float, default=0.0,
                        help="reply sampling temperature (default 0, so reruns and both replies are comparable)")
    parser.add_argument("--reference", choices=("unmasked", "original"), default="unmasked",
                        help="quality reference: our unmasked reply (default) or PUPA's ChatGPT reply")
    parser.add_argument("--judge-model", default="openai/gpt-4o-mini")
    parser.add_argument("--compare-judge", help="second judge model; reports agreement with --judge-model")
    parser.add_argument("--judge-leakage", action="store_true", help="also judge leakage (one call per PII unit)")
    parser.add_argument("--no-judge", action="store_true", help="no judge calls at all")
    parser.add_argument("--judge-self-check", action="store_true",
                        help="send each unmasked prompt twice and judge the two replies against each other "
                             "(should be ~100%%; the gap is randomness in the reply model and judge)")
    parser.add_argument("--limit", type=int, default=0, help="only the first N rows (non-English and no-PII rows are already left out)")
    parser.add_argument("-v", "--verbose", action="store_true", help="print every row")
    sys.exit(main(parser.parse_args()))
