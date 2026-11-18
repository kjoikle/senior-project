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
| 2026-11-17 | masked    | default | echo (echo) | none | - | 46 | 19.9% | 18.6% (n=22) | 85.3% (n=26) | - | - | - | - | [csv](../backend/eval_results/2026-11-17-masked-default-echo-50.csv), [txt](../backend/eval_results/2026-11-17-masked-default-echo-50.txt) |
| 2026-11-17 | masked    | trf | echo (echo) | none | - | 46 | 7.6% | 6.4% (n=22) | 100.0% (n=26) | - | - | - | - | [csv](../backend/eval_results/2026-11-17-masked-trf-echo-50.csv), [txt](../backend/eval_results/2026-11-17-masked-trf-echo-50.txt) |
| 2026-11-17 | masked    | gliner | echo (echo) | none | - | 46 | 30.0% | 22.5% (n=22) | 69.9% (n=26) | - | - | - | - | [csv](../backend/eval_results/2026-11-17-masked-gliner-echo-50.csv), [txt](../backend/eval_results/2026-11-17-masked-gliner-echo-50.txt) |
| 2026-11-13 | masked    | default | gpt-4o-mini (openai)  | gpt-4o-mini | unmasked  | 50   | 18.7%        | 17.8% (n=24)     | 86.3% (n=28) | 42.0%   | 35.6% (n=45)     | 5         | 4/50       | [csv](../backend/eval_results/2026-11-13-masked-default-openai-50.csv), [txt](../backend/eval_results/2026-11-13-masked-default-openai-50.txt) |

## Notes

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
