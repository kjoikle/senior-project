# Presidio Reference for the Mask/Unmask Layer

What Presidio can and can't do, how it maps onto the pipeline, and how it is wired in today
(§5). Open work lives in [todos/](todos/README.md); setup steps are in [backend/README.md](../backend/README.md).

Presidio version checked: **presidio-analyzer 2.2.364 (Jul 2026)**, Python 3.10–3.14.
Docs moved to **https://presidio.dataprivacystack.org/**. The old microsoft.github.io links redirect there.

---

## 1. Where Presidio fits in this architecture

Our own code owns everything except detection:

| Concern | Owner | Presidio's role |
|---|---|---|
| Find sensitive spans | `Detector` port → `adapters/presidio_detector.py::PresidioDetector` | **presidio-analyzer** |
| Replace spans with placeholders | `steps/masking.py::mask()` + `Vault` | None. presidio-anonymizer *could*, but our code already does it (see §3) |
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
| ORGANIZATION | spaCy NER (ORG) | **Ignored entirely by default**: Presidio's `conf/default.yaml` lists it in `labels_to_ignore` (false positives). We re-enable it with our own NLP config (§5); it then scores 0.85 like other NER types |
| NRP | NER (nationality/religious/political group) | Sensitive-category signal |
| DATE_TIME | NER + patterns | **Very noisy.** Flags "yesterday", "a week", "night", "9am". Masking these hurts LLM usefulness |
| EMAIL_ADDRESS | regex + validation | High precision |
| PHONE_NUMBER | `phonenumbers` lib | **Scores 0.4** unless context words ("phone", "call me") boost it |
| UK_NHS | regex + checksum | **Matches US-format phone numbers** (e.g. 212-555-0199) at score 1.0 |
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

## 3. presidio-anonymizer: capabilities (and why we don't use it)

Operators: `replace` (`new_value`), `redact`, `hash` (sha256/512 + salt), `mask` (char masking),
`encrypt` (AES key), `custom` (lambda), `keep`, `surrogate_ahds` (cloud, realistic fakes).
`DeanonymizeEngine` only supports `decrypt`. It's not streaming-aware.

Presidio's own sample for reversible placeholders is the **InstanceCounterAnonymizer**: a custom
`Operator` with a shared `entity_mapping` dict that produces `<PERSON_0>`. That's the same idea as
our `Vault`. Ours already does it, with `[ENTITY_N]` and stable mappings across turns.

**Overlap resolution.** `AnalyzerEngine` only dedups same-type results, so **cross-type overlaps
come back from `analyze()`**. For example, `maya.chen@gmail.com` yields EMAIL_ADDRESS plus URL
matches for `maya.ch` and `gmail.com`. `AnonymizerEngine` resolves these as follows:
- Same span, different types → keep the higher score
- One span contains another → keep the larger one, even if its score is lower
- Partial overlap → split and anonymize both pieces separately (yields `<PERSON><LOCATION>`)

We don't use it. `mask()` resolves overlaps itself (`_resolve_overlaps`), so the rule applies to
every `Detector`: transitively overlapping spans are **merged into one span covering all of them**,
typed by the longest (then highest-scoring) member. Containment gives the same result as Presidio;
on partial overlaps we mask the union instead of splitting it, so no fragment is left in clear text.

---

## 4. Project-specific constraints

1. **Tests and mypy must pass with Presidio uninstalled** (handoff "definition of done"). Presidio
   is the optional `[presidio]` extra and is imported only in `adapters/presidio_detector.py`.
   `tests/test_presidio_detector.py` skips when Presidio or the spaCy model is missing. A mypy
   override (`ignore_missing_imports` for `presidio_analyzer`) keeps mypy green without it. When
   Presidio is installed, its shipped `py.typed` types are checked normally.
2. **import-linter**: the adapter imports only `core` (it needs `Span`).
3. **Startup cost / fail closed**: building the engine loads the spaCy model (seconds, about 0.5–1GB
   RAM). It happens once in `app.py::build_pipeline()`. A missing model or an unknown entity name
   raises at construction, not per request. The model is a separate download; see the backend README.
4. **Python 3.14** works: spaCy 3.8 and `en_core_web_lg` install and run on 3.14.4.
5. **The vault does the coreference Presidio doesn't**: lookups ignore case, whitespace and entity
   type, and a multi-word PERSON's name parts alias its placeholder ("Maya" → the `[PERSON_1]` of
   "Maya Chen"). Ambiguous shared parts are MASK-8 in [todos/masking.md](todos/masking.md).
6. **Detection is turn-local**, but `mask()` also masks every spelling already in the vault (whole
   word, any case), so an entity caught once is not lost when a later turn has less context.
7. **`entity_counts` in `ConversationView`** is keyed by entity type, so the configured entity set is
   what the report page shows.

---

## 5. How it is wired in

| File | Role |
|---|---|
| `adapters/presidio_detector.py` | `PresidioConfig` and `GlinerConfig` (frozen dataclasses) and `PresidioDetector(config)` |
| `adapters/presidio_presets.py` | Named configs: `DEFAULT`, `HIGH_RECALL`, `SPACY_SMALL`, `TRF`, `GLINER`, `GLINER_LOW`, plus a `PRESETS` dict |
| `app.py` | Picks the live preset by name from `PRIVACY_LAYER_PRESIDIO_PRESET` (default `trf`); an unknown name fails startup. With the default `PRIVACY_LAYER_DETECTOR=decision`, that Presidio detector is the `DecisionDetector`'s finder and also `Pipeline.fast_detector` (the fast preview pass, and every request when the user turns smart masking off) |
| `adapters/decision_detector.py` | Wraps the finder: a local model tags each NER span `mask` / `clear` (`Span.decision`); `analyze()` keeps `clear` ones clear unless the user masks them anyway |
| `steps/masking.py` | Re-masking of known vault spellings, overlap merging, placeholder substitution via `Vault` |
| `try_mask.py` | Dev CLI: `python -m privacy_layer.try_mask [--preset NAME] "text"` |
| `scripts/fix_examples.py` | Multi-turn cases with PASS/FAIL checks, one shared vault per case |

**`PresidioConfig` fields:**
- `entities`: entity types to detect
- `threshold`: global minimum score
- `thresholds`: per-entity overrides
- `allow_list`: strings never masked
- `spacy_model`
- `gliner`: optional `GlinerConfig(model, labels, threshold)`. When set, GLiNER replaces spaCy's NER
  recognizer (see below)

**Behavior:**
- `detect()` calls `analyze()` with the lowest configured threshold, then filters each result
  against its own entity's threshold.
- A custom `PatternRecognizer` adds USERNAME (`@handle` and `u/name`, score 0.6), registered in
  `PresidioDetector.__init__`. Lookbehinds keep email domains and URL paths out.
- The NLP config is Presidio's default with ORGANIZATION removed from `labels_to_ignore`. It's
  hardcoded in `_nlp_configuration()`. The TODO there notes loading Presidio's YAML instead.
  `model_to_presidio_entity_mapping` in that config translates spaCy labels (GPE, NORP, ORG…) into
  Presidio entity types.
- With `gliner` set, `__init__` removes `SpacyRecognizer` from the registry and adds Presidio's
  `GLiNERRecognizer` (`entity_mapping` = `labels`, GLiNER label text → Presidio type). The spaCy
  model still loads, because the pattern recognizers' context words need its tokens and lemmas.
  GLiNER's own `threshold` applies first, then `PresidioConfig`'s thresholds. GLiNER splits text
  into 250-character chunks internally.

**`DEFAULT` preset:**
- Entities: PERSON, LOCATION, ORGANIZATION, NRP, EMAIL_ADDRESS, PHONE_NUMBER, URL, IP_ADDRESS,
  CREDIT_CARD, IBAN_CODE, US_SSN, US_PASSPORT, US_DRIVER_LICENSE, US_BANK_NUMBER, US_ITIN, USERNAME.
- Global threshold 0.5, with PHONE_NUMBER, US_PASSPORT and US_BANK_NUMBER lowered to 0.4.
  Passport and bank numbers reach 0.4 only with a context word ("passport", "account"); without
  one they score about 0.05.
- Excluded:
  - DATE_TIME: too noisy.
  - UK_NHS: false positives on US phone numbers.

**Example output** (`try_mask`, `DEFAULT` preset):
```
Hi, I'm [PERSON_1]. I work night shifts at [ORGANIZATION_1] in [LOCATION_1].
Email [EMAIL_ADDRESS_1], call [PHONE_NUMBER_1]. I'm [NRP_1].
```

**Model presets:**
- `trf` (**the chosen NER model**, devlog 2026-11-26): `DEFAULT` on `en_core_web_trf` (RoBERTa). Same labels, so same mapping. Needs
  `python -m spacy download en_core_web_trf`.
- `gliner`: `DEFAULT` with `knowledgator/gliner-pii-base-v1.0` as the NER source. Labels follow the
  model card's wording ("name", "location city", "location street", ...), plus zero-shot
  "organization", "company", "nationality", "religion", "political group". GLiNER threshold 0.4.
  "first name"/"last name" are left out: they split "Maya Chen" into two placeholders. Needs the
  `[gliner]` extra; the model downloads from Hugging Face on first start. Its effective cut-off for
  the GLiNER types is Presidio's inherited 0.5, since it's above GLiNER's 0.4.
- `gliner_low`: `gliner` at the model card's recommended 0.3, for both GLiNER's threshold and
  Presidio's PERSON/LOCATION/ORGANIZATION/NRP thresholds. Pattern recognizers keep `DEFAULT`'s.

**Decisions:** English only. spaCy `trf` won the preset comparison (lowest leakage on PUPA); the
other presets stay selectable for later comparisons.
Evaluation metrics are deferred (DET-4).

