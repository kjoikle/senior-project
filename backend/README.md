# Backend

Local privacy layer service (Python). Architecture and invariants are in
[`docs/handoff.md`](../docs/handoff.md); Presidio notes are in
[`docs/presidio-reference.md`](../docs/presidio-reference.md).

## Setup

Requires Python 3.11+. Run from `backend/`:

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[dev,presidio]'

# The spaCy NER model is not a pip dependency; download it separately (~560MB).
.venv/bin/python -m spacy download en_core_web_lg
```

The `spacy_small` preset also needs `en_core_web_sm`:

```sh
.venv/bin/python -m spacy download en_core_web_sm
```

Presidio is optional for the test suite. Installing only `.[dev]` skips the
Presidio tests, which is the "tests run without vendor libraries" check from
the handoff doc. `app.py` does need it.

## Running the server

```sh
.venv/bin/uvicorn privacy_layer.app:app --port 8000 --reload
```

Endpoints are in `privacy_layer/api.py`. `PRIVACY_LAYER_ROUTER` picks where masked prompts go:

| Value            | Router                                              | Needs                                                            |
| ---------------- | --------------------------------------------------- | ---------------------------------------------------------------- |
| `echo` (default) | replies with your own message, placeholders restored | nothing                                                          |
| `openai`         | direct to OpenAI (or any compatible API)            | `OPENAI_API_KEY`, `OPENAI_MODEL`, optional `OPENAI_BASE_URL`     |
| `proxy`          | the hosted proxy in `router-lambda/`                | `PRIVACY_LAYER_PROXY_URL`, `PRIVACY_LAYER_PROXY_TOKEN`           |

Put these in `backend/.env`, which is gitignored, so keys never get committed:

```sh
cp .env.example .env    # then fill in the router and its keys
```

`app.py` loads the file at startup, both under `uvicorn` and `../dev.sh`. A variable set in the
shell overrides the file, e.g. `PRIVACY_LAYER_ROUTER=echo ./dev.sh` for a quick run without
spending credits. A missing variable stops the server at startup instead of falling back.

To deploy the proxy, see [`router-lambda/README.md`](../router-lambda/README.md). To use the
backend from the UI, run `VITE_API_MODE=http npm run dev` in `frontend/`. Allowed UI origins default to
`http://localhost:5173` and `http://127.0.0.1:5173`; override them with
`PRIVACY_LAYER_CORS_ORIGINS` (comma-separated). State is in memory and lost on restart.

## Checks

```sh
.venv/bin/pytest
.venv/bin/mypy privacy_layer tests
.venv/bin/lint-imports
```

## Trying the masking layer

Runs text through a detector preset, masks it, and restores it from small
streamed chunks:

```sh
.venv/bin/python -m privacy_layer.try_mask "I'm Maya Chen, I work at Microsoft. Email maya.chen@gmail.com"
.venv/bin/python -m privacy_layer.try_mask --preset high_recall "Call me at 212-555-0199 tomorrow"
```

To run about 50 examples and edge cases through the same CLI and write a report (original → masked,
plus the detected spans) to `scripts/mask_examples.out.txt`:

```sh
.venv/bin/python scripts/mask_examples.py
```

Presets (entity types, score thresholds, spaCy model) live in
`privacy_layer/adapters/presidio_presets.py`. `app.py` picks which one the
pipeline uses.
