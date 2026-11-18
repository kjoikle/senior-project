# Evaluation

Granular items for measuring the whole pipeline: `backend/scripts/eval_pupa.py` and the copied judge
`backend/scripts/papillon_judge.py`. Risk-model scoring (`scripts/eval_risk.py`) is in
[risk.md](risk.md). Severity levels and conventions are in [README.md](README.md).

How the benchmark, judge, scores and conditions work, and how to run an evaluation, is in
[../evaluation.md](../evaluation.md).

| ID     | Item                                              | Severity |
| ------ | ------------------------------------------------- | -------- |
| EVAL-1 | No full-run baseline recorded yet                 | Medium   |
| EVAL-3 | Unit labels cover only 50 rows and are unreviewed | Medium   |
| EVAL-4 | Single-turn only                                  | Medium   |
| EVAL-5 | Local judge not validated against GPT-4o-mini     | Low      |
| EVAL-7 | Rows are run and judged one at a time             | Low      |

---

## Medium

### EVAL-1. No full-run baseline recorded yet

Only smoke runs so far (up to 20 rows). Two baselines are missing:

- **Paper-comparable:** all 206 English rows with `--router openai --reference original --judge-leakage`
  for `masked` and `none`, recorded in the devlog next to the paper's numbers. Check the paper's
  figures first (the plan noted 85.5 quality / 7.5 leakage and 77.2 for redaction, plus an
  unexplained 88.2).
- **Our own:** a fixed subset judged locally, the reference point for tuning presets and the system
  prompt.

### EVAL-3. Unit labels cover only 50 rows and are unreviewed

`backend/scripts/pupa_unit_labels.json` labels the units of the first 50 English rows, 1–54 (identifying, topic,
ambiguous, not_pii; rubric in [../evaluation.md](../evaluation.md)), which gives `leak identifying`,
`topic masked` and the `oracle` condition. Left: a person reviews the labels (the 5 ambiguous ones
first) and sets `checked`, and then the labels are extended to all 206 English rows.

### EVAL-4. Single-turn only

Every row is a fresh one-turn conversation, so vault reuse across turns, name-part matching and
unmasking of earlier placeholders are never exercised. Replay multi-turn conversations from
WildChat (https://huggingface.co/datasets/allenai/WildChat) through one conversation each.

## Low

### EVAL-5. Local judge not validated against GPT-4o-mini

Pilot (2026-11-08, first 10 rows, qwen2.5:7b replies): qwen2.5:7b as judge agreed with
GPT-4o-mini on 5/10 rows, and every disagreement was the local judge calling the masked reply as
good (90% vs. 40% quality). Reading rows 1–5 confirmed GPT-4o-mini was right: the masked replies the
local judge passed were fluent but wrong (an untranslated phrase, a generic letter with no content,
an invented film plot). The 7B judge rates fluency and format, not correctness, and PAPILLON's
both-orders scoring turns "yes, yes" into a 1. Use local replies with
`--judge-model openai/gpt-4o-mini` (~2 cheap calls per row). A larger local judge can be tried with
`--compare-judge`.

### EVAL-7. Rows are run and judged one at a time

A full judged run takes about an hour per condition (~15 s per row). Fine for occasional runs.
Parallelize turns and judge calls if runs get frequent.
