# Problem Points

Situations where the privacy layer is likely to work badly for users, even when every component
behaves as designed. These are trade-offs and design risks, not bugs. A concrete, actionable gap
goes in the matching file under [todos/](todos/README.md), and the entry here links to it.

Each entry has: the scenario, why it happens, what the layer does today, possible directions, and
related todos.

| #   | Problem point                                          |
| --- | ------------------------------------------------------ |
| P-1 | [Masking the subject of the question](#p-1-masking-the-subject-of-the-question) |

---

## P-1. Masking the subject of the question

**Scenario.** The user asks about a specific place: "What are the best neighborhoods to live in
Austin if I work downtown?" Presidio tags "Austin" as LOCATION, so the provider sees "...live in
[LOCATION_1]..." and can only give a generic answer. Unmasking restores "Austin" in the reply, so
the reply _reads_ as if it's about Austin while containing nothing specific to it.

**Why it happens.** The detector can't tell an entity that identifies the user (their street
address, their employer) from one that is the topic of the question (a city they're asking about).
Both look like LOCATION. The same applies to other entity types: a question about a public figure
(PERSON), a company (ORGANIZATION), or a date.

**Today.** The `default` preset masks LOCATION at Presidio's flat 0.85 spaCy score, so every city
and country is masked. Verified with `try_mask` on the sentence above. A live preview under the
composer now shows each detected item while the user types, and clicking it sends that spelling as
is for the rest of the conversation. So the user can fix it, but only if they notice. Nothing
points out that a masked item looks like the subject of the question.

**Possible directions.**
- **Let the user decide** (the
  [User-controlled masking](todos/README.md#user-controlled-masking) initiative): per-spelling
  unmasking before sending is done. Turning entity types off in settings is still open. The
  backend still makes and enforces the decision.
- **Coarser granularity per entity type:** mask street addresses (DET-3) but let cities and
  countries through, since they're far less identifying on their own. Combined with other details
  they may still narrow someone down, which is the risk analyzer's job to flag.
- **Generalize instead of mask:** replace "Austin" with "a large city in Texas". Keeps some
  usefulness but loses the specific answer, and needs a gazetteer or local model.
- **Warn on likely degradation:** if a placeholder is the main subject of the question, show a
  notice before or after sending so the user can choose to unmask it.

**Related:** DET-3, DET-6 in [todos/detector.md](todos/detector.md); the
[User-controlled masking](todos/README.md#user-controlled-masking) initiative. Test cases 1.4
(language masked as NRP) and 4.2 (company masked in "Who is the CEO of Apple?") in
[test-conversations.md](test-conversations.md).
