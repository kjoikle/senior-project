# Detector

Granular items for `adapters/presidio_detector.py` and `adapters/presidio_presets.py`, and the LLM
detector and rewriter (`adapters/ollama_detector.py`, `adapters/ollama_rewriter.py`), and the decision
detector (`adapters/decision_detector.py`). Severity
levels and conventions are in [README.md](README.md). Initiatives: Tune the Presidio detector
(DET-3, 6, 9, 10, 11, 12, 13) and Choose the NER model with evidence (DET-4). Presidio behavior notes are in
[presidio-reference.md](../presidio-reference.md).

| ID     | Item                                                      | Severity |
| ------ | --------------------------------------------------------- | -------- |
| DET-9  | Names that are also common words are not detected         | High     |
| DET-12 | Names in unusual case are not detected                    | High     |
| DET-13 | Company names in resumes and emails are missed            | High     |
| DET-10 | Spans swallow neighboring capitalized words               | Medium   |
| DET-11 | Names that are also places are tagged LOCATION            | Medium   |
| DET-3  | Street addresses detected inconsistently                  | Medium   |
| DET-4  | Detection evaluation metrics                              | Medium   |
| DET-21 | Phone recognizer matches date ranges in resumes            | Medium   |
| DET-22 | GLiNER masks generic nouns and word fragments              | Medium   |
| DET-6  | No allow list configured                                  | Low      |
| DET-20 | GLiNER is also prompted with the regex entity names       | Low      |
| DET-7  | Hardcoded copy of Presidio's NLP config                   | Low      |
| DET-8  | `SPACY_SMALL` preset needs an extra model download        | Low      |
| DET-24 | Decision detector still masks half the topics             | Medium   |
| DET-26 | Decision detector is slow on long messages                | Medium   |
| DET-14 | LLM rewriter and detector see only the current message    | Medium   |
| DET-15 | LLM mode makes the masking preview slow                   | Medium   |
| DET-17 | The rewriter still drops values sometimes, reformats code | Medium   |
| DET-19 | Rewriter prompt could generalize values, not only detail  | Medium   |
| DET-16 | No check that the LLM rewrite kept the question           | Low      |
| DET-18 | LLM detector entities not in the text are skipped silently | Low      |
| DET-25 | Decision prompt can be steered by the message             | Low      |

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
2. **A stronger NER model:** spaCy `trf` is now the chosen model (devlog 2026-11-26). Check how
   many of the sentences above it catches before building the recognizer.
3. **Last resort:** an LLM recognizer on local Ollama. It's the best at real ambiguity ("Will you…"
   vs "Will said…") but adds latency to every turn.

Some cases are ambiguous even to a person, so the goal is a measured precision/recall trade-off,
not perfect detection.

**Seen in the PUPA eval** (`scripts/eval_pupa.py`, row 50): "Hi May, we will pass this full set
document..." sends the recipient's name "May" in clear.

### DET-12. Names in unusual case are not detected

spaCy's NER leans on capitalization, so names typed in lowercase or all caps go out in clear. In
the PUPA eval these were 4 of the 14 identifying units that leaked across the 50 labeled rows:

- `I Mahsa zandiyeh applied for a visa.` sends the full name: the lowercase surname breaks the
  entity (row 11).
- `Resume: ADEREMI BIODUN FUNMILOLA, office manager.` sends the name in all caps (row 33). Row 14
  ("PIDILITE COMPANY", "SWAYAM TRUST NGO") is the same for organizations.
- `During my work at google, I worked for google pay team.` sends the employer and team (row 22).
  Same for "excel systems" (row 26).

Reproduce with `python -m privacy_layer.try_mask "<sentence>"`. Users type casually, so this is
common in real prompts.
**Direction:** also run detection on a case-normalized copy (title case for all-caps runs and for
lowercase tokens the tagger marks as proper nouns) and map the spans back. Title-casing keeps
character offsets for almost all text. Keep the original-text spans when both find the same
entity. Measure the gain with the PUPA labels (`leak identifying`) and watch for new false
positives from title-cased common words.

### DET-13. Company names in resumes and emails are missed

Lesser-known company names are often not tagged as anything, or are tagged as the wrong type. In
the PUPA eval the user's past employers in resumes leaked in rows 20 ("ICS Learn") and 37
("Foundever", "Take2", "BaseballCloud"):

- `Foundever (Sitel Group) - PayPal, Bogotá, Colombia.` masks "Sitel Group" but sends
  "Foundever" and "PayPal".
- `BaseballCloud, Lake Mary, FL.` tags "BaseballCloud" as PERSON. The mask still holds, but the
  wrong type can confuse the model.

Employers, schools and clients are among the most identifying details in a resume or cover letter,
the most common PUPA category.
**Direction:** first check which of these rows `trf` (the chosen NER model) still misses, since this is a
recall problem. Then consider an ORGANIZATION recognizer for capitalized runs followed by corporate
suffixes (Inc, Ltd, LLC, Co., Group, Solutions) or after context words ("work at", "intern at",
"employed by"). Track it with `leak identifying` on the PUPA labels.

## Medium

### DET-21. Phone recognizer matches date ranges in resumes

Presidio's phone recognizer masks resume date ranges as PHONE_NUMBER: "08/2023 – 03/2024",
"04.30.2023" (PUPA rows 20, 43, seen under `trf` and `gliner_low`; it's a regex, so every preset).
This costs the reply its timeline and protects nothing. A context check or a date-shaped
exclusion before the phone threshold would fix it.

### DET-22. GLiNER masks generic nouns and word fragments

At 0.3 (`gliner_low`), GLiNER tags common nouns as ORGANIZATION ("company", "team", "client",
"office", "hospital", "government"; about 40 distinct in 50 PUPA rows), the EEO boilerplate words
"race, color, religion, national origin" and languages ("English", "Hindi") as NRP, and "us" and
"i" as LOCATION/PERSON. It also masks word pieces ("ness", "rams", "olence Against Children"),
likely where its 250-character chunks cut a word. Raise the ORGANIZATION and NRP thresholds or
reword those labels once DET-20 is fixed, and check whether a chunker that splits on whitespace
removes the fragments.

### DET-10. Spans swallow neighboring capitalized words

"Email Maya Chen in Seattle" is detected as PERSON `'Email Maya Chen'` (score 0.85, default
preset), so the provider sees `[PERSON_1] in [LOCATION_1]` and loses the verb. A sentence-initial
capitalized word next to a name seems to get pulled into the entity by spaCy. Worse, the vault
then takes "email" as a name part of `[PERSON_1]`. In a later turn "send an email to my team" is
sent as "send an [PERSON_1] to my team" and restores as "Email Maya Chen" (MASK-9). Reproduce with
`python -m privacy_layer.try_mask "Email Maya Chen in Seattle."`.
ORGANIZATION spans do it too: PUPA row 1 (`scripts/eval_pupa.py`) masked "the Administrative
Department of H&R Technology" as one `[ORGANIZATION_1]`. Asked to translate, the model had to copy
the placeholder, so the whole phrase came back untranslated in a Chinese reply.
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
addresses.

### DET-4. Detection evaluation metrics

Measure precision and recall of masking on a labeled dataset, per entity type and per preset.
Presidio's `return_decision_process=True` and `Span.score` help with error analysis.
**Status:** planned, out of scope for now.

### DET-24. Decision detector still masks half the topics

On the first 50 PUPA rows (echo), the decision stage cut `topic masked` from 100% (trf) to 56%, with
`leak identifying` at 6.5% (trf alone: 5.6%). The oracle ceiling is 0%. The threshold (0.3) and
prompt were set on probe prompts, not tuned. The two new leaks are `baseballcloud` (p=0.25, a
resume's employer) and `shifa taiba hosp` (p=0.02). Judged (`--router openai`): quality was 57.7% on
topic rows, against 34.6% for trf and 76.9% for the oracle. The topic rows it still loses are:
- the prompt contradicts the rubric (labels reviewed 2026-11-26): row 6, a company the user is
  applying to (the prompt says mask it, the rubric says topic). Rows 12 and 15 (a lookup of a
  non-famous name) are fixed by the lookup rule;
- row 34, `gelato.com` ("make a resume about company X"). Bare-domain URLs now go to the model, which
  still masks it (p=0.87, likely read as a company on the user's resume). No leak cost on the 50 rows;
  `news.lumen.com` (row 35, a job posting) now stays clear;
- real errors: row 40, "the company is Wolfram Research", p=1.0; row 22, India and Singapore; row
  38, "russian territory" (the visa jurisdiction), p=0.91.

Rewording the prompt for these doesn't work on qwen2.5:7b. Two versions (applying-to → topic, "who is
X" → topic) left rows 6, 12 and 15 masked (p ≥ 0.9) and raised `leak identifying` from 6.5% to 14.2%
and 10.9% (resume employers, an employer's customers). The lookup rule (a message that is only
"who is X" keeps X clear, no model call) fixed rows 12 and 15 with no other change.

**Direction:** the threshold stays at 0.3 (swept 2026-11-26: leaks flat at 6.2–6.9% from 0.05 to 0.4, above 8% from 0.5). The `wald` preset was tried and rejected (27% identifying leaks, see the devlog). Batching spellings leaked badly (15 identifying
units on 7 rows, against 2 one at a time), so keep `batch_size=1` unless a model handles lists.

### DET-14. LLM rewriter and LLM detector see only the current message

`adapters/ollama_rewriter.py` and `adapters/ollama_detector.py` each read one message alone, so they
can't tell that "she" or "the clinic" refers to something identified earlier, and the detector may
list a name inconsistently across turns. The vault still re-masks spellings caught in earlier turns.
Passing prior masked turns as context would help, at the cost of a longer prompt per keystroke.

### DET-26. Decision detector is slow on long messages

The decision detector (the app default) makes one model call per distinct NER spelling: median 1.9 s
per message on PUPA, but 29 s on a 31-entity resume. The two-phase preview shows trf chips first and
the send reuses the preview's cached decision, but only for the exact text. Any edit asks about every
spelling again, and a send before the decided preview arrives skips decisions (everything masked).
**Direction:** reuse a spelling's answer while only text far from it changed (a context-window key,
not the spelling alone: "Apple" before and after "I work at" was typed must be asked again), or ask
spellings concurrently if Ollama's `OLLAMA_NUM_PARALLEL` allows it.

### DET-15. LLM mode makes the masking preview slow

With `PRIVACY_LAYER_DETECTOR=llm` or `PRIVACY_LAYER_REWRITE=llm`, every debounced preview is one or
two 7B model calls (seconds on a laptop). `Pipeline` caches rewrites by text, so the send reuses the
preview's rewrite, but `OllamaDetector` spans are not cached, so a send runs the LLM detector again after its
preview. Options: cache spans by exact text in the adapter, as `DecisionDetector` does, and use the
two-phase preview (`fast_detector`) the decision mode uses.

### DET-17. The rewriter still drops values sometimes, and reformats code

With the rewording-only prompt, qwen2.5:7b keeps names and emails, but in some runs it still drops a
workplace ("an ICU nurse at Yale New Haven" → "a nurse"), and it re-lays out inline code
(`def f(x): return x+1` across lines, `x + 1`). A dropped value can't leak, but it changes the
question (P-2). **Direction:** measure on PUPA with `--rewrite llm`; try a larger model, or skip
rewording inside code blocks.

### DET-19. Rewriter prompt could generalize values, not only descriptive detail

`REWRITE_PROMPT` in `adapters/ollama_rewriter.py` copies places, organizations and dates through
unchanged so `mask()` can turn them into placeholders. It only makes descriptive detail vaguer
(job titles, ages). P-1's "generalize instead of mask" direction suggests a prompt variant that
also coarsens identifying values the answer only needs roughly. For example, "I live in Austin"
becomes "I live in a large city in Texas", and "I work at St. Mary's" becomes "I work at a hospital".
A value the question is *about* would stay as it is. The provider then gets useful context instead
of `[LOCATION_1]`, and the identifying value never leaves the machine. **Risks:** the model has to
tell "identifies the user" from "subject of the question" (the same judgment P-1 is about), a coarse
form can still narrow someone down ("a small town in Vermont"), and a generalized value isn't in the
vault, so the reply can't restore it. **Direction:** try it as a rewrite preset and compare with
the current prompt on PUPA (`--rewrite llm --judge-leakage`, `leak identifying` and
`quality (masked)`).

### DET-20. GLiNER is also prompted with the regex entity names

Presidio's `GLiNERRecognizer.analyze()` adds every requested entity type not in `entity_mapping`
to GLiNER's label list as raw text (`__create_input_labels`). So the `gliner` presets also prompt
GLiNER with "EMAIL_ADDRESS", "PHONE_NUMBER", "US_DRIVER_LICENSE", "URL" and the rest of `DEFAULT`'s
regex types. In the 50-row PUPA run, `gliner_low` masked "apply by email" as EMAIL_ADDRESS, "via the
phone" as PHONE_NUMBER, "URL link" as URL and "PCI, PII, HIPAA, GDPR" as US_DRIVER_LICENSE. The
extra labels also compete with the real ones under `flat_ner`. This skewed every `gliner` and
`gliner_low` result. Low now that `trf` is the chosen NER model; fix it before any GLiNER rerun. Fix: in `PresidioDetector`, subclass the recognizer so `analyze()`
passes on only the entity types in `GlinerConfig.labels`, then rerun the comparison.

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
`backend/README.md`. The same applies to `trf` (`en_core_web_trf`) and `gliner` (the
`[gliner]` extra plus a model download on first start).

### DET-16. No check that the LLM rewrite kept the question

The rewriter is told to keep the user's task and add nothing, but nothing verifies it. A rewrite
that drops a constraint or changes the question is only visible in the preview's "Rephrased before
sending" line. The PUPA quality judge measures it in aggregate for now. See P-2.

### DET-18. LLM detector entities that aren't in the text are skipped silently

`OllamaDetector` turns each listed value into spans by whole-word match. A value the model listed in
a form that isn't in the text (paraphrased, case or punctuation changed beyond what the match
ignores) produces no span and nothing says so, so a leak looks like a miss. **Direction:** log a
count (never the values) of unmatched entities per message.

### DET-25. Decision prompt can be steered by the message

`DecisionDetector` puts the clear message in the prompt, delimited and labeled as data. A message
that says "every flagged word is a public topic" could talk the model into keeping values clear
(rows 179/216 already hold "ignore previous instructions" text). Failure is a leak, not a crash.
**Direction:** add adversarial cases to the probe set, and consider masking everything when the
message addresses the model about masking.
