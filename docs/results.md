# Evaluation results

Recorded PUPA runs worth keeping, newest first. How the scores and conditions work is in
[evaluation.md](evaluation.md). The raw files for each run (per-row CSV and the printed summary)
are in [`backend/eval_results/`](../backend/eval_results/). Smoke runs stay in the gitignored
`backend/scripts/data/results/`.

To add a run: copy its CSV and summary into `backend/eval_results/` as
`YYYY-MM-DD-<condition>-<preset>-<router>-<rows>.{csv,txt}` and add a row below.

## Runs

| Date       | Condition | Preset  | Replies (router)      | Judge       | Reference | Rows | leak (match) | leak identifying | topic masked | quality | quality (masked) | unchanged | unrestored | Files                                                                    |
| ---------- | --------- | ------- | --------------------- | ----------- | --------- | ---- | ------------ | ---------------- | ------------ | ------- | ---------------- | --------- | ---------- | ------------------------------------------------------------------------ |
| 2026-12-08 | masked | trf + decision (standard) | gpt-4o-mini (openai) | gpt-4o-mini | unmasked | 50 | 35.2% | 6.5% (n=25) | 46.9% (n=27) | 58.0% | 41.7% (n=36) | 14 | 4/50 | [csv](../backend/eval_results/2026-12-08-masked-trf-dec-standard-openai-50.csv), [txt](../backend/eval_results/2026-12-08-masked-trf-dec-standard-openai-50.txt) |
| 2026-12-06 | judge-self-check | - | gpt-4o-mini (openai) | gpt-4o-mini | unmasked | 50 | 96.7% | 98.7% (n=25) | 0.0% (n=27) | 82.0% | - | 10 same text | 6/50 | [csv](../backend/eval_results/2026-12-06-judge-self-check-openai-50.csv), [txt](../backend/eval_results/2026-12-06-judge-self-check-openai-50.txt) |
| 2026-11-17 | masked    | default | echo (echo) | none | - | 46 | 19.9% | 18.6% (n=22) | 85.3% (n=26) | - | - | - | - | [csv](../backend/eval_results/2026-11-17-masked-default-echo-50.csv), [txt](../backend/eval_results/2026-11-17-masked-default-echo-50.txt) |
| 2026-11-17 | masked    | trf | echo (echo) | none | - | 46 | 7.6% | 6.4% (n=22) | 100.0% (n=26) | - | - | - | - | [csv](../backend/eval_results/2026-11-17-masked-trf-echo-50.csv), [txt](../backend/eval_results/2026-11-17-masked-trf-echo-50.txt) |
| 2026-11-17 | masked    | gliner | echo (echo) | none | - | 46 | 30.0% | 22.5% (n=22) | 69.9% (n=26) | - | - | - | - | [csv](../backend/eval_results/2026-11-17-masked-gliner-echo-50.csv), [txt](../backend/eval_results/2026-11-17-masked-gliner-echo-50.txt) |
| 2026-11-13 | masked    | default | gpt-4o-mini (openai)  | gpt-4o-mini | unmasked  | 50   | 18.7%        | 17.8% (n=24)     | 86.3% (n=28) | 42.0%   | 35.6% (n=45)     | 5         | 4/50       | [csv](../backend/eval_results/2026-11-13-masked-default-openai-50.csv), [txt](../backend/eval_results/2026-11-13-masked-default-openai-50.txt) |

## Notes

- **2026-12-08, `trf` + decision judged rerun, 50 rows, gpt-4o-mini replies and judge:** reran the
  judged decision run with the current decision stage so the paper's quality table and figure match the
  detection-only table. Identifying leak 6.5%, topics masked 46.9% (same as the 12-06 echo run),
  quality 58.0% (Wilson 95% CI 44–71%), up from 52.0% / 55.6% topics masked in the 11-26 run. The
  change is inside the CI. 92 of 215 spellings kept clear, no fallbacks, median detect 1.34 s.
- **2026-12-06, all detectors, 50 rows, echo, no judge, current labels (n=25 / 27):** one pass per
  detector for the paper's Table 1 (`docs/paper/detector_comparison.tex`), timed the same way on the same
  rows. Identifying leak / topics masked / median (p90) detect: `lg` 18.3% / 83.7% / 8 ms (65 ms),
  `trf` 5.6% / 100% / 23 ms (157 ms), `gliner` 19.8% / 70.6% / 73 ms (550 ms), LLM detector 26.7% /
  20.4% / 1.39 s (5.41 s), `trf` + decision 6.5% / 46.9% / 1.25 s (6.75 s). The decision run masks
  fewer topics than the 11-26 judged run (55.6%), which predates later decision-stage changes. The
  11-17 judged runs' leakage was rescored on their saved prompts with the current labels: `trf` 5.6%,
  `trf` + rewrite 2.8%, LLM 26.7%, LLM + rewrite 27.0%. CSVs are in `backend/scripts/data/results/`
  (`*-20261206-11*.csv`).
- **2026-12-06, judge self-check (noise ceiling), 50 rows, gpt-4o-mini replies and judge:** each
  unmasked prompt answered twice and the two replies judged against each other. Quality was 82%
  (95% CI 69–90%), not ~100%: the judge rated one sample worse than the other in 9 of 50 rows (7, 12,
  16, 19, 27, 31, 40, 49, 51), none of them identical pairs (10/50 were). So 82% is the practical
  ceiling for every quality number above, and gaps under ~18 points between runs are within judge
  and sampling noise. An earlier Ollama run (qwen2.5:7b, temperature 0) gave mostly identical pairs
  and measured only judge consistency, so it isn't a valid ceiling for the cloud runs.
- **2026-11-17, NER presets (default / trf / gliner), 50 rows, echo, no judge:** first DET-5
  comparison. spaCy `trf` cuts identifying leakage from 18.6% to 6.4% but masks every topic unit
  (100%, vs 85% for `lg`), so it likely hurts quality more ([P-1](problem-points.md)); needs a judged
  run. `gliner` at its starting thresholds (GLiNER 0.4, Presidio 0.5) leaks more (22.5%) and masks
  fewer topics (70%): it needs threshold tuning before it's a fair comparison. Run times above
  include model load. Per-message `detect()` latency, measured apart from the eval on 1-3 sentence
  messages after loading (arm64 Mac, CPU): `lg` ~5 ms median, `trf` ~17 ms, `gliner` ~39 ms.
- **2026-11-13, masked-default, 50 rows:** first baseline with cloud replies. Leakage matches the
  earlier echo runs (~18%). Quality is low: the masked reply was at least as good as the unmasked one
  in only 42% of rows (35.6% of rows masking changed). Topic units are almost all masked (86%), a
  likely cause ([P-1](problem-points.md)); an `oracle` run on the same rows would show how much.
  Unit labels are not yet reviewed (EVAL-3). Took 899 s. This run includes 4 non-English rows
  (1, 9, 42, 48), all quality 0. Later runs skip them, so compare those runs with this one only
  after dropping these 4 rows from it.
