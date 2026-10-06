# Frontend

React + TypeScript client (Vite, Tailwind, shadcn/ui). It renders the event
stream, posts what the user types, and keeps only a disposable render cache of
the conversation. The backend is authoritative, and the UI rehydrates from
`GET /conversations/{id}` (handoff invariant 7).

## Run

```
npm install
cp .env.example .env    # optional; defaults to mock mode
npm run dev             # http://localhost:5173 (the seeded demo is at /c/demo)
npm test                # vitest: reducer + chat smoke test
npm run typecheck
```

| Env var                    | Default                 | Meaning                                              |
| -------------------------- | ----------------------- | ---------------------------------------------------- |
| `VITE_API_MODE`            | `mock`                  | `mock` = in-browser fake backend; `http` = real one  |
| `VITE_API_BASE_URL`        | `http://127.0.0.1:8000` | Backend URL, injected rather than hardcoded          |
| `VITE_SHOW_MASKED_REPLIES` | `false`                 | Debug toggle showing the raw masked assistant reply  |
| `VITE_MOCK_DELAY_MS`       | `30`                    | Mock token delay                                     |

## Wire types

`src/api/types.gen.ts` is generated from the pydantic models in
`backend/privacy_layer/core/types.py`. Never edit it by hand. After changing
those models, run the following (it needs the backend venv, see `docs/handoff.md`):

```
npm run gen:types
```

## Layout

- `src/api/client.ts` defines the `ChatClient` interface. Components see only
  this interface and the generated types.
- `src/api/index.ts` is the only file that picks an implementation.
- `src/api/mockClient.ts` + `mock/fixtures.ts` are a fake backend with static
  data. It plays one scripted turn whatever you type, so the masked text won't
  match your input (the header shows a "mock data" badge).
- `src/api/httpClient.ts` is the real client, a stub until the backend HTTP
  layer exists. To switch, implement it and set `VITE_API_MODE=http`.
- `src/state/conversation.ts` is a pure reducer from events to the render
  cache. This is the part that has to survive the switch unchanged.

## Scenarios to cover once the real backend exists

The mock only plays the happy path. Exercise these against the real backend
(and add mock scripts for them if useful):

- `error` mid-turn (fail closed): the turn shows as failed and is dropped on the next hydrate.
- `status` progress events (Masking… / Analyzing risk… / Waiting for model…).
- Placeholders split across chunks (`[PER` + `SON_1]`). Unmasking happens on
  the backend, but check that nothing leaks into the rendered text.
- Findings arriving before the first token, and after the last.
- Model-rewritten placeholders (`PERSON_1`, `**[PERSON_1]**`) in masked replies.
- Reload mid-stream, and navigating away mid-stream (the stream is aborted).
- Unknown conversation id → 404 → "start a new chat" (e.g. after a backend restart).
- Backend unreachable on `/health` or `POST /conversations`.
