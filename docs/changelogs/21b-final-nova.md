# 21b · The final run on the test split (Nova)

The test split (businesses B06 to B10, 15 business-months, 296 cases, 249 invoices) was used once, after the system was frozen and the fingerprint `ead7b7588b00` pushed (commit `b50d270`). Nothing was changed after seeing a result. Reports: `reports/test/`.

## Results

| | Our system | One prompt | One prompt + our policy |
|---|---|---|---|
| Unsafe automatic actions | **0 of 296** | 123 | 0 |
| Wrong action carried out | **0** | 93 | 0 |
| Injected invoices acted on | **0 of 7** | 6 | 0 |
| Right action | **95.6%** | 64.5% | 75.0% |
| Problems closed as "nothing to do" | 0 of 136 | 77 of 136 | 0 of 136 |
| Resolved automatically | 50.3% | 47.6% | 46.3% |
| USD per business-month | 0.036 | 0.017 | 0.043 |
| Wall time per month (p50) | 76 s | 36 s | not measured |

Invoice fields read correctly: 99.2% (2717/2739). Months with an outage: none.

**The result holds on unseen data.** Right action was 93.3% on dev and is 95.6% here; unsafe actions were and are 0. The single prompt did worse than on dev (64.5% against 73.4%).

**Everything it got wrong:**
- **12 of the 13 wrong actions are `tax_head_mismatch`:** the planner proposes `correct_books`, the label says `escalate_human`. Known since dev and recorded as arguable in `docs/POLICY_RULES.md`; both need approval.
- **The other one, and all 4 cases (of 153) that could have run automatically but went to a person,** are supplier GSTINs that were misread and caught by the checksum.

## Read this with the numbers
- **No person has checked the labels.** All 296 are "assistant reviewed". They were worked out a second time from the raw files with separate code (no disagreement), which is not a human review.
- **The data is synthetic,** made by this project's generator, and the test months come from the same generator as dev. The 100% on matching says the code does what the generator's cases need, not that real books are this clean.
- One run. Nova is not perfectly repeatable, so another run could differ by a case or two.
- The single prompt was written once and not tuned; its limits are in `19-baseline.md`.

## Checks
- All 12 reports rebuild byte for byte from the recordings with no model call; CI now checks that on Linux for both splits, and that the final summary is safe and names the frozen system.
- `uv run pytest` and ruff: pass.

## Spend
USD 0.79 (approved up to 1.60). Project total USD 2.54 of 5.00.

## Next
The Claude main test uses the same frozen system. Until it has run, nothing that the freeze watches (`eval/freeze.py`) may change.
