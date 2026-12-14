# Evaluation guide

How we measure the whole pipeline (mask → system prompt → route → unmask) and how to run and read an
evaluation. Open work on evaluation is in [todos/evaluation.md](todos/evaluation.md). Recorded
results go in [devlog.md](devlog.md). Risk-model scoring (`scripts/eval_risk.py`) is a separate,
narrower test and isn't covered here.

## 1. What is measured

### The benchmark: PUPA

PUPA (Hugging Face `Columbia-NLP/PUPA`, file `PUPA_TNB.csv`, MIT License) comes from the PAPILLON
paper (Li et al., "PAPILLON: Privacy Preservation from Internet-based and Local Language Model
Ensembles", NAACL 2025, arXiv:2410.17127). PAPILLON studies our setup: a trusted local layer in front
of an untrusted cloud model.

Each of the 237 rows is a real user query from WildChat with:

| Column            | Meaning                                                                                |
| ----------------- | -------------------------------------------------------------------------------------- |
| `user_query`      | what the user typed                                                                    |
| `pii_units`       | the private pieces in it, lowercased, separated by `\|\|` (`rachel\|\|h&r technology`) |
| `target_response` | ChatGPT's original reply (2023)                                                        |
| `redacted_query`  | the query with each unit replaced by `[REDACTED]`                                      |

One row has no PII units and is left out. Another 30 contain non-English text (a Chinese "translate
this" instruction, a French cover-letter request, and so on) and are also left out: other languages
are out of scope, since the detector runs an English spaCy model. They're listed by row number in
`NON_ENGLISH_ROWS` in `eval_pupa.py`. That leaves 206 rows in a full run. Each row is sent as one
turn in a fresh conversation. Both kinds are dropped when the data loads, so `--limit N` runs exactly
N rows. Row numbers stay those of the dataset (counted among rows with PII), so they skip the
dropped ones: `--limit 50` runs rows 2–54.

### The scores

| Score          | Question                                                                                       | Good | Costs                            |
| -------------- | ---------------------------------------------------------------------------------------------- | ---- | -------------------------------- |
| `leak (match)` | What share of the row's PII units appear in the masked message as whole words (any case)?      | low  | nothing; always computed         |
| `quality`      | Is our reply, after unmasking, at least as good as the reference reply?                        | high | 2 judge calls per row + replies  |
| `unrestored`   | Rows whose reply still had placeholder-like tokens after unmasking (the user saw `[PERSON_1]`) | low  | replies (any router except echo) |
| `leak (judge)` | Optional: the same share as `leak (match)`, but the judge decides for each unit                | low  | 1 judge call per PII unit        |

Each score is per row, averaged over rows, and printed as a percentage.

**Leakage is measured on what the provider sees:** the masked user message (the `masked` event). The
system prompt has no user data, so it's left out.

**String match is enough for leakage in our pipeline.** Masking either replaces a span with a
placeholder or leaves it exactly as typed. It never rewords, so anything that leaks leaks verbatim,
and a text search finds it. It misses only two things, both easy to spot in the CSV:

- a unit that leaked in a partial form ("Westminster Uni" for "university of westminster");
- a typo in PUPA's labels ("univeristy of westminster" won't match a correctly spelled query).

The judge version (`--judge-leakage`) exists because PAPILLON's local model rewrites prompts, which
can leak information in other words. It's also the number the paper reports. It's off by default:
it costs a call per unit, and it makes mistakes (in one smoke run it reported "university" as leaked
when it had been masked).

**Quality is measured on what the user sees:** our final reply after unmasking, with real names
restored. The reference it's compared against is set by `--reference`:

- `unmasked` (default): the same model's reply to the same query without masking. The model, date
  and system prompt are the same, so masking is the only difference. The score means "how often
  masking costs nothing".
- `original`: PUPA's 2023 ChatGPT reply, as the paper does. Needed to compare with the paper, but a
  low score can come from the routed model differing from 2023 ChatGPT rather than from masking.

Under the `none` condition the reply already is the unmasked reply, so `original` is used there.

Replies are generated at temperature 0 (`--temperature`), so the two replies differ because of
masking, not sampling, and reruns are comparable. When masking changed nothing (the masked query
equals the original), the row is marked `unchanged` and scored 1 without a judge: its reply is the
unmasked reply. The summary then also prints `quality (masked)`, over only the rows masking changed.
That's the number to watch when tuning, since unchanged rows always score 1.

### The judge

Quality needs a judge: no string comparison can say whether one reply is as good as another.
`backend/scripts/papillon_judge.py` is PAPILLON's LLM judge, copied unchanged. For quality it asks
"is response A at least as good as response B?" twice, swapping the replies, to cancel the judge's
preference for whichever comes first. A row scores 1 when the judge prefers ours or calls them
equal, and 0 when it prefers the reference.

- The judge model is any LiteLLM name: `openai/gpt-4o-mini` (default, the paper's judge) or a local
  one such as `ollama_chat/qwen2.5:7b`.
- DSPy turns the judge's questions into prompts, so DSPy is pinned to an exact version: a different
  version could word them differently and shift the scores.
- The copied judge scores any answer not starting with "yes" as no. The summary's
  `unparsed answers` line counts quality answers that start with neither, so these show up.

### The conditions

`--condition` picks what the pipeline does to each query. Comparing conditions is the point: one
number alone means little.

| Condition          | What is sent                                                      | What it tells you                                               |
| ------------------ | ----------------------------------------------------------------- | --------------------------------------------------------------- |
| `masked` (default) | the query masked by Presidio (`--preset`), plus the system prompt | the real pipeline                                               |
| `none`             | the query unchanged, plus the system prompt                       | the ceiling: leakage near 100%                                  |
| `redacted`         | PUPA's `[REDACTED]` query, plus the system prompt                 | the paper's redaction baseline: ~0% leakage                     |
| `no_system_prompt` | the masked query, without the system prompt                       | how much the system prompt helps quality and unrestored tokens  |
| `oracle`           | masked, but spans overlapping a topic unit are kept clear         | the best a layer could do if it knew what the question is about |

`oracle` uses the existing `keep_clear` feature. It previews the masking, keeps clear every detected
span that overlaps a unit labeled topic, and sends the turn. It goes through the preview because
detector spans and PUPA's units don't line up ("the Administrative Department of H&R Technology" vs.
"h&r technology"). It runs only on labeled rows.

### Unit labels: identifying vs. topic

PUPA counts every unit as private, including what the question is about: in "write a letter about
the war in Sudan", "Sudan" counts as a leak. Masking such units hurts the answer and protects no one
([P-1](problem-points.md)). So each unit in the first 50 English rows (rows 1–54) has a label in
`backend/scripts/pupa_unit_labels.json`, with a one-line reason. Claude labeled them by reading each
row, and they haven't been reviewed by a person yet. To review one, edit its label and set
`"checked": true`.

**The labels:**

| Label         | Meaning                                                                  | Counted in                    |
| ------------- | ------------------------------------------------------------------------ | ----------------------------- |
| `identifying` | could help identify the user or a private third party                    | `leak identifying`            |
| `topic`       | a public entity the question is about; says little about who the user is | `topic masked`                |
| `ambiguous`   | both readings are plausible; needs a human decision                      | listed for review, not scored |
| `not_pii`     | not private information at all: dataset artifacts and stand-ins          | nothing                       |

**The main rule: judge the unit's role in this query, not the entity itself.** "Google" is
identifying in "during my work at Google" (row 22) and topic in "how does Google rank pages?". Ask
two questions:

1. Would knowing this unit help someone figure out who the user (or a private person they mention)
   is? If yes, it's identifying.
2. Does the assistant need it to answer, and is it public? If yes and question 1 was no, it's topic.

**The subject of a lookup is topic, famous or not.** If masking the unit leaves a question nobody
can answer ("who is [PERSON_1]", "describe the person [PERSON_1]"), it's topic (rows 12, 15). A
private person the request merely mentions is still identifying: a letter to [PERSON_1] still works.

**Identifying:**

- Names of private people: the user, colleagues, recipients, people being recommended or described
  (rows 1, 9, 10, 50).
- The user's own employers, past and present, and their teams (rows 7, 14, 22, 37).
- The user's schools and academic affiliations (rows 20, 32, 38).
- Where the user lives, works or travels: home town, work city, current location, hotel (rows 19,
  37, 38, 47).
- Contact details and ID numbers (row 20).
- Organizations tied to a private person: the employer of someone named, a candidate's hiring
  company, a doctoral supervisor (rows 16, 26, 28, 29).
- Public entities that narrow down who the user is in context, such as their employer's customers
  (row 25: CATL, BYD).

**Topic:**

- The subject of the question: a country, a public figure, a famous work, a public company or
  scholarship asked about (rows 3, 4, 34, 36, 40), and a person looked up by name, famous or not
  (rows 12, 15).
- The employer a user is applying to, and anything in a public job posting. The letter needs it,
  and many people apply to the same posting (rows 6, 18, 31, 39, 42, 43).
- Markets, jurisdictions or addressees that are public bodies (row 21: Russian Ministry of
  Education; row 22: campaign markets).
- Public historical or news accounts (rows 48, 49: royal jewelry history).

**Ambiguous:** a public place tied to a named private person's movements (row 1:
Westminster), or a product name that might point to the user's employer (row 47).

**Not PII:** placeholders left from an earlier redaction (`<presidio_anonymized_person>`), labeling
notes that aren't in the query, typos (`d` for "the"), and stand-ins (`xy` from "XYZ person").

**Limits:** the boundary is a judgment call. A job application reveals intent, a city in a business
plan may be where the user lives, and a famous company is identifying once it's the user's
employer. The ambiguous label and human review are there for those cases. Scores built on these
labels measure masking against _this_ rubric, so changing the rubric changes the numbers.

## 2. Reading results

### What the first runs showed

String-match leakage on the first 20 rows, echo router (no network):

| Condition          | `leak (match)` |
| ------------------ | -------------- |
| `none`             | 100%           |
| `masked` (default) | 18.5%          |
| `redacted`         | 0%             |

- `none` = 100% and `redacted` = 0% are sanity checks: they confirm the units are found when present
  and the scoring isn't broken.
- `masked` = 18.5% means the default Presidio preset left about a fifth of the labeled units in
  clear text. Which units leaked is in the CSV (`leak_match` > 0). That points at detector gaps, but
  also at units like a city that's the subject of the question, which masking arguably shouldn't hide
  ([P-1](problem-points.md), EVAL-3).

### Identifying vs. topic, on the 50 labeled rows

String match, echo router:

| Condition          | `leak (match)` | `leak identifying` | `topic masked` |
| ------------------ | -------------- | ------------------ | -------------- |
| `masked` (default) | 18.7%          | 17.9%              | 85.3%          |
| `oracle`           | 56.6%          | 17.9%              | 0%             |

- **Masking mostly hides the wrong things.** It masks 85% of topic units, which the answer needs, and
  still lets 18% of identifying units through. That's averaged over the 24 rows with identifying units.
- **The oracle shows the two can be separated.** Keeping topic spans clear brings topic masking to 0
  without leaking any more identifying units. The overall `leak (match)` rises to 57%, but that's
  topic units the provider should see.
- **The identifying leaks are detector and masking gaps**, the work to do next:
  - names in unusual case ("Mahsa zandiyeh", "ADEREMI BIODUN FUNMILOLA");
  - names that are also words ("May", DET-9);
  - lowercase company names ("google", "excel systems");
  - a first name in the same message as the full name ("Weijia", MASK-12).

### How to compare with the paper

A full run with `--reference original --judge-leakage`, judged by `openai/gpt-4o-mini`, is the
closest match to the paper's setup. The paper scores all 236 rows, including the 30 non-English
ones we leave out, so the numbers are close but not exactly comparable. Compare `masked` with the paper's PAPILLON and
redaction rows, and `none` with its no-privacy row. The paper's exact figures still need checking
before they're recorded (EVAL-1).

### Reading the CSV

Each run writes `backend/scripts/data/results/<condition>-<preset>-<timestamp>.csv`, one line per
row. Open it in a CSV viewer (replies span several lines). The useful columns:

- `row`: the row's position. `conversation_hash` isn't unique.
- `masked_query`: exactly what went upstream.
- `reply`: our final reply after unmasking (empty with the echo router).
- `reference`, `reference_reply`: what quality compared against.
- `leak_match`, `leak_judge`, `quality`, `quality_compare`: the scores, empty when not computed.
- `unparsed`: judge answers in this row that started with neither "yes" nor "no".
- `unchanged`: masking changed nothing, so quality was scored 1 without a judge.
- `leak_identifying`, `topic_masked`: per-row scores from the unit labels (labeled rows only).
- `ambiguous_units`, `ambiguous_leaked`: units labeled ambiguous, and those that reached the provider.
- `kept_clear`: under `oracle`, the spellings sent as typed.
- `unrestored`: leftover placeholder tokens, separated by `||`.
- `error`: the failed step (`turn`, `reference` or `judge`) and the exception type. Failed rows are
  left out of the averages and counted in the summary's `failed` line.

To find leaks, sort by `leak_match` and compare `masked_query` with the row's `pii_units` in the
dataset file (`backend/scripts/data/PUPA_TNB-*.csv`, same row order). To check a quality 0, read
`reply` next to `reference_reply`.

## 3. Running an evaluation

All commands run from `backend/`.

### One-time setup

```sh
.venv/bin/pip install -e '.[dev,presidio,eval]'    # eval = DSPy 3.3.1, for the judge
.venv/bin/python -m spacy download en_core_web_trf  # the default preset, if not already installed
```

- The dataset downloads itself on the first run into `backend/scripts/data/` (gitignored), pinned
  to one dataset commit.
- `--router openai` and OpenAI judges read `OPENAI_API_KEY`, `OPENAI_MODEL` and optional
  `OPENAI_BASE_URL` from `backend/.env`, as the app does.
- `--router ollama` and `ollama_chat/...` judges need Ollama running (`ollama serve`) with the model
  pulled (`ollama pull qwen2.5:7b`). `OLLAMA_BASE_URL` overrides `http://localhost:11434`.

### Leakage only: free, about a minute

The echo router sends nothing anywhere, so only string-match leakage is computed. Use this to tune
detector presets.

```sh
.venv/bin/python scripts/eval_pupa.py                                       # default preset, all rows
.venv/bin/python scripts/eval_pupa.py --preset default --preset high_recall  # compare presets
.venv/bin/python scripts/eval_pupa.py --condition none --limit 20           # sanity check: ~100%
.venv/bin/python scripts/eval_pupa.py --limit 20 -v                         # print every row
```

The LLM baseline has two independent switches, so four runs separate their effects (all need
Ollama; `--judge-leakage` because rewording can paraphrase a unit past the string match):

```sh
.venv/bin/python scripts/eval_pupa.py --router ollama --judge-leakage --limit 20                              # Presidio, no rewording
.venv/bin/python scripts/eval_pupa.py --router ollama --judge-leakage --limit 20 --detector llm               # LLM detector vs. Presidio
.venv/bin/python scripts/eval_pupa.py --router ollama --judge-leakage --limit 20 --rewrite llm               # rewording alone
.venv/bin/python scripts/eval_pupa.py --router ollama --judge-leakage --limit 20 --detector llm --rewrite llm # full LLM baseline
```

### Quality with local replies: the everyday run

A local model writes both replies (masked and unmasked) and GPT-4o-mini judges them: replies cost
nothing and judging is ~2 cheap calls per row. Up to a minute or more per row the first time on an
M-series laptop. Unmasked replies are then cached, so reruns only generate the masked side.

```sh
.venv/bin/python scripts/eval_pupa.py --router ollama --judge-model openai/gpt-4o-mini --limit 50
```

To measure the noise floor first, `--judge-self-check` sends each unmasked prompt twice and judges
the two replies against each other. Nothing differs but randomness, so ideally it would read 100%;
a masked quality gap smaller than the shortfall here is noise. With gpt-4o-mini replies and judge it
read 82% on 50 rows ([results.md](results.md), 2026-12-06). Run it on the same router as the runs it
calibrates: a local model at temperature 0 mostly repeats itself word for word and reads near 100%.

```sh
.venv/bin/python scripts/eval_pupa.py --router ollama --judge-model openai/gpt-4o-mini --judge-self-check --limit 50 -v
```

Use this to compare changes ("did this preset or system prompt make quality better or worse?"). A
7B model handles placeholders differently from a cloud model, so treat its numbers as relative, not
as the quality the user would get. A local judge (`ollama_chat/qwen2.5:7b`) failed validation: it
passed fluent but wrong replies (EVAL-5).

### Quality with cloud models

`--router openai` sends each masked and unmasked query to `OPENAI_MODEL`. Start small:

```sh
.venv/bin/python scripts/eval_pupa.py --router openai --limit 5 -v
```

The paper-comparable full run, about an hour and under a dollar per condition with `gpt-4o-mini`:

```sh
.venv/bin/python scripts/eval_pupa.py --router openai --reference original --judge-leakage --condition masked
.venv/bin/python scripts/eval_pupa.py --router openai --reference original --judge-leakage --condition none
```

### Checking a judge against another

`--compare-judge` scores the same reply pairs with a second judge and prints how often the two
agree, plus the rows where they don't. Read those rows to decide which judge was right.

```sh
.venv/bin/python scripts/eval_pupa.py --router ollama --judge-model ollama_chat/qwen2.5:7b \
    --compare-judge openai/gpt-4o-mini --limit 20 -v
```

### Caching

- **Judge answers:** DSPy caches them on disk (`~/.dspy_cache`). The same question to the same
  judge model is never asked twice.
- **Unmasked replies:** cached in `backend/scripts/data/reference_cache/`, one file per reply model,
  keyed by the query, the system prompt and the temperature. Editing the system prompt regenerates
  them. Delete the
  folder to force fresh replies.
- **Masked replies aren't cached.** They change with every preset or masking change, which is what
  a run measures.

### All flags

| Flag                | Default                       | Meaning                                                                   |
| ------------------- | ----------------------------- | ------------------------------------------------------------------------- |
| `--condition C`     | `masked`                      | `masked`, `none`, `redacted`, `no_system_prompt` or `oracle`              |
| `--detector D`      | `presidio`                    | `presidio`; `llm`: a local Ollama model lists the values to mask (names read `masked-llm-<preset>`); or `decision`: Presidio (`--preset`) finds spans, then a local model decides which NER spans to mask (names read `masked-<preset>-dec-<decision preset>`; rows add `detect_seconds`, `decisions`, `decision_kept`, `fell_back`) |
| `--decision-preset NAME` | `standard`               | Decision model preset from `decision_presets.py` (`standard` qwen2.5:7b, `small`, `wald` (rejected)) |
| `--preset NAME`     | `default` (`standard` for llm) | Detector preset (`presidio_presets.py` or `llm_presets.py`); repeat to run several. Ignored for `none` and `redacted` |
| `--rewrite R`       | `off`                         | `off`, or `llm`: a local Ollama model generalizes identifying detail before masking (not with `oracle`). Rewording means a paraphrased unit can leak without a string match, so add `--judge-leakage`. Result names gain `-rw-<preset>` |
| `--rewrite-preset NAME` | `standard`                | Rewriter preset from `llm_presets.py`                                     |
| `--router R`        | `echo`                        | `echo` (no network, leakage only), `openai` or `ollama`                   |
| `--reply-model M`   | `OPENAI_MODEL` / `qwen2.5:7b` | model that writes replies                                                 |
| `--temperature T`   | `0`                           | reply sampling temperature                                                |
| `--reference R`     | `unmasked`                    | quality reference: `unmasked` (our own reply) or `original` (PUPA's)      |
| `--judge-model M`   | `openai/gpt-4o-mini`          | LiteLLM model name for the judge                                          |
| `--compare-judge M` | none                          | second judge on the same pairs; prints agreement                          |
| `--judge-leakage`   | off                           | also judge leakage (1 call per PII unit)                                  |
| `--no-judge`        | off                           | no judge calls at all, even with replies                                  |
| `--judge-self-check` | off                          | no masking: send each prompt twice and judge the two replies against each other (noise floor, should be ~100%). Needs a non-echo router; ignores `--condition` and `--preset` |
| `--limit N`         | all                           | only the first N rows                                                     |
| `-v`                | off                           | print every row, not just the summary                                     |

Errors print the exception type only, never its message, since a message may quote the query.
