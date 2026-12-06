# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

A local privacy layer for cloud LLM users. A background service masks PII in outgoing prompts,
analyzes what could still be inferred, routes the masked request upstream, and unmasks the
streamed reply. `docs/handoff.md` is the authoritative architecture doc: it separates
**invariants** (must hold) from **current choices** (replaceable). Read it before any structural
change.

## Keep docs/todos/ current

`docs/todos/README.md` is the overview: big initiatives and ideas, severity definitions and
conventions. Granular gaps live in one file per layer (`masking.md`, `detector.md`, `pipeline.md`, `risk.md`,
`frontend.md`) with IDs like `MASK-3` and a High / Medium / Low severity. Whenever you finish an
item, delete it (and its link from any initiative). Whenever you discover a gap, leak or deferred
decision, add it to the matching layer file with a severity. A `TODO` in code should have a
matching entry there. Design risks and trade-offs where the layer works badly for users even though
nothing is broken (e.g. masking the city a question is about) go in `docs/problem-points.md` as
`P-N` entries. Also update `docs/presidio-reference.md` §5 when detector wiring or presets change.

`docs/devlog.md` is a short reminder log of **major** decisions only: a new component or service,
a change to pipeline behavior (e.g. adding the system prompt, the Lambda router), or a choice that
took real deliberation. Skip small fixes, config tweaks and debugging results. Keep each entry to a
few lines, newest first.

## Keep docs/devlog.md current

Whenever we make a design decision or get a notable test result, add a dated entry to the top of
`docs/devlog.md`: a one-line issue and a one-to-two-line decision or result. Keep it concise.

## Commands

Backend (run from `backend/`, Python 3.11+, venv at `backend/.venv`):

```sh
python3 -m venv .venv && .venv/bin/pip install -e '.[dev,presidio]'
.venv/bin/python -m spacy download en_core_web_trf     # models are NOT pip dependencies; trf is the default preset
.venv/bin/python -m spacy download en_core_web_lg      # backs the `default` preset and the Presidio tests

.venv/bin/pytest                                         # all tests
.venv/bin/pytest tests/test_masking.py::test_longest_overlapping_span_wins   # single test
.venv/bin/mypy privacy_layer tests                       # strict mode
.venv/bin/lint-imports                                   # import-direction contracts

.venv/bin/python -m privacy_layer.try_mask [--preset NAME | --llm [--llm-preset NAME] | --decide [--decide-preset NAME]] [--rewrite [--rewrite-preset NAME]] "text"   # detector/mask/unmask smoke test (--llm, --decide, --rewrite need Ollama)
.venv/bin/python -m privacy_layer.try_risk [--preset NAME ...] [--model M ...] [--infer] "text"   # needs Ollama
.venv/bin/python scripts/eval_risk.py [--preset NAME ...]             # score risk presets on scripts/risk_cases.json
.venv/bin/pip install -e '.[eval]'                                   # DSPy, for the PUPA judge
.venv/bin/python scripts/eval_pupa.py [--condition C] [--detector presidio|llm|decision] [--preset NAME ...] [--decision-preset NAME] [--rewrite off|llm] [--router echo|openai|ollama] [--judge-model M] [--limit N]   # leakage + quality on PUPA (docs/evaluation.md)
.venv/bin/uvicorn privacy_layer.app:app --port 8000 --reload        # serve the HTTP API
.venv/bin/pytest ../router-lambda/tests                              # router proxy (Lambda) handler
```

All three checks (pytest, mypy, lint-imports) must also pass with **only** `.[dev]` installed, without
Presidio: this is the handoff doc's "definition of done". `tests/test_presidio_detector.py` skips
itself in that case, and a mypy override in `pyproject.toml` ignores the missing `presidio_analyzer`.

Frontend (run from `frontend/`):

```sh
npm run dev            # http://localhost:5173, mock backend by default (demo at /c/demo)
VITE_API_MODE=http npm run dev   # against the real backend on :8000
npm test               # vitest run
npx vitest run src/state/conversation.test.ts -t "name"   # single test
npm run typecheck
npm run build
npm run gen:types      # regenerate src/api/types.gen.ts from backend pydantic models (needs backend venv)
```

## Architecture

**Fixed turn shape**, implemented as straight-line code in `backend/privacy_layer/pipeline.py`
(`Pipeline.handle_turn`): mask → transforms* → route → unmask, with risk analysis as a concurrent
side branch that never blocks tokens. Risk reads only the new masked message; if it fails the turn
still commits, marked `risk_unavailable` (it protects nothing, so it doesn't fail closed). The
conversation-level inference profile is computed on demand (`Pipeline.inferences`, `GET
/conversations/{id}/inferences`) and cached on `ConversationState` until the next turn. A turn is committed to `ConversationState.turns` only after
`done`; any error commits nothing (fail closed). Every turn's stream starts with `masked` (the user
message as sent) and ends with `masked_reply` then `done`.

**Clear vs. masked text is a type distinction.** `MaskedText` is a `NewType` over `str`, only
`steps/masking.py::mask()` produces it, and the `Router` only accepts `MaskedPrompt` (which holds
only `MaskedText`). mypy strict mode plus the pydantic plugin's `init_typed` make sending clear text
upstream a type error. Don't weaken this with casts. The one exception is `SYSTEM_PROMPT` in
`steps/system_prompt.py`, a constant with no user input, which the `add_system_prompt` transform
prepends to every prompt (never stored in history). `MaskedText` means "approved for upstream":
`mask()` leaves spellings in the user's `keep_clear` set, and spans a deciding detector suggests
keeping clear, as is (see below).

**User-controlled masking.** `steps/masking.py` splits `mask()` into `analyze()` (decide, no vault
change) and `apply()` (write placeholders). `Pipeline.preview()` runs both on `Vault.copy()` for
`POST /conversations/{id}/preview`, so a preview commits nothing and its placeholders match the next
send. The UI sends `keep_clear` (normalized spellings, `normalize_spelling` in `core/vault.py`) with
every preview and turn. `handle_turn` commits it to `ConversationState.kept_clear` only on `done`.
A choice is keyed by spelling and lasts for the conversation.
- A deciding detector tags spans with `Span.decision` (`mask` / `clear` / `unavailable`). `analyze()`
  keeps `clear` spans clear unless the spelling is in the request's `mask_anyway` or already in the vault
  (a suggestion never unmasks a vault entry). A merged span is clear only if every member is.
  `mask_anyway` isn't stored: once masked, the vault keeps it masked. Auto-kept spellings never go into
  `ConversationState.kept_clear`.
- `decide` on both requests (default true) picks `Pipeline.detector`, else `Pipeline.fast_detector`
  (the finder alone). `GET /settings` reports `decision_available`. The UI previews in two phases
  (`decide=false` fast pass, then the full one; `useMaskPreview`). It sends `decide=true` only if the
  shown preview was the decided one for exactly that text, so a stale preview only ever masks more.
  The detector caches decisions by exact text, so that send reuses the preview's model calls.
  A model failure masks everything and sets `decision_unavailable` (preview, event, `TurnView`).

**Ports and adapters with one composition root.**
- `core/ports.py` holds the `Protocol` interfaces: `Detector`, `RiskAnalyzer` (`analyze` one
  message, `infer` over a conversation), `Router`, `ConversationStore`.
- Vendor libraries (Presidio, Ollama, provider SDKs) are confined to `adapters/`.
- `app.py` is the **only** file that names concrete implementations. Swapping a component is an
  edit there and nowhere else. No registries, plugin loading, or config-driven step ordering.
- `api.py` is the HTTP layer (FastAPI, SSE). `create_app(pipeline)` takes a built `Pipeline` and
  talks only to it (`create_conversation`, `list_conversations`, `view`, `delete_conversation`,
  `handle_turn`), so tests serve it on fakes. The list leaves out conversations with no turns, and its
  titles are masked text.
- Protocols are structural, so adapters don't declare the ports they implement. mypy only checks an
  adapter against its port where `app.py` passes it into `Pipeline`.

**Import direction**, enforced by import-linter contracts in `backend/pyproject.toml`:
`core` imports nothing project-local; `steps` → core; `pipeline` → core + steps; `api` → core +
pipeline; `adapters` → core only; `app.py` → everything.

**Vault.** `core/vault.py` holds the placeholder ↔ original mapping. It lives in `ConversationState`
and never leaves the backend (never sent to the UI or the router).
- Placeholders are stable per conversation. Lookups ignore case, whitespace and entity type, and a
  multi-word PERSON also answers to its name parts ("Maya" → the `[PERSON_1]` of "Maya Chen"). A
  placeholder restores to the longest form seen.
- `mask()` also masks every known vault spelling found in the text (whole word, any case), so an
  entity caught once stays masked when the detector misses it later.
- The `[ENTITY_N]` format (`PLACEHOLDER_PATTERN`) is a contract shared by `mask()`, `unmask()`, and
  `frontend/src/lib/placeholders.ts`. Change all three together.
- `unmask()` buffers from an unclosed `[` so placeholders split across stream chunks restore correctly.

**Detection** is `adapters/presidio_detector.py::PresidioDetector(PresidioConfig)`. Named configs
(entity set, global and per-entity score thresholds, spaCy model) live in
`adapters/presidio_presets.py`, and `app.py` picks one by `PRIVACY_LAYER_PRESIDIO_PRESET`: `trf`
(spaCy transformer, the default and the chosen model), `default` (spaCy `lg`), `high_recall`, `spacy_small`, `gliner` (`GlinerConfig`: GLiNER replaces
spaCy's NER recognizer; needs the `[gliner]` extra) or `gliner_low` (the same at the model card's 0.3 threshold). Overlapping spans are resolved in `mask()`,
not the adapter, so the rule applies to every `Detector`. Presidio behavior notes are in
`docs/presidio-reference.md`.

**Wire types.** All boundary models live in `core/types.py`. Pydantic models that cross to the UI
subclass `OutboundModel`. The frontend's `src/api/types.gen.ts` is generated from them via
`privacy_layer/export_schema.py`, so never hand-edit it; rerun `npm run gen:types` after changing models.

**Frontend is a client, not a participant.** It makes no privacy decisions and holds only a disposable
render cache.
- It sends only the new message, and rehydrates from `GET /conversations/{id}`.
- `src/config.ts` is the only reader of `import.meta.env`.
- `src/api/index.ts` is the only file choosing a `ChatClient` (`mock` vs. `http` via `VITE_API_MODE`).
- `src/state/conversation.ts` is a pure reducer from events to UI state.
- `components/AppShell.tsx` owns the conversation sidebar (`state/useConversations.ts`) and shares
  `useShell()` (`refreshConversations`, `setBusy`, `smartMasking`) with pages via the outlet context.
  The header's Smart masking switch (`state/useSmartMasking.ts`, kept in localStorage, shown only when
  `decision_available`) turns the decision model off on slower machines. While a reply
  streams, switching chats is blocked. `ChatPage` is keyed on the id, so nothing carries across chats.
- It holds the user's pending `keepClear` / `maskAnyway` choices (`useConversation`, flip logic in
  `lib/maskChoice.ts`) and shows a live masking preview (`useMaskPreview`, debounced, display only):
  one chip per spelling, masked, auto-kept ("topic") or kept by the user. Sending never waits on the preview.

## Current status

Build-order steps are in `docs/handoff.md`:
- **Done:** the skeleton, basic Presidio masking, the HTTP layer (`api.py`) with a real
  `httpClient.ts`, and non-streaming routers. The UI runs end to end with `VITE_API_MODE=http`.
- **Routers** are picked in `app.py` by `PRIVACY_LAYER_ROUTER` (set in `backend/.env`, gitignored;
  template in `backend/.env.example`; shell variables override it): `echo` (default, replies with the
  masked prompt), `openai` (`adapters/openai_router.py`, direct to any OpenAI-compatible API), or
  `proxy` (`adapters/proxy_router.py` → `router-lambda/`, an AWS Lambda holding the provider key;
  deploy steps in `router-lambda/README.md`). They yield the whole reply as one chunk (PIPE-7).
- **Risk analysis** is picked by `PRIVACY_LAYER_RISK`: `ollama` (default; `adapters/ollama_risk.py`, a
  local model over Ollama's REST API, which degrades to `risk_unavailable` when Ollama is down) or `fake` (no findings; `PRIVACY_LAYER_RISK_PRESET`
  = `standard` | `small` from `adapters/risk_presets.py`, optional `OLLAMA_BASE_URL`). Open work
  is in `docs/todos/risk.md`.
- **The LLM baseline** is two independent switches, both local models over Ollama with presets in
  `adapters/llm_presets.py`:
  - `PRIVACY_LAYER_DETECTOR`: `decision` (default, below), `presidio` (preset `PRIVACY_LAYER_PRESIDIO_PRESET`, default `trf`) or `llm` (`adapters/ollama_detector.py`, behind
    `Detector`, preset `PRIVACY_LAYER_DETECTOR_PRESET`). It lists values, which become spans by
    whole-word match (`core/text.py::find_whole_word`).
  - `PRIVACY_LAYER_REWRITE`: `off` (default) or `llm` (`adapters/ollama_rewriter.py`, the optional
    `Rewriter` port, preset `PRIVACY_LAYER_REWRITE_PRESET`). It only rewords, keeping values for
    masking; `Pipeline._prepare` then runs `mask()` on the rewording. Rewrites are cached by text,
    so a send reuses its preview, and `MaskPreview.rewritten` tells the UI.

  The pipeline runs detection in a thread (`asyncio.to_thread`). Both see clear text, so they must
  stay local.
- **The decision detector** (`adapters/decision_detector.py`, presets in `adapters/decision_presets.py`)
  wraps a finder `Detector` (Presidio `trf`). A local model labels each NER spelling
  (`users_own_connection` / `private_person` → mask, `topic_only` / `generic_word` → keep clear), one
  request per spelling, read as p(mask) from logprobs. Bare-domain URLs (`gelato.com`) are asked too; other
  pattern spans, full URLs and self-introduced names skip it (always masked), and the subject of a
  message that is only a lookup ("who is X") skips it the other way (kept clear);
  a model error masks everything. **The app default** (`PRIVACY_LAYER_DETECTOR=decision`, preset
  `PRIVACY_LAYER_DECISION_PRESET`, default `standard` = qwen2.5:7b, threshold 0.3); its Presidio finder
  is also `fast_detector`. `detect()` returns every candidate tagged; `decide()` returns only the masked
  spans, for eval.
