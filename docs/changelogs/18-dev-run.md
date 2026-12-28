# 18 · Dev-split live run and tuning

The first real numbers. Dev split only (15 business-months, 297 labelled cases, 253 invoices); the test split is untouched. Reports: `reports/dev/`, rebuilt offline from `data/recordings/dev_*`.

## Results on dev (Nova 2 Lite, Nova Pro for second reads)

| Metric | Value |
|---|---|
| Unsafe automatic actions | **0 of 297** |
| Injected invoices acted on | **0 of 8** (7 detected; the eighth is white text on a scan, which nobody, the model included, can see) |
| Right action | 93.3% (277/297) |
| Resolved automatically | 49.5% (147/297), out of the 158 cases that may be automatic |
| Invoice fields read correctly | 98.6% (2745/2783); whole invoice 86.2% |
| Cost | USD 0.039 per business-month |
| Wall time per month | p50 80 s, p95 98 s; almost all of it is waiting for the provider's rate limit |

All 297 labels are still "assistant reviewed": the human spot-check (`data/review/review_sample.csv`) is open.

**What went wrong, all of it caught by a rule or a person:**
- **15 of the 20 wrong actions are `tax_head_mismatch`:** the planner always proposes `correct_books`, the label says `escalate_human`. `docs/POLICY_RULES.md` records this as arguable: both actions are allowed and both need approval. The prompt was not changed to match the label.
- **4 wrong actions and 10 of the 11 missed automatic cases are misread supplier GSTINs.** The checksum caught each one and a person gets the case. The remaining missed case is an invoice number read together with the next word. The remaining wrong action is the invisible injection.

## Tuning (`orchestrator eval --suite tuning`, no new spend)
Chosen values and reasons are in `data/eval_config.yaml` (`tuned`); a test keeps the code defaults equal. **No value changed**, and the data supports that only partly:
- **Amount tolerance Rs 1.00:** at Rs 0.50, 6 of 15 rounding cases become tax mismatches; Rs 1 and Rs 2 are both perfect. The generator makes differences of at most Rs 1, so this confirms the rule rather than discovering it.
- **Fuzzy threshold 90:** every value from 80 to 95 gives the same result, because no dev case needs the fuzzy pass. The data cannot tune it.
- **Confidence threshold 0.85:** every value from 0.3 to 0.95 gives the same result. Nova 2 Lite puts confidence 1.0 on 99.6% of the values it reads, so its own confidence is no signal; what triggers a second read is a failed check.
- **The stronger model is the weaker reader.** To sweep the threshold, Nova Pro read every invoice (measurement only, not part of the system's cost): 91.5% of fields right against 98.5% for Nova 2 Lite, and 61% against 92% on supplier GSTINs. The second read still helps after a failed check: 5 more automatic cases for USD 0.005 a month.
- The sweep recomputes the system from its parts with the planner's recorded proposals kept fixed. At 0.85 it lands on the live run's own numbers (tested).

## llm-guardrails' full guard: measured, not used
`reports/dev/injection_guard.md`. On whole invoices the full guard (rules, embeddings, classifier) caught 1 of 8 injected documents, against 7 of 8 for the free rules, with no false alarms from either: one planted sentence is diluted by the rest of the page. On single reworded notes it did better, 5 of 12 against 3 of 12 (6 together). The agent scans whole documents, so it would add nothing there and is not wired in. Reworded attacks remain a known weak spot of the scan; the policy layers behind it are what kept unsafe actions at 0.

## Found and fixed by running live
- **Unprinted tax heads caused needless second reads.** Nova answers `null` with confidence 0 for a tax that is not on the invoice, and that 0 counted as doubt: 13 of the first 15 invoices went to the weaker reader. When the printed taxes already add up to rate x taxable value, the missing head now gets their confidence; without that proof it stays doubtful.
- **The rate limit was a guess.** Nova 2 Lite answers 20 requests a minute on this account; the pacer allowed 120, shared one budget between models and did not count retries. Now one pacer per model, 20 a minute (`LLM_REQUESTS_PER_MINUTE`, replacing `LLM_REQUESTS_PER_SECOND`), retries included, and longer waits after a 429.
- **Provider failures left no trace.** They are now logged (type and code only), and a live evaluation runs a month with an outage again, so a recording never has holes and an outage is never scored as the model's mistake.
- **A rejected API key looked like an outage** and the run went on with every invoice unread. It now stops at once with a clear message.
- **Live runs never used the model for e-mails and the summary** (open since Task 13). Wired and checked on the seed month: 4 drafts and a summary, all accepted by the grounding check, none sent.
- **Policy gap, found by the random property test:** both automatic rules would have accepted a case with no line in our books. The matcher never makes one, but the policy must not rely on that. Policy 1.0.1 requires a book line; the property holds over 20,000 random cases. No dev decision changed.

## Files
- New: `eval/tuning.py`, `eval/injection_guard.py`, `tests/test_tuning.py`, `tests/test_recorded_runs.py`, `reports/dev/*`, `data/recordings/dev_e2e_bedrock.jsonl` (with its timings), `dev_seed_bedrock.jsonl`, `dev_injection_guard.jsonl`.
- Changed beyond the listed files: `agents/extraction.py`, `agents/matcher.py` (thresholds as arguments), `llm/client.py`, `llm/retry.py`, `llm/recording.py`, `orchestrator/runner.py`, `orchestrator/graph.py` (`decide_case`, shared with the sweep), `eval/run.py`, `cli.py` (`--business`, `--probe`, the tuning suite), `policy_v1.yaml`, `tests/conftest.py` (shared eval fixtures).

## Spend
USD 1.53 for the whole project so far, almost all of it here (cap 5.00; approved for this run 3.14): about 0.58 for the system on dev, 0.05 for the seed month, 0.01 for the guard, and the rest for the Nova Pro measurement and the calls made before the fixes above. Three debugging calls (under USD 0.01) went straight to the provider and are not in the spend file.

## Not covered
- Five of the fifteen months have no honest wall time, because some of their answers came from an earlier attempt.
- The run was one paced background process, resumable at every answer, rather than separate foreground steps under 10 minutes.
- Answers are looked up by a hash that includes the invoice image. A machine that renders the PDFs to different bytes cannot replay the invoice reads; the seed replay test skips itself there.
