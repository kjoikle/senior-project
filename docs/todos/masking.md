# Masking, Unmasking and the Vault

Granular items for `steps/masking.py`, `steps/unmasking.py` and `core/vault.py`. Severity levels
and conventions are in [README.md](README.md). Initiative: Harden masking and the vault.

| ID     | Item                                                         | Severity |
| ------ | ------------------------------------------------------------ | -------- |
| MASK-1 | Known entities not re-masked in later turns                  | High     |
| MASK-2 | Partial overlaps leak the dropped span's remainder           | High     |
| MASK-3 | Partial-name and case variants of a known entity             | High     |
| MASK-4 | Model rewrites placeholders, so unmasking misses them        | Medium   |
| MASK-5 | Same string under two entity types gets two placeholders     | Medium   |
| MASK-6 | Placeholder literals in user text restore to the wrong value | Medium   |
| MASK-7 | Assistant replies are not scanned for new PII                | Low      |

---

## High

### MASK-1. Known entities not re-masked in later turns

Each user message is analyzed in isolation (`steps/masking.py::mask`). The NER might catch "Maya"
in turn 1 and miss it in turn 3, where there's less context ("ask maya about it"), and then it is
sent in clear text.
**Direction:** before or after detection, also mask any exact occurrence of an original already in
the conversation's `Vault`. In effect, the vault acts as a deny-list. Doing this exactly is
straightforward. Fuzzy matching overlaps with MASK-3.

### MASK-2. Partial overlaps leak the dropped span's remainder

`_resolve_overlaps` in `steps/masking.py` keeps the longest span and drops any span overlapping
it. When two spans only _partially_ overlap, the dropped span's non-overlapping characters stay
in clear text. `tests/test_masking.py::test_longer_span_wins_even_if_it_starts_later` shows this:
`"Maya Chen Group"` becomes `"May[ORGANIZATION_1]"`.
**Direction:** merge partially overlapping spans into one span covering both (choose a type, e.g.
the longer one's), or follow Presidio's anonymizer and mask both pieces separately. Containment
(the common case, e.g. URL inside email) is already handled correctly.

### MASK-3. Partial-name and case variants of a known entity

The vault is keyed by `(entity_type, original)`, so "Maya Chen" → `[PERSON_1]` while a later bare
"Maya" → `[PERSON_2]`, or "Maya" isn't detected at all and leaks (see MASK-1). "alice" and "Alice"
also get separate placeholders. The handoff doc calls placeholder consistency a hard requirement.
**Direction:** normalize case when looking up the vault, and map a detected name's component
tokens to the same placeholder. Needs a design decision first: what should "Maya" restore to?
**Status:** deliberately deferred.

## Medium

### MASK-4. Model rewrites placeholders, so unmasking misses them

LLMs sometimes rewrite `[PERSON_1]` as `PERSON_1`, `[Person_1]`, or `**[PERSON_1]**`. The
`PLACEHOLDER_PATTERN` in `core/vault.py` only matches the exact form, so the user then sees a
placeholder instead of the original. There's a TODO for this in `steps/unmasking.py`. The
frontend's `lib/placeholders.ts` mirrors the same regex.
**Direction:** a more tolerant pattern in unmasking. It still has to handle placeholders split
across chunks (`_pending_start`).

### MASK-5. Same string under two entity types gets two placeholders

If "Jordan" is detected as PERSON in one turn and LOCATION in another, it gets `[PERSON_1]` and
`[LOCATION_1]`. That's inconsistent, and the placeholder reveals that the type is ambiguous.
**Direction:** look up existing placeholders by original first, regardless of type. Related to
MASK-3.

### MASK-6. Placeholder literals in user text restore to the wrong value

If the user types `[PERSON_1]` themselves and the vault later assigns `[PERSON_1]` to a detected
name, `unmask()` replaces both. "The template uses [PERSON_1]. Maya Chen wrote it." restores as
"...uses Maya Chen. Maya Chen wrote it." The model also can't tell the two apart.
**Direction:** in `mask()`, escape or rewrite pre-existing placeholder-shaped text, or have the
vault skip numbers that already appear in the conversation.

## Low

### MASK-7. Assistant replies are not scanned for new PII

Only user messages go through `mask()`. If the model echoes or invents PII in a reply, it is
stored in history as-is and sent upstream again in later prompts. Usually harmless, since the
provider produced that text in the first place, but unverified.
