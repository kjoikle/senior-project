# Detector

Granular items for `adapters/presidio_detector.py` and `adapters/presidio_presets.py`. Severity
levels and conventions are in [README.md](README.md). Initiatives: Tune the Presidio detector
(DET-1, 2, 3, 6) and Choose the NER model with evidence (DET-4, 5). Presidio behavior notes are in
[presidio-reference.md](../presidio-reference.md).

| ID    | Item                                                      | Severity |
| ----- | --------------------------------------------------------- | -------- |
| DET-1 | Passport and bank numbers fall below the threshold        | High     |
| DET-2 | Usernames and handles are not detected                    | High     |
| DET-3 | Street addresses detected inconsistently                  | Medium   |
| DET-4 | Detection evaluation metrics                              | Medium   |
| DET-5 | NER model comparison (spaCy lg vs transformers vs GLiNER) | Medium   |
| DET-6 | No allow list configured                                  | Low      |
| DET-7 | Hardcoded copy of Presidio's NLP config                   | Low      |
| DET-8 | `SPACY_SMALL` preset needs an extra model download        | Low      |

---

## High

### DET-1. Passport and bank numbers fall below the threshold

US_PASSPORT and US_BANK_NUMBER score only 0.4 even with a context word nearby ("My passport
number is 912803456"), so DEFAULT's 0.5 threshold drops them and they're sent in clear text. Seen
in `backend/scripts/mask_examples.py`.
**Direction:** per-entity overrides of 0.4 in `presidio_presets.py`, like PHONE_NUMBER. Without
context they score about 0.05, so a 0.4 override shouldn't add much noise.

### DET-2. Usernames and handles are not detected

"@mayachen92" and "u/maya_c" pass through unmasked. Presidio has no entity type for them.
**Direction:** a regex `PatternRecognizer` for `@handle` and `u/name` forms, added to the adapter.

## Medium

### DET-3. Street addresses detected inconsistently

spaCy's LOCATION catches cities and countries, but often not "412 Alder St, Apt 3B". The
frontend mock data assumes addresses are masked.
**Direction:** a custom regex `PatternRecognizer` for US street addresses, or a model that labels
addresses (see DET-5).

### DET-4. Detection evaluation metrics

Measure precision and recall of masking on a labeled dataset, per entity type and per preset.
Presidio's `return_decision_process=True` and `Span.score` help with error analysis.
**Status:** planned, out of scope for now.

### DET-5. NER model comparison

The model choice is undecided. Presets make swapping models a config change
(`adapters/presidio_presets.py`), but only spaCy is implemented. Candidates: spaCy `lg` (current),
`trf`, a transformers model (`presidio-analyzer[transformers]`), GLiNER (`[gliner]`), and possibly
an LLM recognizer on local Ollama. `PresidioConfig` currently only takes a `spacy_model`, so other
backends need a config field for the NLP engine. Depends on DET-4 for a fair comparison.

## Low

### DET-6. No allow list configured

`PresidioConfig.allow_list` exists, but every preset leaves it empty. False positives get masked,
which degrades answers. Ones seen so far (`scripts/mask_examples.py`): "Claude" → PERSON,
"Email" at the start of a sentence → PERSON, "SSN" → ORGANIZATION, "1111 1111" inside a card
number → ORGANIZATION, and "Jordan's house" → LOCATION. Some of these are NER errors an allow list
can't fix.
**Direction:** collect real false positives with `try_mask` and add them to the presets.

### DET-7. Hardcoded copy of Presidio's NLP config

`adapters/presidio_detector.py::_nlp_configuration` copies Presidio's `conf/default.yaml`, but
only to remove ORGANIZATION from `labels_to_ignore`. If Presidio changes its defaults, our copy
won't follow. There's a TODO in the code.
**Direction:** load Presidio's YAML and modify `labels_to_ignore` in code.

### DET-8. `SPACY_SMALL` preset needs an extra model download

The preset fails at startup unless `en_core_web_sm` is installed. This is documented in
`backend/README.md`. The same will apply to any future model presets.
