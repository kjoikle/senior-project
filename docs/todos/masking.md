# Masking, Unmasking and the Vault

Granular items for `steps/masking.py`, `steps/unmasking.py` and `core/vault.py`. Severity levels
and conventions are in [README.md](README.md). Initiative: Harden masking and the vault.

| ID     | Item                                                         | Severity |
| ------ | ------------------------------------------------------------ | -------- |
| MASK-4 | Model rewrites placeholders, so unmasking misses them        | Medium   |
| MASK-6 | Placeholder literals in user text restore to the wrong value | Medium   |
| MASK-8 | A first name shared by two people resolves to the first one  | Medium   |
| MASK-7 | Assistant replies are not scanned for new PII                | Low      |
| MASK-9 | Re-masking a name that is also a word masks the word too     | Low      |

---

## Medium

### MASK-4. Model rewrites placeholders, so unmasking misses them

LLMs sometimes rewrite `[PERSON_1]` as `PERSON_1`, `[Person_1]`, or `**[PERSON_1]**`. The
`PLACEHOLDER_PATTERN` in `core/vault.py` only matches the exact form, so the user then sees a
placeholder instead of the original. There's a TODO for this in `steps/unmasking.py`. The
frontend's `lib/placeholders.ts` mirrors the same regex.
**Direction:** a more tolerant pattern in unmasking. It still has to handle placeholders split
across chunks (`_pending_start`).

### MASK-6. Placeholder literals in user text restore to the wrong value

If the user types `[PERSON_1]` themselves and the vault later assigns `[PERSON_1]` to a detected
name, `unmask()` replaces both. "The template uses [PERSON_1]. Maya Chen wrote it." restores as
"...uses Maya Chen. Maya Chen wrote it." The model also can't tell the two apart.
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

## Low

### MASK-7. Assistant replies are not scanned for new PII

Only user messages go through `mask()`. If the model echoes or invents PII in a reply, it is
stored in history as-is and sent upstream again in later prompts. Usually harmless, since the
provider produced that text in the first place, but unverified.

### MASK-9. Re-masking a name that is also a word masks the word too

`mask()` masks every known vault spelling case-insensitively. Once "Will Smith" is in the vault,
"will" in "I will call" also becomes `[PERSON_1]`, which degrades the model's answer and restores
as "Will Smith". The opposite trade-off (matching single name parts only when capitalized) would
miss "ask maya". See also DET-9.
**Direction:** skip case-insensitive matching for name parts that are common English words, or
require capitalization for those only.
