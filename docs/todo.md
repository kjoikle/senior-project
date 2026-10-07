# TODOs and Future Enhancements

Known gaps and planned improvements for the privacy layer, ranked by severity. When you finish an
item, delete it. When you find a new gap, add it here; don't leave it only in a code comment.

## Severity levels

| Level      | Meaning                                                                                                                                                            |
| ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **High**   | PII can reach the provider in clear text, or an architectural invariant (handoff doc) is broken                                                                    |
| **Medium** | The output is wrong or inconsistent in a way the user notices (wrong or unrestored text, unstable placeholders), or the work is planned and needed for the project |
| **Low**    | Maintainability, performance or developer tooling. Nothing is leaked and nothing user-visible breaks                                                               |

## Summary

| #   | Item                                                         | Severity | Area                |
| --- | ------------------------------------------------------------ | -------- | ------------------- |
| 1   | Known entities not re-masked in later turns                  | High     | masking             |
| 2   | Partial overlaps leak the dropped span's remainder           | High     | masking             |
| 3   | Partial-name and case variants of a known entity             | High     | masking / vault     |
| 15  | Passport and bank numbers fall below the threshold           | High     | detector            |
| 16  | Usernames and handles are not detected                       | High     | detector            |
| 4   | Model rewrites placeholders, so unmasking misses them        | Medium   | unmasking           |
| 5   | Same string under two entity types gets two placeholders     | Medium   | vault               |
| 17  | Placeholder literals in user text restore to the wrong value | Medium   | masking / unmasking |
| 6   | NER model comparison (spaCy lg vs transformers vs GLiNER)    | Medium   | detector            |
| 7   | Detection evaluation metrics                                 | Medium   | detector            |
| 8   | Street addresses detected inconsistently                     | Medium   | detector            |
| 9   | `analyze()` blocks the event loop                            | Low      | pipeline            |
| 10  | Fakes not type-checked against ports                         | Low      | tests               |
| 11  | Hardcoded copy of Presidio's NLP config                      | Low      | detector            |
| 12  | `SPACY_SMALL` preset needs an extra model download           | Low      | setup               |
| 13  | Assistant replies are not scanned for new PII                | Low      | masking             |
| 14  | No allow list configured                                     | Low      | detector            |

---

## High

### 1. Known entities not re-masked in later turns

Each user message is analyzed in isolation (`steps/masking.py::mask`). The NER might catch "Maya"
in turn 1 and miss it in turn 3, where there's less context ("ask maya about it"), and then it is
sent in clear text.
**Direction:** before or after detection, also mask any exact occurrence of an original already in
the conversation's `Vault`. In effect, the vault acts as a deny-list. Doing this exactly is
straightforward. Fuzzy matching overlaps with #3.

### 2. Partial overlaps leak the dropped span's remainder

`_resolve_overlaps` in `steps/masking.py` keeps the longest span and drops any span overlapping
it. When two spans only _partially_ overlap, the dropped span's non-overlapping characters stay
in clear text. `tests/test_masking.py::test_longer_span_wins_even_if_it_starts_later` shows this:
`"Maya Chen Group"` becomes `"May[ORGANIZATION_1]"`.
**Direction:** merge partially overlapping spans into one span covering both (choose a type, e.g.
the longer one's), or follow Presidio's anonymizer and mask both pieces separately. Containment
(the common case, e.g. URL inside email) is already handled correctly.

### 3. Partial-name and case variants of a known entity

The vault is keyed by `(entity_type, original)`, so "Maya Chen" → `[PERSON_1]` while a later bare
"Maya" → `[PERSON_2]`, or "Maya" isn't detected at all and leaks (see #1). "alice" and "Alice"
also get separate placeholders. The handoff doc calls placeholder consistency a hard requirement.
**Direction:** normalize case when looking up the vault, and map a detected name's component
tokens to the same placeholder. Needs a design decision first: what should "Maya" restore to?
**Status:** deliberately deferred.

### 15. Passport and bank numbers fall below the threshold

US_PASSPORT and US_BANK_NUMBER score only 0.4 even with a context word nearby ("My passport
number is 912803456"), so DEFAULT's 0.5 threshold drops them and they're sent in clear text. Seen
in `backend/scripts/mask_examples.py`.
**Direction:** per-entity overrides of 0.4 in `presidio_presets.py`, like PHONE_NUMBER. Without
context they score about 0.05, so a 0.4 override shouldn't add much noise.

### 16. Usernames and handles are not detected

"@mayachen92" and "u/maya_c" pass through unmasked. Presidio has no entity type for them.
**Direction:** a regex `PatternRecognizer` for `@handle` and `u/name` forms, added to the adapter.

## Medium

### 4. Model rewrites placeholders, so unmasking misses them

LLMs sometimes rewrite `[PERSON_1]` as `PERSON_1`, `[Person_1]`, or `**[PERSON_1]**`. The
`PLACEHOLDER_PATTERN` in `core/vault.py` only matches the exact form, so the user then sees a
placeholder instead of the original. There's a TODO for this in `steps/unmasking.py`. The
frontend's `lib/placeholders.ts` mirrors the same regex.
**Direction:** a more tolerant pattern in unmasking. It still has to handle placeholders split
across chunks (`_pending_start`).

### 5. Same string under two entity types gets two placeholders

If "Jordan" is detected as PERSON in one turn and LOCATION in another, it gets `[PERSON_1]` and
`[LOCATION_1]`. That's inconsistent, and the placeholder reveals that the type is ambiguous.
**Direction:** look up existing placeholders by original first, regardless of type. Related to #3.

### 17. Placeholder literals in user text restore to the wrong value

If the user types `[PERSON_1]` themselves and the vault later assigns `[PERSON_1]` to a detected
name, `unmask()` replaces both. "The template uses [PERSON_1]. Maya Chen wrote it." restores as
"...uses Maya Chen. Maya Chen wrote it." The model also can't tell the two apart.
**Direction:** in `mask()`, escape or rewrite pre-existing placeholder-shaped text, or have the
vault skip numbers that already appear in the conversation.

### 6. NER model comparison

The model choice is undecided. Presets make swapping models a config change
(`adapters/presidio_presets.py`), but only spaCy is implemented. Candidates: spaCy `lg` (current),
`trf`, a transformers model (`presidio-analyzer[transformers]`), GLiNER (`[gliner]`), and possibly
an LLM recognizer on local Ollama. `PresidioConfig` currently only takes a `spacy_model`, so other
backends need a config field for the NLP engine. Depends on #7 for a fair comparison.

### 7. Detection evaluation metrics

Measure precision and recall of masking on a labeled dataset, per entity type and per preset.
Presidio's `return_decision_process=True` and `Span.score` help with error analysis.
**Status:** planned, out of scope for now.

### 8. Street addresses detected inconsistently

spaCy's LOCATION catches cities and countries, but often not "412 Alder St, Apt 3B". The
frontend mock data assumes addresses are masked.
**Direction:** a custom regex `PatternRecognizer` for US street addresses, or a model that labels
addresses (see #6).

## Low

### 9. `analyze()` blocks the event loop

`PresidioDetector.detect` is synchronous and CPU-bound, and is called from the async
`Pipeline.handle_turn`. That blocks the loop for roughly 10–100ms per message. This is fine for a
single local user, but it stalls other streams if there are concurrent conversations.
**Direction:** `await asyncio.to_thread(...)` in the pipeline. Weigh this against keeping the
`Detector` port synchronous.

### 10. Fakes not type-checked against ports

Nothing makes an adapter declare that it implements a port. mypy checks the match only where an
adapter is passed into `Pipeline` (i.e. `app.py`). `tests/test_skeleton.py::make_pipeline` uses
`# type: ignore[arg-type]`, so the fakes are never checked against their ports.
**Direction:** a test module with assignments like `_: type[Detector] = FakeDetector`, one per
adapter.

### 11. Hardcoded copy of Presidio's NLP config

`adapters/presidio_detector.py::_nlp_configuration` copies Presidio's `conf/default.yaml`, but
only to remove ORGANIZATION from `labels_to_ignore`. If Presidio changes its defaults, our copy
won't follow. There's a TODO in the code.
**Direction:** load Presidio's YAML and modify `labels_to_ignore` in code.

### 12. `SPACY_SMALL` preset needs an extra model download

The preset fails at startup unless `en_core_web_sm` is installed. This is documented in
`backend/README.md`. The same will apply to any future model presets.

### 13. Assistant replies are not scanned for new PII

Only user messages go through `mask()`. If the model echoes or invents PII in a reply, it is
stored in history as-is and sent upstream again in later prompts. Usually harmless, since the
provider produced that text in the first place, but unverified.

### 14. No allow list configured

`PresidioConfig.allow_list` exists, but every preset leaves it empty. False positives get masked,
which degrades answers. Ones seen so far (`scripts/mask_examples.py`): "Claude" → PERSON,
"Email" at the start of a sentence → PERSON, "SSN" → ORGANIZATION, "1111 1111" inside a card
number → ORGANIZATION, and "Jordan's house" → LOCATION. Some of these are NER errors an allow list
can't fix.
**Direction:** collect real false positives with `try_mask` and add them to the presets.

# Enhancements

- allow users to select levels of coverage for PII masking / directly mask/unmask fields of their message in the UI.
