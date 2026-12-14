# Dev log

Running record of significant design decisions and testing results, newest first. Only big
changes (a new component, a new service, a change to how the pipeline behaves) or decisions that
took real deliberation. Small fixes and config details don't belong here. Each entry has a date, a
one-line problem, and the fix or decision in a line or two. Not a substitute for
`todos/` (open work) or `problem-points.md` (standing risks).

Format:

```
## YYYY-MM-DD: short title
**Issue/test:** what came up.
**Decision/result:** what we did and why.
```

<!-- New entries go below this line. -->

## 2026-12-08: judged decision run redone with the current decision stage
**Issue/test:** paper's quality table used the 11-26 decision run (55.6% essential masked), older than the detection table's (46.9%).
**Decision/result:** reran judged: 6.5% / 46.9% / quality 58.0% [44, 71] (was 52.0%). Paper tables and figure updated; caption caveat dropped.

## 2026-12-06: paper tables split detection-only from end-to-end quality
**Issue/test:** detector numbers mixed label versions (n=22 vs 25) and latency setups (short test messages vs PUPA prompts).
**Decision/result:** reran every detector on the same 50 rows (echo) for detection and latency; judged runs rescored with current labels. `docs/paper/detector_comparison.tex`.

## 2026-12-06: judge noise ceiling is 82%
**Issue/test:** `--judge-self-check` with gpt-4o-mini replies and judge, 50 rows: two replies to the same unmasked prompt.
**Decision/result:** 82% quality (95% CI 69–90%), not ~100%. Read all quality numbers against 82%; gaps under ~18 points are noise.

## 2026-11-26: decision detector is the app default, with a two-phase preview and a toggle
**Issue/test:** wiring trf + the decision model into the UI. The model's topic spans would vanish from the preview, it's
too slow to run on every keystroke, and it's a 7B model that won't run on every machine.
**Decision/result:** `detect()` tags every span (`Span.decision`). Topic chips start out "sent as is" and the user can mask them
(`mask_anyway`). The preview shows the trf pass first, then decisions, and those are cached by text so the send reuses them.
A "Smart masking" switch (`decide=false`) masks everything trf finds. A send decides only if the user saw the decided
preview, so a stale preview only masks more. Risk default is now `ollama`.

## 2026-11-26: decision threshold stays 0.3; lookup rule
**Issue/test:** threshold sweep replayed from saved p(mask) (50 rows): leaks stay at 6.2–6.9% from 0.05 to 0.4 (mostly words trf
never flags), topic masking falls from 66% to 53%, and leaks pass 8% from 0.5.
**Decision/result:** keep 0.3. Added a rule: when the whole message is a lookup ("who is X", "describe the
person X"), X is kept clear without asking the model. It fixed rows 12 and 15 with no other change (topic masked 54% → 47%).

## 2026-11-26: Wald-4B rejected as the decision model
**Issue/test:** can a 4B decision tune (`wald`, Qwen3.5) replace qwen2.5:7b? With thinking on, it reasoned
before the JSON, so logprobs didn't line up; we added `think=False` to its preset. 50 PUPA rows, echo.
**Decision/result:** rejected. Identifying leaks were 27% (7b: 6.5%), with topics masked at 21% (7b: 54%); it kept
resume employers, schools and towns clear. The speed was the same (0.47 s per word, 1.3 s per message).
qwen2.5:7b stays the default.

## 2026-11-26: rubric: an applied-to company and a looked-up name are topic
**Issue/test:** EVAL-3 review of rows 6, 12, 15 and 38, the topic losses left in the decision run.
**Decision/result:** the benchmark is whether masking makes the prompt useless. A company the user
applies to and a person looked up by name ("who is X", famous or not) are topic; row 38's labels hold.
Rewording the decision prompt to match didn't move those rows and raised identifying leaks to 11–14%, so it
was reverted (DET-24).

## 2026-11-26: decision detector judged run (gpt-4o-mini, 50 rows)
**Issue/test:** does the decision stage recover quality? Judged with `--router openai`.
**Decision/result:** quality was 52% overall and 57.7% on topic rows (trf: 40% / 34.6%, oracle: 64% / 76.9%), with identifying
leaks at 6.5%. That's just under the ~60% bar. Of the remaining topic losses, about half are label disputes (a company the user applied to,
"who is <non-famous name>"), plus one URL that is always masked (DET-24).

## 2026-11-26: decision detector (trf spans + qwen2.5:7b labels each spelling)
**Issue/test:** build the planned decision stage. On probes, yes/no answers came back "no" for almost
everything, and batching all of a message's words leaked a resume's employers. Labels per word, one
request each, fixed both.
**Decision/result:** `DecisionDetector` (eval and `try_mask` only). On the first 50 PUPA rows (echo):
identifying leaks 6.5% (trf 5.6%), topics masked 56% (trf 100%), median 1.9 s per message. Next: the
judged run.

## 2026-11-26: next detector is trf spans + a local yes/no decision per span; rewrite dropped
**Issue/test:** trf's quality loss is topic masking (P-1). The `oracle` condition on trf (50 rows, gpt-4o-mini)
went from 40% to 64% quality overall and 35% to 77% on topic rows (13 rows fixed, 2 broken). Identifying
leakage stayed about the same (6.4% → 5.6%, the same six rows). The LLM rewriter added no quality
(12 rows worse, 9 better) and doubled the time.
**Decision/result:** build a decision stage on trf: a local model answers "is this the user's own…" for each span.
It must reach ≥ ~60% quality on topic rows with identifying leakage ≤ ~8%. The rewriter stays off.

## 2026-11-26: spaCy `trf` is the Presidio NER model
**Issue/test:** DET-5, pick between `lg` (`default`), `trf` and `gliner`. PUPA, 50 rows: identifying
leakage was 6.4% for `trf`, 18.6% for `lg` and 22.5% for `gliner`. In the judged runs `trf` leaked 8.3% (1.4% with the LLM rewriter).
**Decision/result:** `trf` wins, at a quality cost (100% of topics masked, P-1). GLiNER is shelved
(its runs were skewed by DET-20); the other presets stay for comparison.

## 2026-11-17: spaCy trf and GLiNER as Presidio presets; `PRIVACY_LAYER_PRESIDIO_PRESET`
**Issue/test:** DET-5 needs NER backends to compare, and `app.py` hard-coded the `default` preset.
**Decision/result:** `trf` (spaCy transformer) and `gliner` (GLiNER replaces `SpacyRecognizer`, regex
recognizers unchanged) presets, picked by a new `PRIVACY_LAYER_PRESIDIO_PRESET`. It's separate from
`PRIVACY_LAYER_DETECTOR_PRESET` because that one names LLM presets and is often already set.

## 2026-11-17: Split the LLM baseline into a rewriter and an LLM detector
**Issue/test:** One Ollama call both reworded and listed PII, so an eval couldn't tell the two effects
apart, and the combined prompt made qwen2.5:7b delete names ("hello my name is kaitlyn oikle" → "hello").
**Decision/result:** Two independent options: `Rewriter` only rewords and keeps values verbatim for
masking (`PRIVACY_LAYER_REWRITE=llm`), and `OllamaDetector` sits behind `Detector`, one for one with
Presidio (`PRIVACY_LAYER_DETECTOR=llm`). Smoke test: the detector masks the kaitlyn example, and the new
rewrite prompt keeps names and generalizes "ICU nurse" and "34". Merge them back into one call if two
calls prove too slow.

## 2026-11-17: LLM rewriter as a detection baseline
**Issue/test:** Want a baseline for replacing Presidio with an LLM that can also reword, not only mask.
**Decision/result:** Optional `Rewriter` port (pipeline step before `mask()`): a local Ollama model
rephrases the clear message and lists values left in it; `mask()` runs on the rephrasing, so the vault,
`keep_clear` and the `MaskedText` invariant are unchanged. `PRIVACY_LAYER_DETECTOR=llm` / `eval_pupa.py --detector llm`.

## 2026-11-13: Eval: English only
**Issue/test:** 30 of 236 PUPA rows contain non-English text. The English spaCy model masks whole
foreign phrases, including the instruction itself (row 42), which drags quality down.
**Decision/result:** other languages are out of scope. `eval_pupa.py` skips those rows
(`NON_ENGLISH_ROWS`), so a full run is 206 rows. The 2026-11-13 baseline still includes 4 of them.

## 2026-11-09: Eval: identifying vs. topic unit labels and an oracle condition
**Issue/test:** PUPA counts the subject of a question ("Sudan") as a leak, so leakage and quality
couldn't separate real privacy failures from over-masking.
**Decision/result:** Claude labeled the first 50 rows' units by hand (rubric in `evaluation.md`).
Default masking hides 85% of topic units yet leaks 18% of identifying ones; an oracle `keep_clear`
condition gets topic masking to 0 with no extra identifying leaks. Found MASK-12 along the way.

## 2026-11-08: Eval: string-match leakage, own-reply quality, local judge fails pilot
**Issue/test:** judge leakage cost a call per PII unit, and quality against PUPA's 2023 reply mixed
masking's cost with model differences. A local qwen2.5:7b judge agreed with GPT-4o-mini on 5/10 rows.
**Decision/result:** leakage is string match by default (masking never rewords, so leaks are verbatim);
quality compares to the same model's unmasked reply. Frequent runs: local replies, GPT-4o-mini judge.

## 2026-11-08: Evaluation on PUPA with PAPILLON's judge
**Issue/test:** needed an end-to-end leakage and quality measure that rests on published work.
**Decision/result:** `scripts/eval_pupa.py` runs PUPA (237 WildChat rows with labeled PII) through
our pipeline and scores it with PAPILLON's LLM judge, copied unchanged into `papillon_judge.py`, so
numbers compare to the paper's. The driver is our own (theirs is hard-coded to their pipeline). DSPy
is pinned to 3.3.1 (`eval` extra) since it formats the judge's prompts. Added offline string-match
leakage alongside the judge. First 20 rows, string match: none 100%, masked (default) 18.5%,
redacted 0%.

## 2026-10-24: Multiple chats: conversation sidebar
**Issue/test:** the UI could only reach the conversation in its URL; the backend couldn't list them.
**Decision/result:** `GET /conversations` (titles are the first *masked* message, empty chats left
out) and `DELETE /conversations/{id}` (409 while a turn holds the lock, since its commit would
re-save the chat). The sidebar blocks switching mid-reply instead of aborting the turn.

## 2026-10-24: System prompt v6: one notation for anything the model doesn't have
**Issue/test:** v5 fixed the email sign-off (1.5) but put `[P1]` in the initials column (1.1):
its curly-brace rule covered only details the user must fill in, not values derived from hidden ones.
**Decision/result:** general rules instead of cases: only the privacy system creates square
brackets, and anything missing (never given, or derived from a hidden value) is a lowercase
curly-brace description (`{initials}`).

## 2026-10-24: System prompt v5: shorter, numbered, with an example
**Issue/test:** v4 still signed an email `[Your Name]` (test 1.5): an abstract rule loses to a
strong habit, and the rules were buried in 400+ words.
**Decision/result:** rewrote it as five numbered rules (225 words) with the email sign-off as a
literal example of a `{your name}` blank. Same rules as v4, nothing dropped.

## 2026-10-24: System prompt v4: curly-brace fill-in blanks
**Issue/test:** asked for an email, the model still wrote `[CONTACT_INFORMATION]` despite v3's ban
on template blanks (test 1.5), which also fired the unrestored-token warning.
**Decision/result:** stop fighting it: v4 allows blanks for details nobody gave, written as
lowercase words in curly braces (`{your phone number}`), which no placeholder pattern matches.
Square brackets stay reserved for placeholders.

## 2026-10-24: Masked values stay out of the privacy report
**Issue/test:** should findings and inferences mention values that were masked ("you shared an
email address, now masked")?
**Decision/result:** no. Both local-model prompts treat placeholders as out of scope: no findings
or inferences about a placeholder, the fact of masking, or guesses at what it stands for. Clear text
around a placeholder is still reported ("my landlord, [PERSON_2]" → renter). The report's
masked-entity count is unchanged.

## 2026-10-24: Local risk analysis (Ollama) and on-demand inferences
**Issue/test:** build step 4. What should the analyzer read, when should it run, and what happens
when it fails?
**Decision/result:** `RiskAnalyzer` now has `analyze(MaskedText)` (the new user message only, not
the whole prompt) and `infer(list[MaskedMessage])`. Findings stream after send, carry an optional
quote (dropped by `steps/risk.py` unless verbatim) and a safer phrasing. Inferences are computed
when the report page opens (`GET /conversations/{id}/inferences`) and cached until the next turn.
Risk protects nothing, so unlike other steps it fails open: a `risk_unavailable` event, and the turn
commits. `OllamaRiskAnalyzer` uses Ollama's REST API over httpx (no SDK), with `standard` (7B) /
`small` (3B) presets.

## 2026-10-23: User-controlled masking (live preview + keep clear)
**Issue/test:** the detector masks the subject of the question ("CEO of Apple", "translate to
Spanish"), and an allow list would also leak "I work at Apple" (P-1).
**Decision/result:** a live, debounced preview under the composer (`POST
/conversations/{id}/preview`, a dry run on a vault copy) shows detected items as chips. Clicking
one sends that spelling as is for the rest of the conversation (`keep_clear`, applied inside
`mask()` and committed with the turn). `MaskedText` now means "approved for upstream". A stale
preview can only cause more masking, never less. Limit: the choice is per spelling, not per
occurrence (PIPE-13).

## 2026-10-23: Unrestored-token warning and system prompt v3
**Issue/test:** with prompt v2, tests 1.4 and 4.2 failed: the subject of the question was masked
(P-1), the model didn't say it couldn't answer, and it made up `[CEO_NAME]`, which was shown raw.
**Decision/result:** prompt v3 asks the model to name what was hidden and bans template blanks.
After unmasking, the pipeline also flags leftover bracketed tokens (a new `unrestored` event,
stored on the turn), and the UI shows a note under the reply. That catches what the prompt misses.
The real fix for P-1, letting the user unmask spans before sending, is now the high-priority next
initiative (PIPE-11, UI-5).

## 2026-10-23: System prompt for placeholders
**Issue/test:** test case 1.1 (table of names with initials) failed with the real model; the model
doesn't know what `[PERSON_1]` means.
**Decision/result:** added a fixed system prompt (`steps/system_prompt.py`) as a `Transform`, so
every router gets it. It isn't stored in history. It's the one `MaskedText` not made by `mask()`,
which is OK because it holds no user input. Retest pending; anything that still fails goes to
MASK-4 (tolerant unmasking). Test cases are in `docs/test-conversations.md`.

## 2026-10-23: Real routers: Lambda proxy and direct OpenAI
**Issue/test:** replace `EchoRouter`; decide on the provider, where the key lives, and whether
streaming is needed.
**Decision/result:** a hosted proxy on AWS Lambda (`router-lambda/`, deployed with SAM) holds the
provider key; the local backend only has a bearer token. There's also a direct `OpenAIRouter` for
development. Both use the OpenAI-compatible API, so OpenAI now and OpenRouter later is just a
config change. No streaming in v1: a router returns the whole reply as one chunk, and the pipeline
and UI work unchanged (PIPE-7). Selected with `PRIVACY_LAYER_ROUTER` in `backend/.env`.
