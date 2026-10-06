# Presidio Reference for the Mask/Unmask Layer

Research notes, not an implementation plan. They cover what Presidio can and can't do, and
how that maps onto the existing skeleton (`backend/privacy_layer/`). Open questions are at the end.

Presidio version checked: **presidio-analyzer 2.2.364 (Jul 2026)**, Python 3.10–3.14.
Docs moved to **https://presidio.dataprivacystack.org/**. The old microsoft.github.io links redirect there.

---

## 1. Where Presidio fits in this architecture

The skeleton already owns everything except detection:

| Concern | Owner today | Presidio's role |
|---|---|---|
| Find sensitive spans | `Detector` port → `FakeDetector` | **presidio-analyzer** goes here, as a `PresidioDetector` adapter |
| Replace spans with placeholders | `steps/masking.py::mask()` + `Vault` | presidio-anonymizer *could*, but our own code already does it (see §4) |
| Stable placeholder mapping | `core/vault.py::Vault` | No native equivalent. Presidio's anonymizer has no memory across calls |
| Restore originals (streaming) | `steps/unmasking.py::unmask()` | Nothing. Presidio's `DeanonymizeEngine` only supports `decrypt` and has no streaming |

**Bottom line:** in this project Presidio is basically **the analyzer only**. The handoff doc's
invariant 2 already scopes it this way: "PII detection | Presidio | Behind `Detector`".

Contract the adapter must satisfy (`core/ports.py`, `core/types.py`):
```python
class Detector(Protocol):
    def detect(self, text: str) -> list[Span]: ...

class Span(BaseModel):
    start: int; end: int; entity_type: str; score: float = 1.0
```
`RecognizerResult` already has `entity_type`, `start`, `end`, `score`, so the mapping is 1:1.

---

## 2. presidio-analyzer: capabilities

### Core API
```python
from presidio_analyzer import AnalyzerEngine
analyzer = AnalyzerEngine()            # loads spaCy en_core_web_lg by default
results = analyzer.analyze(
    text=..., language="en",
    entities=None,                      # None = all; or a list to restrict
    score_threshold=None,               # drop results below this
    allow_list=None,                    # strings never to flag (e.g. "Claude")
    allow_list_match="exact",           # or "regex"
    context=None,                       # extra context words to boost scores
    ad_hoc_recognizers=None,            # per-call recognizers
    return_decision_process=False,      # explanation per result (debug)
    nlp_artifacts=None,                 # reuse a precomputed NLP pass
)
# -> list[RecognizerResult(entity_type, start, end, score, analysis_explanation, recognition_metadata)]
```
`BatchAnalyzerEngine` exists for lists/dicts of texts. We probably don't need it because we
analyze one new message per turn.

### Built-in entities (global)
| Entity | How it's detected | Notes for us |
|---|---|---|
| PERSON | spaCy NER | Main one. Quality depends on the model |
| LOCATION | spaCy NER (GPE/LOC/FAC) | Catches cities and countries. **Street addresses are inconsistent** |
| ORGANIZATION | spaCy NER (ORG) | **Low-scored by default**: `low_score_entity_names: [ORG]` × `low_confidence_score_multiplier: 0.4`, so roughly 0.34. Any threshold ≥0.35 drops it. The frontend mock fixtures use `[ORGANIZATION_1]` |
| NRP | NER (nationality/religious/political group) | Sensitive-category signal |
| DATE_TIME | NER + patterns | **Very noisy.** Flags "yesterday", "a week", "9am". Masking these hurts LLM usefulness |
| EMAIL_ADDRESS | regex + validation | High precision |
| PHONE_NUMBER | `phonenumbers` lib | Good |
| URL | regex + TLD check | **Overlaps** EMAIL_ADDRESS (the domain part) |
| IP_ADDRESS, MAC_ADDRESS | regex | |
| CREDIT_CARD, IBAN_CODE, CRYPTO | regex + checksum | High precision |
| MEDICAL_LICENSE | regex + checksum | |
| US_SSN, US_PASSPORT, US_DRIVER_LICENSE, US_BANK_NUMBER, US_ITIN, plus UK/ES/IT/IN/AU/… country IDs | regex + context | Many are low-score unless context words like "ssn" appear nearby |

All built-in type names are `[A-Z_]+` and fit `PLACEHOLDER_PATTERN = \[[A-Z_]+_\d+\]`. Our
own custom entity names would need to follow the same rule (no digits, no lowercase).

### Customization hooks
- **Deny-list recognizer**: `PatternRecognizer(supported_entity="X", deny_list=[...])`. Useful for
  "always mask these" terms the user configures.
- **Regex recognizer**: `Pattern(name, regex, score)` + `context=[...]` words that boost score when nearby.
- **Custom `EntityRecognizer` / `LocalRecognizer`**: arbitrary Python. Gets the shared `nlp_artifacts`.
- **`registry.add_recognizer` / `remove_recognizer`**: turn built-ins on or off.
- **YAML config**: declarative recognizers and NLP config (`AnalyzerEngineProvider`).
- **Allow-list per call**: things never to mask.

### NLP backends (`NlpEngineProvider`, `nlp_engine_name=...`)
| Backend | Extra | Tradeoff |
|---|---|---|
| spaCy (default) | built-in | `en_core_web_lg` is about 560MB, gives decent PERSON/LOC, CPU. `_sm` is small and weak, `_trf` is best quality but slow |
| transformers | `presidio-analyzer[transformers]` | HF NER models (e.g. `obi/deid_roberta_i2b2`, `StanfordAIMI/stanford-deidentifier-base`). Better on names and addresses, heavier |
| stanza | `[stanza]` | Alternative NER |
| GLiNER | `[gliner]` | Zero-shot NER. You pass label names, so you can ask for "street address" or "employer" without training |
| LLM-based (langextract) | `[langextract]` | Uses an LLM as recognizer. Could point at local Ollama (already in the stack for risk) |
| Azure AI Language / AHDS | `[azure-ai-language]`, `[ahds]` | Cloud. **Violates the local-only premise** |

### Context enhancement
`ContextAwareEnhancer` (lemma-based by default) raises a result's score when context words
from the recognizer appear nearby. This matters for low-base-score entities like SSN, zip, and IDs.

---

## 3. presidio-anonymizer: capabilities (and why we likely skip most of it)

Operators: `replace` (`new_value`), `redact`, `hash` (sha256/512 + salt), `mask` (char masking),
`encrypt` (AES key), `custom` (lambda), `keep`, `surrogate_ahds` (cloud, realistic fakes).
`DeanonymizeEngine` only supports `decrypt`. It's not streaming-aware.

Presidio's own sample for reversible placeholders is the **InstanceCounterAnonymizer**: a custom
`Operator` with a shared `entity_mapping` dict that produces `<PERSON_0>`. That's the same idea as
our `Vault`. Ours already does it, with `[ENTITY_N]` and stable mappings across turns.

**The one useful piece is overlap resolution.** `AnonymizerEngine` resolves conflicts as follows:
- Same span, different types → keep the higher score
- One span contains another → keep the larger one, even if its score is lower
- Partial overlap → split and anonymize both pieces separately (yields `<PERSON><LOCATION>`)

`AnalyzerEngine` itself only dedups same-type results. **Cross-type overlaps come back from
`analyze()`.** Today `mask()` sorts by `start` and drops any span that starts inside the
previous one. That's "first wins", not "larger/higher-score wins". Example: `john@acme.com` → EMAIL
(0–13) and URL (5–13). Start-sort keeps EMAIL, which is fine here, but a later-starting larger span would be lost.

---

## 4. Project-specific gotchas to keep in mind

1. **Tests must pass with Presidio uninstalled** (handoff "definition of done"). Presidio has to
   go in an optional extra (e.g. `[presidio]`), be imported only in `adapters/presidio_detector.py`,
   and be referenced only from `app.py`. Adapter tests need `pytest.importorskip("presidio_analyzer")`.
2. **import-linter**: the adapter can import only `core`. That's fine because it only needs `Span`.
3. **mypy strict**: verify whether presidio ships `py.typed`. If not, add a
   `[[tool.mypy.overrides]] module = "presidio_analyzer.*" ignore_missing_imports = true`.
4. **Startup cost / fail closed**: `AnalyzerEngine()` loads the spaCy model (seconds, about 0.5–1GB RAM).
   Build it once in `build_pipeline()`. A missing model should crash at startup, not per request.
   The spaCy model is a separate download (`python -m spacy download en_core_web_lg`), not a pip dep.
5. **Sync in async**: `analyze()` is CPU-bound and synchronous, and `handle_turn` is async. It will
   block the event loop for roughly 10–100ms per message. That's acceptable for a single local user,
   but worth knowing about (`asyncio.to_thread` is an option).
6. **Python 3.14**: the mypy cache shows 3.14 is in use. Presidio supports it, but **check that spaCy
   and its model have 3.14 wheels**. This is historically the thing that lags.
7. **Vault keying is `(entity_type, original)`**, so:
   - "Maya Chen" and later "Maya" become two different placeholders. Presidio does no coreference.
   - "alice" vs "Alice" become two placeholders.
   - The same string detected as PERSON in one turn and ORGANIZATION in another becomes two placeholders.
   These are UX/consistency issues ("user trust tracks consistency"). Presidio won't fix them.
   It would be policy in our adapter, the masking step, or the vault.
8. **Detection is turn-local.** Each new message is analyzed in isolation. A name the NER caught in
   turn 1 may be missed in turn 3 ("Maya said…" with less context). An option is to also mask any
   string already in the vault, a "known entities" pass (deny-list from the vault).
9. **Only user messages are masked.** Assistant replies come back as placeholders. If the LLM invents
   or echoes new PII, nothing scans it, and it doesn't go upstream again except via history (which
   stores the provider's masked reply). That's probably fine, but worth confirming.
10. **Placeholder format tolerance** (`unmasking.py` TODO) is independent of Presidio.
11. **Scores**: `Span.score` exists but `mask()` ignores it. Thresholding could live in the adapter
    (`score_threshold=`) or the step.
12. **`entity_counts` in `ConversationView`** is keyed by entity type. Whatever entity set we choose
    is what the report page shows.

---

## 5. Quick reference snippet (adapter shape only, illustrative)

```python
# adapters/presidio_detector.py (imports core only)
from presidio_analyzer import AnalyzerEngine
from privacy_layer.core.types import Span

class PresidioDetector:
    def __init__(self, entities: list[str] | None, threshold: float, allow_list: list[str]) -> None:
        self._engine = AnalyzerEngine()
        ...
    def detect(self, text: str) -> list[Span]:
        return [Span(start=r.start, end=r.end, entity_type=r.entity_type, score=r.score)
                for r in self._engine.analyze(text=text, language="en", entities=..., score_threshold=..., allow_list=...)]
```

---

## 6. Decisions so far

- **Entities:** core identifiers (PERSON, EMAIL_ADDRESS, PHONE_NUMBER, LOCATION, CREDIT_CARD,
  US_SSN and other IDs, IP_ADDRESS, URL), **ORGANIZATION**, and **NRP**. DATE_TIME is excluded.
  The entity set **must be easy to toggle for testing**. Note that including ORGANIZATION means
  dealing with its 0.4 score multiplier, either through the NLP config or a per-entity threshold.
- **NLP model:** undecided. You want a comparison. This argues for model choice being a constructor
  or config input to the adapter (spaCy lg / transformers / GLiNER), not hardcoded.
- **Consistency fixes** (partial names, case, known-entity re-masking): **deferred**.
- **Language:** English only. **Evaluation metrics** come later and are out of scope for now.
  Still, `return_decision_process` and `Span.score` will be useful when eval arrives.

## 7. Still open (to settle when we plan)
- Where cross-type overlap resolution lives: the adapter, `mask()`, or reusing presidio-anonymizer's resolver
- Score threshold policy: one global threshold or per-entity
- Whether `analyze()` runs off the event loop
- Python 3.14 compatibility of spaCy/models, to be verified at install time

