# TODOs and Future Work

The overview of open work on the privacy layer. This file holds the big items: initiatives,
enhancements and ideas, each a few lines long. The granular, concrete gaps live in one file per
layer and are linked from here.

| File                       | Covers                                                          |
| -------------------------- | --------------------------------------------------------------- |
| [masking.md](masking.md)   | `steps/masking.py`, `steps/unmasking.py`, `core/vault.py`       |
| [detector.md](detector.md) | `adapters/presidio_detector.py`, `adapters/presidio_presets.py` |
| [pipeline.md](pipeline.md) | `pipeline.py`, `app.py`, tests and dev tooling                  |
| [frontend.md](frontend.md) | `frontend/`                                                     |

The build order for the architecture itself (HTTP layer, risk step, routers, packaging) is in
[handoff.md](../handoff.md#build-order). Items below only point at it; they don't restate it.

## Conventions

- **Granular items** get an ID with a layer prefix (`MASK-3`, `DET-1`) and a severity. Refer to
  them by ID across files. IDs are never reused, so a gap in the numbering means an item was done.
- **Finishing an item:** delete it from its layer file and from any "Granular items" list below.
  When an initiative has nothing left, delete it too.
- **Finding a gap:** add it to the matching layer file with a severity. If it belongs to an
  initiative, link it there. A `TODO` in code should have a matching entry.
- **New idea or larger piece of work:** add it here under Initiatives or Ideas, and split it into
  granular items once it's concrete enough to act on.

## Severity levels

Severity applies to granular items.

| Level      | Meaning                                                                                                                                                            |
| ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **High**   | PII can reach the provider in clear text, or an architectural invariant (handoff doc) is broken                                                                    |
| **Medium** | The output is wrong or inconsistent in a way the user notices (wrong or unrestored text, unstable placeholders), or the work is planned and needed for the project |
| **Low**    | Maintainability, performance or developer tooling. Nothing is leaked and nothing user-visible breaks                                                               |

---

## Initiatives

| Initiative                                                                        | Status  | Granular items                     |
| --------------------------------------------------------------------------------- | ------- | ---------------------------------- |
| [Harden masking and the vault](#harden-masking-and-the-vault)                     | Active  | MASK-4, 6, 7, 8, 9                 |
| [Tune the Presidio detector](#tune-the-presidio-detector)                         | Active  | DET-3, DET-6, DET-9                |
| [Choose the NER model with evidence](#choose-the-ner-model-with-evidence)         | Planned | DET-4, DET-5                       |
| [HTTP layer and a real router](#http-layer-and-a-real-router)                     | Next    | PIPE-3 (handoff build step 2)      |
| [Risk analysis and inferences](#risk-analysis-and-inferences)                     | Planned | none yet (handoff build step 4)    |
| [Multiple conversations and persistence](#multiple-conversations-and-persistence) | Planned | PIPE-4, PIPE-5, PIPE-6, UI-3, UI-4 |

### Harden masking and the vault

Placeholders must be stable across a whole conversation (a hard requirement in the handoff doc),
and nothing a detector once caught should leak in a later turn. The vault now matches spellings
case-insensitively and across entity types, aliases a PERSON's name parts ("Maya" → the placeholder
of "Maya Chen", restoring to the full name), and `mask()` re-masks every known spelling. What's
left: ambiguous shared name parts, over-masking of name words, unmasking placeholders the model
rewrote, and placeholder-shaped user text.

Granular items: [masking.md](masking.md), all of it.

### Tune the Presidio detector

Get the current spaCy `lg` setup catching what it should and not masking what it shouldn't:
a custom recognizer for street addresses, an allow list for recurring false positives, and names
that are also common words. `scripts/mask_examples.py`, `scripts/fix_examples.py` and `try_mask`
are the tools for finding cases.

Granular items: DET-3, DET-6, DET-9 in [detector.md](detector.md).

### Choose the NER model with evidence

Build a labeled evaluation set and measure precision and recall per entity type and preset, then
use it to compare spaCy `lg`/`trf`, a transformers model, GLiNER and possibly a local LLM
recognizer. The evaluation comes first; without it the comparison is guesswork.

Granular items: DET-4, DET-5 in [detector.md](detector.md).

### HTTP layer and a real router

Handoff build step 2. The endpoints (`api.py`) and the frontend's `httpClient.ts` are done; what's
left is a direct-to-provider `Router` replacing `EchoRouter`.

Granular items: PIPE-3 in [pipeline.md](pipeline.md).

### Risk analysis and inferences

Handoff build step 4: a real `RiskAnalyzer` replacing `FakeRiskAnalyzer`, findings rendered in
the UI without blocking tokens, then conversation-level `Inference`s from a local model.

Granular items: none yet.

### Multiple conversations and persistence

The backend already keeps separate state per conversation (each with its own vault), but
conversations live in memory and are lost on every restart, and the UI has no way to list them or
go back to one except by its URL. This initiative adds a list endpoint and a conversation sidebar,
and a file-backed `ConversationStore` (the handoff doc already plans it as a second implementation
of the same port).

Vaults stay per conversation. A shared vault would carry placeholder numbering across chats, which
tells the provider how many people you've mentioned elsewhere and makes chats easier to link.
Sharing known entities across conversations for _detection_ only (the way `mask()` re-masks known
vault spellings within one conversation) is a separate question.

**Open design question:** how stored conversations are protected on disk. Each file holds clear
text and the vault, i.e. all the PII the layer exists to protect (PIPE-5).

Granular items: PIPE-4, PIPE-5, PIPE-6 in [pipeline.md](pipeline.md); UI-3, UI-4 in
[frontend.md](frontend.md).

## Ideas

Not committed to. Promote to an initiative once it's decided.

- **User-controlled masking.** Let users pick a coverage level for PII masking (e.g. map to presets
  or entity sets), and directly mask or unmask individual spans of their message in the UI before
  sending. Needs care with the "UI is a client, not a participant" invariant: the UI would send a
  user choice, and the backend would still make and enforce every masking decision.
