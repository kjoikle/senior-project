# Dev log

Running record of significant design decisions and testing results, newest first. Only big
changes (a new component, a new service, a change to how the pipeline behaves) or decisions that
took real deliberation. Small fixes and config details don't belong here. Each entry has a date, a
one-line problem, and the fix or decision in a line or two. Not a substitute for
`todos/` (open work) or `problem-points.md` (standing risks).

Format:

```
## YYYY-MM-DD: short title
**Issue/test:** what came up.
**Decision/result:** what we did and why.
```

<!-- New entries go below this line. -->

## 2026-10-23: User-controlled masking (live preview + keep clear)
**Issue/test:** the detector masks the subject of the question ("CEO of Apple", "translate to
Spanish"), and an allow list would also leak "I work at Apple" (P-1).
**Decision/result:** a live, debounced preview under the composer (`POST
/conversations/{id}/preview`, a dry run on a vault copy) shows detected items as chips. Clicking
one sends that spelling as is for the rest of the conversation (`keep_clear`, applied inside
`mask()` and committed with the turn). `MaskedText` now means "approved for upstream". A stale
preview can only cause more masking, never less. Limit: the choice is per spelling, not per
occurrence (PIPE-13).

## 2026-10-23: Unrestored-token warning and system prompt v3
**Issue/test:** with prompt v2, tests 1.4 and 4.2 failed: the subject of the question was masked
(P-1), the model didn't say it couldn't answer, and it made up `[CEO_NAME]`, which was shown raw.
**Decision/result:** prompt v3 asks the model to name what was hidden and bans template blanks.
After unmasking, the pipeline also flags leftover bracketed tokens (a new `unrestored` event,
stored on the turn), and the UI shows a note under the reply. That catches what the prompt misses.
The real fix for P-1, letting the user unmask spans before sending, is now the high-priority next
initiative (PIPE-11, UI-5).

## 2026-10-23: System prompt for placeholders
**Issue/test:** test case 1.1 (table of names with initials) failed with the real model; the model
doesn't know what `[PERSON_1]` means.
**Decision/result:** added a fixed system prompt (`steps/system_prompt.py`) as a `Transform`, so
every router gets it. It isn't stored in history. It's the one `MaskedText` not made by `mask()`,
which is OK because it holds no user input. Retest pending; anything that still fails goes to
MASK-4 (tolerant unmasking). Test cases are in `docs/test-conversations.md`.

## 2026-10-23: Real routers: Lambda proxy and direct OpenAI
**Issue/test:** replace `EchoRouter`; decide on the provider, where the key lives, and whether
streaming is needed.
**Decision/result:** a hosted proxy on AWS Lambda (`router-lambda/`, deployed with SAM) holds the
provider key; the local backend only has a bearer token. There's also a direct `OpenAIRouter` for
development. Both use the OpenAI-compatible API, so OpenAI now and OpenRouter later is just a
config change. No streaming in v1: a router returns the whole reply as one chunk, and the pipeline
and UI work unchanged (PIPE-7). Selected with `PRIVACY_LAYER_ROUTER` in `backend/.env`.
