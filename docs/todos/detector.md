# Detector

Granular items for `adapters/presidio_detector.py` and `adapters/presidio_presets.py`. Severity
levels and conventions are in [README.md](README.md). Initiatives: Tune the Presidio detector
(DET-3, 6, 9, 10, 11) and Choose the NER model with evidence (DET-4, 5). Presidio behavior notes are in
[presidio-reference.md](../presidio-reference.md).

| ID     | Item                                                      | Severity |
| ------ | --------------------------------------------------------- | -------- |
| DET-9  | Names that are also common words are not detected         | High     |
| DET-10 | Spans swallow neighboring capitalized words               | Medium   |
| DET-11 | Names that are also places are tagged LOCATION            | Medium   |
| DET-3  | Street addresses detected inconsistently                  | Medium   |
| DET-4  | Detection evaluation metrics                              | Medium   |
| DET-5  | NER model comparison (spaCy lg vs transformers vs GLiNER) | Medium   |
| DET-6  | No allow list configured                                  | Low      |
| DET-7  | Hardcoded copy of Presidio's NLP config                   | Low      |
| DET-8  | `SPACY_SMALL` preset needs an extra model download        | Low      |

---

## High

### DET-9. Names that are also common words are not detected

"Will and Hope said they will hope for the best." comes through unmasked: spaCy doesn't tag "Will"
or "Hope" as PERSON. Vault re-masking only helps once a name has been caught in some turn. Seen in
`scripts/mask_examples.py` and the DET-9 case in `scripts/fix_examples.py`. The reverse problem
(masking the verb once the name is known) is MASK-9.

**Findings** (16 sentences on `en_core_web_lg`):
- Caught: Bill, Grace, Joy, Sky, Frank, Pat, Sue, Mark, "Will Smith".
- Missed: bare "Will", Hope, Rose, Faith, Dawn, lowercase "will". "Summer" came back as DATE.
- False positive: "**Mark** the date" was tagged PERSON.
- A lower threshold can't help. Presidio gives every spaCy entity a flat 0.85, and nothing new
  appeared at threshold 0. spaCy's beam-search probabilities for the misses are 0.00–0.16, so the
  model doesn't see them at all.
- The tagger often marks the missed names as proper nouns (`PROPN`/`NNP`): "lunch with Will",
  "my daughter Hope", Rose, Summer, Faith. It also gets the negatives right ("Will you help" is a
  verb helper, "Hope you're well" a verb). It still misses sentence-initial "Will and Hope said…"
  (tagged as a verb helper), "Dawn" (common noun) and lowercase names.

**Direction**, in order:
1. **Proper-noun + first-name-list recognizer.** A custom Presidio recognizer that reads spaCy's
   POS tags from `nlp_artifacts`. A token tagged `PROPN`, found in a first-names list, and not
   already inside another entity becomes PERSON at a modest score (below 0.85, above DEFAULT's
   threshold). On the sentences above it recovers 5 of the 9 misses (counting "Summer") with no new
   false positives. That's a tiny sample, and the names list has to keep out other proper nouns
   ("Saturday"). Measure it with DET-4 before relying on it. Lives in `adapters/`, like the
   USERNAME recognizer.
2. **A stronger NER model** (DET-5): spaCy `trf`, a transformers model or GLiNER. These use more
   context and are the likeliest fix for the ambiguous cases ("Will and Hope said…"). They need
   torch and a 0.5–1.5 GB model, so try them in a separate venv first. Compare on the same
   sentences plus the DET-4 set.
3. **Last resort:** an LLM recognizer on local Ollama. It's the best at real ambiguity ("Will you…"
   vs "Will said…") but adds latency to every turn.

Some cases are ambiguous even to a person, so the goal is a measured precision/recall trade-off,
not perfect detection.

## Medium

### DET-10. Spans swallow neighboring capitalized words

"Email Maya Chen in Seattle" is detected as PERSON `'Email Maya Chen'` (score 0.85, default
preset), so the provider sees `[PERSON_1] in [LOCATION_1]` and loses the verb. A sentence-initial
capitalized word next to a name seems to get pulled into the entity by spaCy. Worse, the vault
then takes "email" as a name part of `[PERSON_1]`. In a later turn "send an email to my team" is
sent as "send an [PERSON_1] to my team" and restores as "Email Maya Chen" (MASK-9). Reproduce with
`python -m privacy_layer.try_mask "Email Maya Chen in Seattle."`.
**Direction:** trim leading/trailing tokens of a PERSON span that are common lowercase words or
verbs (spaCy `is_stop`, POS tag, or a small list), in the adapter or as a span post-processing step.
Add the case to the detection eval (DET-4). The user-side fix is PIPE-14.

### DET-11. Names that are also places are tagged LOCATION

"My name is Merida" is detected as LOCATION `'Merida'` (0.85). It's still masked, so nothing leaks,
but the provider sees "My name is [LOCATION_1]". The answer can come out odd, and the vault doesn't
treat it as a PERSON (no name-part aliasing, MASK-8 rules don't apply).
**Direction:** a context rule: after "my name is", "I'm", "call me", or a greeting, prefer PERSON
for a LOCATION or ORGANIZATION span (Presidio context words or a custom recognizer). Collect more
cases (Georgia, Paris, Austin, Florence). The user-side fix is PIPE-14.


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
backends need a config field for the NLP engine. Depends on DET-4 for a fair comparison. Include
names that are also common words in the comparison: they're `lg`'s clearest weak spot (DET-9).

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
