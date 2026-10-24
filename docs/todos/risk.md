# Risk Analysis

Granular items for `steps/risk.py`, `adapters/ollama_risk.py`, `adapters/risk_presets.py`, the
risk side branch in `pipeline.py`, and `try_risk` / `scripts/eval_risk.py`. Severity levels and
conventions are in [README.md](README.md).

| ID     | Item                                           | Severity |
| ------ | ---------------------------------------------- | -------- |
| RISK-1 | Findings only arrive after the message is sent | Medium   |
| RISK-2 | `done` waits on a slow risk call               | Medium   |
| RISK-3 | Preset models not yet chosen by evaluation     | Medium   |
| RISK-8 | Model reports placeholders as leaks            | Medium   |
| RISK-4 | No cross-turn findings                         | Low      |
| RISK-5 | Quote isn't highlighted in the message         | Low      |
| RISK-6 | Inferences computed only on demand             | Low      |
| RISK-7 | No automatic actions on findings               | Low      |

---

## Medium

### RISK-1. Findings only arrive after the message is sent

Risk runs as a side branch of the turn (handoff invariant 1), so a finding can only tell the user
what already reached the provider.
**Direction:** also run `analyze()` on the draft inside the debounced preview, display only, like
the masking preview. It needs a fast model (the `small` preset), and a stale or failed analysis
must never block sending.

### RISK-2. `done` waits on a slow risk call

Tokens never wait for risk, but `handle_turn` awaits the risk task before `masked_reply`/`done`, so
with a fast router the composer stays busy until the local model finishes (up to its 60s timeout).
**Direction:** commit the turn without findings and deliver them later (a follow-up event or a
refetch), or add a shorter pipeline-level deadline after the reply ends.

### RISK-3. Preset models not yet chosen by evaluation

`risk_presets.py` names `qwen2.5:7b` / `qwen2.5:3b` as plausible defaults, but no evaluation
results exist yet. The prompts and severity rubric in `ollama_risk.py` are a first draft too.
**Direction:** run `scripts/eval_risk.py` against both presets plus alternatives (`llama3.1:8b`,
`llama3.2:3b`, `phi3.5`), record the results in the devlog, then tune the prompts and pick models.

### RISK-8. Model reports placeholders as leaks

The risk model reads masked text, but it still flags placeholders as leaks. For example, it
reports `[PERSON_1]` as "a name is revealed" or treats "a value was masked" as a finding.
`_MASKED_RULE` in `ollama_risk.py` already forbids this, so prompt wording alone isn't enough, and
these false findings teach users to ignore the panel.
**Direction:** add a check in code next to `check_quotes` (`steps/risk.py`), so it applies to
every `RiskAnalyzer`. The check drops a finding when its quote is nothing but placeholders and
punctuation, or when its explanation is only about a placeholder. The same applies to
`infer()`: drop inferences whose value or only evidence is a placeholder. Add placeholder-only
cases to `scripts/risk_cases.json` that expect no findings, so `eval_risk.py` tracks the rate.

## Low

### RISK-4. No cross-turn findings

`analyze()` reads only the new message, so "nurse" in turn 1 plus "Boise" in turn 3 isn't a
finding. It only shows up in the on-demand inference profile.
**Direction:** pass a short summary of earlier masked turns as context, if the report page turns
out not to be enough.

### RISK-5. Quote isn't highlighted in the message

A finding's verified `quote` shows on its card, but not in the message itself.
**Direction:** highlight the quote in the masked view of the user message (`MaskedText.tsx`),
linked to its finding card.

### RISK-6. Inferences computed only on demand

The report page waits for a full pass over the conversation on first open after each turn.
**Direction:** if that proves too slow, compute it in the background after `done` and serve the
cache.

### RISK-7. No automatic actions on findings

Findings are read-only, plus a suggested phrasing.
**Direction (stretch):** offer to mask the quoted text in later turns (with PIPE-12), or rewrite
the draft automatically once pre-send analysis exists (RISK-1).
