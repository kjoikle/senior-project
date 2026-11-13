# Masking, Unmasking and the Vault

Granular items for `steps/masking.py`, `steps/unmasking.py` and `core/vault.py`. Severity levels
and conventions are in [README.md](README.md). Initiative: Harden masking and the vault.

| ID      | Item                                                         | Severity |
| ------- | ------------------------------------------------------------ | -------- |
| MASK-12 | Entities caught in a message aren't masked elsewhere in it   | High     |
| MASK-4  | Model rewrites placeholders, so unmasking misses them        | Medium   |
| MASK-6  | Placeholder literals in user text restore to the wrong value | Medium   |
| MASK-8  | A first name shared by two people resolves to the first one  | Medium   |
| MASK-10 | Earlier turns are not re-masked once an entity is caught     | Medium   |
| MASK-11 | Restoring a name part adds words the user didn't write       | Medium   |
| MASK-9  | Re-masking a name that is also a word masks the word too     | Medium   |
| MASK-7  | Assistant replies are not scanned for new PII                | Low      |

---

## High

### MASK-12. Entities caught in a message aren't masked elsewhere in it

`mask()` sweeps the text for known vault spellings and name parts, but only for entities from
earlier turns. In the message that first introduces an entity, any other mention the detector misses
goes out in clear:

- A first name after the full name: `python -m privacy_layer.try_mask "Weijia Huang is great. I
taught Weijia for years."` gives `[PERSON_1] is great. I taught Weijia for years.` (PUPA row 9, a
  recommendation letter).
- A repeat of the same spelling: `"BaseballCloud, Lake Mary, FL. Tier 1 Support Intern at
BaseballCloud."` masks the first "BaseballCloud" and sends the second (PUPA row 37, a resume).

Long single messages like resumes and letters repeat names often, so this leaks the most identifying
details exactly where they matter.
**Direction:** after applying the detector's spans, sweep the rest of the message for the spellings
and name parts of the entities just added, the same way known spellings are swept. Add both cases
above as tests.

## Medium

### MASK-4. Model rewrites placeholders, so unmasking misses them

LLMs sometimes rewrite `[PERSON_1]` as `PERSON_1`, `[Person_1]`, or `**[PERSON_1]**`. The
`PLACEHOLDER_PATTERN` in `core/vault.py` only matches the exact form, so the user then sees a
placeholder instead of the original. There's a TODO for this in `steps/unmasking.py`. The
frontend's `lib/placeholders.ts` mirrors the same regex.
`steps/system_prompt.py` now tells the model to copy placeholders exactly, which should make
rewrites rarer. Record any forms that still get through, with the exact model output, here and in
[docs/test-conversations.md](../test-conversations.md).
**Direction:** a more tolerant pattern in unmasking. It still has to handle placeholders split
across chunks (`_pending_start`).

### MASK-6. Placeholder literals in user text restore to the wrong value

If the user types `[PERSON_1]` themselves and the vault later assigns `[PERSON_1]` to a detected
name, `unmask()` replaces both. "The template uses [PERSON_1]. Maya Chen wrote it." restores as
"...uses Maya Chen. Maya Chen wrote it." The model also can't tell the two apart.
In a fresh conversation, the reverse happens: the user's `[PERSON_1]` isn't in the vault, so if the
model repeats it, the reply's "unrestored token" note says it "couldn't be matched to anything you
wrote", which is wrong. See test case 1.3 in [test-conversations.md](../test-conversations.md) for
the intended behavior.
**Direction:** in `mask()`, escape or rewrite pre-existing placeholder-shaped text, or have the
vault skip numbers that already appear in the conversation.

### MASK-8. A first name shared by two people resolves to the first one

The vault aliases each part of a multi-word PERSON to its placeholder. With "Maya Chen"
(`[PERSON_1]`) and "Maya Patel" (`[PERSON_2]`) in the vault, a bare "Maya" always becomes
`[PERSON_1]` and restores as "Maya Chen", even when the user meant Maya Patel. Nothing leaks, but
the model and the restored reply can name the wrong person. Shown by the MASK-8 case in
`scripts/fix_examples.py`.
**Direction:** give an ambiguous part its own placeholder (restoring to just "Maya"), or stop
aliasing a part once a second person shares it.

### MASK-10. Earlier turns are not re-masked once an entity is caught

The masked side of each turn is stored once and resent unchanged in every later prompt
(`Pipeline.handle_turn`). Suppose the detector misses "Grace" in turn 1 and catches "Grace Hopper"
in turn 3 as `[PERSON_2]`. Every later prompt then contains both "Grace called" (turn 1) and
`[PERSON_2]` (turn 3), so the provider can link the placeholder to the clear name, which partly
defeats the masking from turn 3 on. The provider already saw turn 1, but the link is new.
**Direction:** when building the prompt, re-apply known-spelling masking (the vault pass in
`mask()`, not the detector) to the masked history. The stored `TurnRecord` stays a frozen record of
what was sent in that turn; decide whether the per-turn masked view should show the re-masked
history.

### MASK-11. Restoring a name part adds words the user didn't write

A placeholder restores to the longest form seen. Once "Daniel Ortiz" is in the vault, a later bare
"Daniel" masks to the same `[PERSON_2]` and restores as "Daniel Ortiz". Test 1.4 hit this:
translating "...will meet Daniel in Chicago..." came back as "...will meet Daniel Ortiz...", so
the restored text isn't what the user wrote. Related to MASK-8, which is the same aliasing with two
people.
**Possible next step (likely brings its own problems):** give a name part its own placeholder that
restores to exactly that part (`[PERSON_3]` → "Daniel"). The catch is that the model no longer
knows Daniel and Daniel Ortiz are the same person, which breaks coreference across turns, and it
multiplies placeholders. Alternatives to weigh: a linked form (`[PERSON_2_FIRST]`) that the model
can see is part of `[PERSON_2]`, or restoring to the shortest form when the reply quotes the user.
Decide alongside MASK-8.

### MASK-9. Re-masking a name that is also a word masks the word too

`mask()` masks every known vault spelling case-insensitively. Once "Will Smith" is in the vault,
"will" in "I will call" also becomes `[PERSON_1]`, which degrades the model's answer and restores
as "Will Smith". The opposite trade-off (matching single name parts only when capitalized) would
miss "ask maya". See also DET-9.
**Direction:** skip case-insensitive matching for name parts that are common English words, or
require capitalization for those only.
**Seen in practice:** a detector boundary error (DET-10) put "Email" into a PERSON span, and from
then on every "email" in the conversation was sent as `[PERSON_1]`. A wrong span costs more than
one message, which is why this is now Medium.

## Low

### MASK-7. Assistant replies are not scanned for new PII

Only user messages go through `mask()`. If the model echoes or invents PII in a reply, it is
stored in history as-is and sent upstream again in later prompts. Usually harmless, since the
provider produced that text in the first place, but unverified.
