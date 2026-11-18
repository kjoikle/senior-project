# TODOs and Future Work

The overview of open work on the privacy layer. This file holds the big items: initiatives,
enhancements and ideas, each a few lines long. The granular, concrete gaps live in one file per
layer and are linked from here.

BIG PICTURE: fine tuning each segment to improve --> improve frontend + risk analysis --> stretch goals (?)

CURRENT: testing new configs

1. test other presidio backends (trf and gliner) on original config --> plan /Users/kaitlynoikle/.claude/plans/can-you-write-a-sequential-clarke.md
2. test other module configs (detector + rephraser)

- test variants of system prompts --> might be helpful to direct the LLM variants to consider topic/identifying

- need to test them officially

new modules to test:

- local LLM PII detector + rephrase
- local LLM PII detector
- tuned system prompts
- decision model
- other local models
- presidio but allow user to customize the pii masking more (if llm stuff is too slow)

idea for next plan at : /Users/kaitlynoikle/.claude/plans/eventual-purring-ripple.mdp

| File                           | Covers                                                          |
| ------------------------------ | --------------------------------------------------------------- |
| [masking.md](masking.md)       | `steps/masking.py`, `steps/unmasking.py`, `core/vault.py`       |
| [detector.md](detector.md)     | `adapters/presidio_detector.py`, `adapters/presidio_presets.py` |
| [pipeline.md](pipeline.md)     | `pipeline.py`, `app.py`, tests and dev tooling                  |
| [risk.md](risk.md)             | `steps/risk.py`, `adapters/ollama_risk.py`, risk presets        |
| [frontend.md](frontend.md)     | `frontend/`                                                     |
| [evaluation.md](evaluation.md) | `scripts/eval_pupa.py`, the copied PAPILLON judge, benchmarks   |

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

| Initiative                                                                        | Status  | Granular items              |
| --------------------------------------------------------------------------------- | ------- | --------------------------- |
| [User-controlled masking](#user-controlled-masking)                               | Active  | PIPE-12, 13, 14, UI-6, 7, 9 |
| [Harden masking and the vault](#harden-masking-and-the-vault)                     | Active  | MASK-4, 6–12                |
| [Tune the Presidio detector](#tune-the-presidio-detector)                         | Active  | DET-3, 6, 9, 10, 11, 12, 13 |
| [Choose the NER model with evidence](#choose-the-ner-model-with-evidence)         | Planned | DET-4, DET-5                |
| [Routing](#routing)                                                               | Active  | PIPE-7, 8, 10               |
| [Risk analysis and inferences](#risk-analysis-and-inferences)                     | Active  | RISK-1 to RISK-7            |
| [Multiple conversations and persistence](#multiple-conversations-and-persistence) | Active  | PIPE-5, UI-4, UI-8          |

### User-controlled masking

The detector can't tell an entity that identifies the user from one that is the subject of the
question ([P-1](../problem-points.md#p-1-masking-the-subject-of-the-question); tests 1.4 and 4.2).
Only the user knows which case they're in.

- **Before sending (done):** a live preview under the composer shows what will be masked; clicking
  a chip sends that spelling as is for the rest of the conversation (`keep_clear`). See
  "User-controlled masking" in `CLAUDE.md` and invariant 7 in the handoff doc.
- **Make the preview pleasant to use** (UI-7): it works, but the UX is rough.
- **Correct a detected span** (PIPE-14, UI-9, high priority): narrow its range ("Email Maya
  Chen" → keep "Email" clear) or change its type ("Merida" detected as a place, not a name).
- **Mark extra text to mask** (PIPE-12, UI-6).
- **Per-occurrence choices** (PIPE-13): a choice is keyed by spelling, so "I work at Apple. Who
  is the CEO of Apple?" can't keep one occurrence clear and mask the other.
- **Settings (later):** pick a coverage level (mapped to presets) or turn entity types on or off,
  e.g. stop masking cities while still masking street addresses.

Granular items: PIPE-12, PIPE-13, PIPE-14 in [pipeline.md](pipeline.md), UI-6, UI-7, UI-9 in
[frontend.md](frontend.md).

### Harden masking and the vault

Placeholders must be stable across a whole conversation (a hard requirement in the handoff doc),
and nothing a detector once caught should leak in a later turn. The vault now matches spellings
case-insensitively and across entity types, aliases a PERSON's name parts ("Maya" → the placeholder
of "Maya Chen", restoring to the full name), and `mask()` re-masks every known spelling. What's
left: other mentions of an entity in the message that introduced it (MASK-12, High), ambiguous shared name parts, over-masking of name words, unmasking placeholders the model
rewrote, and placeholder-shaped user text.

Granular items: [masking.md](masking.md), all of it.

### Tune the Presidio detector

Get the current spaCy `lg` setup catching what it should and not masking what it shouldn't:
a custom recognizer for street addresses, an allow list for recurring false positives, and names
that are also common words (first try a recognizer that uses POS tags and a first-names list; DET-9
lists the further options). `scripts/mask_examples.py`, `scripts/fix_examples.py` and `try_mask`
are the tools for finding cases.

Granular items: DET-3, DET-6, DET-9, DET-10, DET-11, DET-12, DET-13 in [detector.md](detector.md).

### Choose the NER model with evidence

Build a labeled evaluation set and measure precision and recall per entity type and preset, then
use it to compare spaCy `lg`/`trf`, a transformers model, GLiNER and possibly a local LLM
recognizer. The evaluation comes first; without it the comparison is guesswork. `trf` and `gliner`
are already Presidio presets.

Granular items: DET-4, DET-5 in [detector.md](detector.md).

### Routing

Handoff build steps 2 and 5. Masked prompts reach a real model through `OpenAIRouter` (direct, for
development) or `ProxyRouter` → `router-lambda/` (a hosted proxy that holds the provider key),
selected by `PRIVACY_LAYER_ROUTER` in `app.py`. Every prompt starts with a fixed system message
explaining placeholders (`steps/system_prompt.py`). What's left: streaming, hardening the proxy,
bounding the history, and then anonymous credentials. Manual test cases are in
[test-conversations.md](../test-conversations.md).

Granular items: PIPE-7, PIPE-8, PIPE-10 in [pipeline.md](pipeline.md).

### Risk analysis and inferences

Handoff build step 4. `OllamaRiskAnalyzer` (`PRIVACY_LAYER_RISK=ollama`) reads the new masked
message of each turn and streams findings (category, severity, an optional verified quote and a
safer phrasing). The report page asks for a conversation-level inference profile on demand,
cached until the next turn. Text the user chose to send as is gets no special handling; to the
analyzer it is just clear text. If the model fails, the turn still completes and the UI says
analysis was unavailable. What's left: picking models by evaluation (`scripts/eval_risk.py`),
pre-send analysis, and the latency of `done`.

Granular items: RISK-1 to RISK-7 in [risk.md](risk.md).

### Multiple conversations and persistence

The backend keeps separate state per conversation (each with its own vault). The sidebar lists
them (`GET /conversations`, titled with the first masked message) and can delete them. What's left:
conversations live in memory and are lost on every restart, so the next piece is a file-backed
`ConversationStore` (the handoff doc already plans it as a second implementation of the same port).

Vaults stay per conversation. A shared vault would carry placeholder numbering across chats, which
tells the provider how many people you've mentioned elsewhere and makes chats easier to link.
Sharing known entities across conversations for _detection_ only (the way `mask()` re-masks known
vault spellings within one conversation) is a separate question.

**Open design question:** how stored conversations are protected on disk. Each file holds clear
text and the vault, i.e. all the PII the layer exists to protect (PIPE-5).

Granular items: PIPE-5 in [pipeline.md](pipeline.md); UI-4, UI-8 in [frontend.md](frontend.md).

## Ideas

Not committed to. Promote to an initiative once it's decided.

### Local-model presets by machine tier

Every local-model part (LLM detector, rewriter, risk analyzer) uses `qwen2.5:7b` (`standard`, about
4.7 GB at Q4_K_M) or `qwen2.5:3b` (`small`, about 1.9 GB). Benchmark a few alternatives for speed
(seconds per call, first-token and total) and quality (PUPA leakage and quality, `eval_risk.py`),
then define presets by machine tier instead of by model name, e.g.:

| Tier       | Machine                  | Candidates to try                                                                     |
| ---------- | ------------------------ | ------------------------------------------------------------------------------------- |
| `low`      | 8 GB RAM, older CPU/GPU  | `qwen2.5:1.5b`, `qwen2.5:3b`, `llama3.2:3b`, `gemma3:1b`                              |
| `standard` | 16 GB Apple Silicon      | `qwen2.5:7b`, `qwen3:4b`/`8b` (thinking off), `gemma3:4b`, `phi4-mini`, `llama3.1:8b` |
| `high`     | 32 GB+ or a discrete GPU | `qwen2.5:14b`, `qwen3:14b`, `gemma3:12b`, `phi4`                                      |

Things to settle while testing:

- A turn can make three model calls (rewrite, detect, risk). One shared model keeps one copy in
  memory, while a different model per part costs RAM and model-swap time.
- Whether detection and rewriting tolerate a smaller model better than risk analysis does.
- Picking a tier: a setting, or a guess from installed RAM at startup.

Related: DET-5 (NER model comparison), DET-15 (preview latency), DET-17, RISK presets in
[risk.md](risk.md).
