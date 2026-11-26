# Backend

Local privacy layer service (Python). Architecture and invariants are in
[`docs/handoff.md`](../docs/handoff.md); Presidio notes are in
[`docs/presidio-reference.md`](../docs/presidio-reference.md).

## Setup

Requires Python 3.11+. From a fresh clone, run these from `backend/`:

```sh
# 1. Virtual environment
python3 -m venv .venv
source .venv/bin/activate        # optional; otherwise prefix commands with .venv/bin/

# 2. Python dependencies (declared in pyproject.toml; -e installs this package in editable mode)
pip install -e '.[dev,presidio]'

# 3. The spaCy NER models, which are not pip dependencies. trf (~460MB, pulls in torch) is the
#    default preset; lg (~560MB) backs the `default` preset and the Presidio tests.
python -m spacy download en_core_web_trf
python -m spacy download en_core_web_lg

# 4. Local settings (gitignored): router, keys, risk analyzer
cp .env.example .env
```

Step 2 has to run from `backend/`: the `.` is the path to the package being installed.
Activating the venv only decides *which* pip runs, not *what* it installs. From the repo root,
use `pip install -e 'backend[dev,presidio]'` instead. Steps 3 and 5 work from any directory.

5. **Optional: real risk analysis.** Without it, `PRIVACY_LAYER_RISK=fake` (the default)
   produces no findings. To use a local model, install [Ollama](https://ollama.com), then:

   ```sh
   brew install ollama          # or the installer from ollama.com
   ollama serve                 # leave running (the desktop app does this for you)
   ollama pull qwen2.5:7b       # the `standard` preset (~5GB)
   ollama pull qwen2.5:3b       # the `small` preset (~2GB)
   ```

   Then set `PRIVACY_LAYER_RISK=ollama` (and optionally `PRIVACY_LAYER_RISK_PRESET=small`) in
   `.env`. Presets live in `privacy_layer/adapters/risk_presets.py`.

The `spacy_small` detector preset also needs `en_core_web_sm`:

```sh
python -m spacy download en_core_web_sm
```

The `gliner` presets (set `PRIVACY_LAYER_PRESIDIO_PRESET` in `.env`) need one more install,
which pulls in torch (~1GB).

```sh
pip install -e '.[gliner]'                  # gliner: run from backend/
```

`gliner` downloads `knowledgator/gliner-pii-base-v1.0` from Hugging Face on the
first start. That's the only network call it makes: user text never leaves the
machine. After the first download, `HF_HUB_OFFLINE=1` keeps it offline.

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

## Trying the risk analyzer

Needs Ollama running and the models pulled (setup step 5). Masks the text with Presidio, then
prints each preset's findings and latency side by side; `--model` tries any pulled model,
`--infer` treats each argument as a message and prints the conversation profile:

```sh
.venv/bin/python -m privacy_layer.try_risk --preset standard --preset small \
  "I'm a 34-year-old nurse at St. Mary's in Boise, diagnosed with type 1 diabetes last spring."
```

To score presets against the labeled messages in `scripts/risk_cases.json` (category recall, false
positives on harmless messages, valid quotes, latency):

```sh
.venv/bin/python scripts/eval_risk.py            # all presets; add -v to see every case
```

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
`privacy_layer/adapters/presidio_presets.py`. `app.py` uses the one named by
`PRIVACY_LAYER_PRESIDIO_PRESET` (default `trf`; the preset named `default` is spaCy `lg`).
