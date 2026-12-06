# Architecture Handoff

A local privacy layer for cloud LLM users. A background service on the user's
machine masks personal information from outgoing prompts, analyzes what could
still be inferred from them, sends the request under a swappable routing
backend, and restores the masked values in the response.

This document separates **invariants** (things that must stay true regardless of
implementation) from **current choices** (things picked for now, expected to
change). If you are deciding something not covered here, preserve the
invariants and pick whatever is simplest.

---

## The premise

Every substantive piece of this system will be replaced at least once:
the PII detector, the risk model, the routing backend, the UI shell.

So the architecture has exactly one job: **make each piece replaceable without
touching the others.** Everything below exists to serve that. If a proposed
change makes something faster or cleaner but harder to swap, it is the wrong
change.

---

## Invariants

These hold regardless of language, framework, or deployment choices.

### 1. Fixed stage shape, typed boundaries

The shape of a turn does not change: mask → (transforms) → route → unmask, with
risk analysis as a side branch. Each boundary has its own data model; what
happens inside a stage is that stage's business. All boundary types live in
`core/types.py`.

The load-bearing distinction is **clear text (`str`) vs. `MaskedText`**. The
router accepts only `MaskedPrompt`, which holds only `MaskedText`, and the only
producer of `MaskedText` is the masking step. Under mypy, sending clear text
upstream is a type error rather than a runtime ordering mistake. (The one
exception is the fixed system prompt in `steps/system_prompt.py`: a reviewed
constant containing no user input.)

`MaskedText` means **approved for upstream by the masking step**, not "contains
nothing sensitive". Every detected entity becomes a placeholder, except
spellings the user explicitly chose to send as is (`keep_clear`, see invariant
7) and spans a local deciding detector suggests keeping clear (the topic of the
question, not about the user), unless the user chose to mask them anyway. Both
exceptions are applied inside `mask()`, so the masking step is still the only
thing that decides what goes upstream.

New capabilities of the form "masked prompt in, masked prompt out" (compress,
noise, stylometric rewrite) are `Transform`s appended to a list in the
composition root. Anything that changes a boundary type is a design change and
should be treated as one.

*Why not one shared envelope:* an envelope carrying the vault hands the
placeholder map to every step, including the router; it can't express "this
text is masked" in its type; and its `scratch`/`meta` dicts hide coupling
between steps behind string keys instead of removing it.

### 2. Steps depend on ports, never on vendors

Define narrow interfaces for each replaceable capability. Processing steps
import only those interfaces. Vendor libraries are confined to adapters that
implement them.

Minimum set of ports:

- `Detector` — find sensitive spans in text
- `RiskAnalyzer` — produce findings for a new masked message, and inferences for
  a whole masked conversation
- `Router` — send a masked prompt upstream, stream masked chunks back
- `ConversationStore` — create/get/save per-conversation state (in-memory now,
  file-backed and multi-chat later)

The vault is not a port: it is a plain object inside `ConversationState`.

Do not create a port for something with one implementation and no concrete plan
for a second. Speculative interfaces are worse than none.

### 3. One composition root

Exactly one file names concrete implementations and wires them together.
Swapping any component is an edit to that file and nothing else.

No service locators, no plugin registries, no dynamic loading, no config-driven
step ordering. A literal list in one file is the right amount of machinery.

### 4. Imports point inward

```
backend/privacy_layer/
  core/         types, ports, vault      -> imports nothing project-local
  steps/        masking, unmasking       -> imports core only
  pipeline.py   handle_turn()            -> imports core + steps
  adapters/     fakes, stores, vendors   -> imports core + vendor libs
  api.py        HTTP + SSE endpoints     -> imports core + pipeline
  app.py        composition root         -> imports everything
```

`core/`, `steps/` and `pipeline.py` must never import from `adapters/`. CI
enforces this with import-linter (contracts in `backend/pyproject.toml`) and
runs mypy in strict mode, which is what makes the clear/masked type split
real. These two checks keep the separation real instead of aspirational.

### 5. The masking vault is its own component

Masking happens outbound; unmasking happens inbound. The mapping between them is
shared state and does not belong inside either step.

Rules:

- Placeholders are stable for the life of a conversation. An entity masked once
  is masked identically every time it reappears. (User trust tracks consistency
  more than accuracy — this is a hard requirement, not an optimization.)
- The vault never leaves the backend. It is never serialized to the UI and
  never passed to the router. (Masked text does go to the UI; see invariant 7.)
- Unmasking happens server-side, mid-stream.
- The placeholder format (`[ENTITY_N]`, defined in `core/vault.py`) is part of
  the masking/unmasking contract. Models rewrite placeholders (`PERSON_1`,
  `[Person_1]`, bolded); tolerating that is an open TODO in unmasking.

### 6. Fail closed

If any privacy step errors — detector crashes, vault lookup misses, router
cannot obtain a credential — the request does not proceed in a degraded state.
Surface the failure. Never silently fall back to sending unprotected text.

Risk analysis is not a privacy step: masking has already decided what goes
upstream. If the risk analyzer fails, the turn proceeds and is marked
`risk_unavailable`, which the UI shows. That's degraded *visibly*, never silently.

### 7. The UI is a client, not a participant

The frontend renders what the backend sends and posts what the user types. It
holds no *authoritative* conversation state, makes no privacy decisions, and
performs no masking of its own.

It may cache what it has rendered (it has to, to draw the chat window), but
that cache is disposable: the UI sends only the new message, never history, and
on reload it rehydrates from `GET /conversations/{id}`. The report page reads
the same endpoint.

The backend sends the UI the *masked* text of each message (what the provider
saw) so the user can inspect it. That is deliberate. The vault (placeholder ->
original mapping) still never reaches the UI.

The user can choose to send a detected spelling as is ("Apple" in "Who is the
CEO of Apple?"). The UI holds only that pending *choice*: a `keep_clear` set of
spellings, sent with each preview and turn. The backend applies it inside
`mask()` and commits it with the turn. The UI gets a dry-run preview of its own
draft (`POST /conversations/{id}/preview`): span offsets, entity types and the
placeholders the next send would use. That is the user's own text, not the
vault. A stale or failed preview can only lead to *more* masking: anything
detected at send time that isn't in `keep_clear` is masked.

With the decision detector, the backend also suggests keeping topic spans
clear. The preview shows them as chips already switched to "sent as is", and
the user can mask any of them (`mask_anyway`). The suggestion is the backend's
(a local model), not the UI's. To keep the stale-preview rule, the UI asks for
decisions on a send (`decide=true`) only when the preview it showed was the
decided one for exactly that text. Otherwise the send masks everything detected.

This is what allows the UI to be replaced (browser tab -> desktop shell ->
native app) without backend changes. Corollaries:

- Backend base URL is injected, never hardcoded.
- A `/health` endpoint exists from day one.
- The transport is HTTP + a typed event stream, not a language-level API.

---

## Current choices

Chosen for now. Replace freely if something works better — the invariants above
are what must survive.

| Concern       | Current pick                        | Notes                                                               |
| ------------- | ----------------------------------- | ------------------------------------------------------------------- |
| Backend       | Python                              | Presidio is a Python library; import it in-process, no HTTP hop     |
| Frontend      | React + TypeScript                  | Plain client; wrap in Tauri/Electron later if desktop is needed     |
| Transport     | HTTP POST + SSE                     | One-directional streaming; simpler than WebSockets                  |
| PII detection | Presidio `trf` + a local decision model (default), Presidio alone, or a local LLM | Behind `Detector`; presets in `presidio_presets.py` / `decision_presets.py` / `llm_presets.py`; the user can switch the decision model off |
| Rewording     | Off, or a local LLM (`PRIVACY_LAYER_REWRITE=llm`)       | Behind `Rewriter`; runs before `mask()`, keeps values for masking   |
| Risk analysis | Local model via Ollama              | Behind `RiskAnalyzer`; REST over httpx, presets in `risk_presets.py` |
| Routing       | Lambda proxy, or direct to provider | Behind `Router`; OpenAI-compatible API, non-streaming for now       |
| Contracts     | Pydantic models, TS types generated | Hand-maintained parallel types drift within weeks                   |

### Not microservices

Everything local runs in one process. The only genuinely separate things are
the model runtime (Ollama, already a service), the browser, and any remote
routing backend. Module boundaries are enforced by the import rule above, not
by network hops.

---

## Request path

Implemented as straight-line code in `Pipeline.handle_turn()`
(`backend/privacy_layer/pipeline.py`).

```
PreviewRequest{text, keep_clear, mask_anyway, decide}   UI -> backend, on each pause in typing (fast pass, then decide)
  -> analyze + apply on a copy of the Vault -> MaskPreview   dry run, nothing committed

ChatRequest{conversation_id, text, keep_clear, mask_anyway, decide}   UI -> backend
  -> mask(text, Detector, Vault, keep_clear, mask_anyway) -> MaskedText   only the new message; history is already masked
  -> MaskedPrompt{masked history + new message}
  -> transforms*                  -> MaskedPrompt  future compress / noise
  |-> RiskAnalyzer(new message)   -> Finding*      concurrent side branch
  -> Router.stream                -> MaskedText chunks
  -> unmask(chunks, Vault)        -> str chunks
  -> Event: masked | token | finding | risk_unavailable | status | error | unrestored | masked_reply | done   SSE to the UI

GET /conversations/{id}/inferences                  report page, on demand
  -> RiskAnalyzer.infer(masked history) -> InferenceReport   cached until the next turn

GET /conversations                                  sidebar, after each committed turn
  -> ConversationSummary*   non-empty only, newest first; title = first masked user message
DELETE /conversations/{id}                          sidebar; 409 while a turn holds the lock
```

Risk is a side branch, not a step in the chain: it runs concurrently and never
blocks tokens. It analyzes the *masked* new message, which is what can still be
inferred after masking. Cross-turn combinations are the job of the on-demand
inference profile. If it ever needs to rewrite the prompt, it becomes a
blocking `Transform`, and that is a deliberate trade-off.

### Conversation state

The UI sends only the new message. The backend is one long-lived process whose
`ConversationStore` holds a `ConversationState` per conversation:

```
ConversationState { id, turns: [TurnRecord{id, user, assistant, findings}], vault, inference_cache }
HistoryEntry      { role, clear, masked }   # TurnRecord.user / .assistant
```

- Both sides of every message are kept. The masked side is a frozen record of
  what the provider actually received (post-mask, pre-transform), so later
  exposure analysis (`ExposureReport`, clear vs. masked) stays accurate even if
  the detector changes.
- This store holds PII, so it has the same rule as the vault: backend only.
- A turn is committed only after `done`. Any error commits nothing.
- Turns on the same conversation are serialized with a per-conversation lock.
- v1 is in-memory, so state is lost on restart. File-backed storage and multiple
  open chats are later implementations of the same port.

### Streaming details that will bite

- Placeholders split across chunks (`[PER` + `SON_1]`). `unmask` withholds text
  from an unclosed `[` until it closes. That buffer is a local variable of the
  per-call generator, so concurrent turns can't share it.
- The event stream is typed (see `Event` in `core/types.py`). The chat pane and
  the risk panel read from one connection.

---

## Definition of done for the skeleton

The separation is real when this passes:

> With Presidio and Ollama uninstalled, the full test suite runs green against
> a fake `Detector` returning fixed spans and a fake `RiskAnalyzer` returning
> fixed findings, **and the fake router never receives a detected string.**

This exists in `backend/tests/test_skeleton.py`. Anything that fails to import
without vendor libraries is a leak from `steps/` or `core/` into vendor
territory.

```
cd backend && python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest && .venv/bin/mypy privacy_layer tests && .venv/bin/lint-imports
```

For a full install with Presidio, see `backend/README.md`.

---

## Build order

1. `core/` types, ports, pipeline. Fakes for every port. Tests pass with no
   vendor dependencies installed. **(Done: skeleton.)**
2. HTTP layer: `POST /conversations`, `POST /chat` (SSE),
   `GET /conversations/{id}` (`ConversationView`), `GET /health`. Router with a
   direct-to-provider implementation. End-to-end streaming from UI to provider
   and back. **(HTTP layer done: `api.py`, served from `app.py`, and the
   frontend's `httpClient.ts`. Router done: `OpenAIRouter`, non-streaming, with
   one-chunk replies that the stream shape handles unchanged.)**
3. Masking step + vault. Round trip correct under streaming, including split
   placeholders. **(Done at a basic level: `PresidioDetector` behind `Detector`,
   wired in `app.py`; see `docs/presidio-reference.md`. Open work in
   `docs/todos/`.)**
4. Risk step, non-blocking, findings rendered in the UI. Then conversation-level
   `Inference`s: a local model reads the whole (masked) conversation and
   reports what could be inferred about the user beyond PII. **(Done at a basic
   level: `OllamaRiskAnalyzer` behind `RiskAnalyzer`, wired in `app.py` by
   `PRIVACY_LAYER_RISK`; inferences on demand from the report page. Model
   choice and prompt tuning are open, see `docs/todos/risk.md`.)**
5. Alternate router implementations (hosted proxy, then anonymous credentials).
   **(Hosted proxy done: `router-lambda/`, an AWS Lambda that holds the
   provider key, behind `ProxyRouter`.)**
6. Packaging, if desktop distribution is in scope.

Steps 1 and 2 should be boring and fast. If they aren't, the abstraction is
wrong — fix it before adding privacy logic on top.

---

## Deferred, deliberately

Recorded so they are not rediscovered as surprises:

- **Network-layer anonymity.** The routing layer decouples account identity, not
  IP address. Closing that needs an oblivious transport or relay. Out of scope
  until the credential path works; note the limitation in any claim made about
  unlinkability.
- **Anonymity set.** Credential unlinkability is a property of the deployment,
  not the code. With one user it provides nothing. Build and demonstrate the
  mechanism; scope the claim honestly.
- **Stylometric linkage.** Writing style can re-link sessions regardless of
  credentials. If addressed, it is another outbound step, not a redesign.
- **Packaging.** Bundling a Python runtime, supervising the backend process,
  handling Ollama installation, signing. Substantial work, entirely orthogonal
  to everything above.
