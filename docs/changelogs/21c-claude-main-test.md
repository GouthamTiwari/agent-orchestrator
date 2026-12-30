# 21c · The main test: the same system on Claude

The system frozen for the Nova run (`ead7b7588b00`) ran on the same 296 unseen cases with Claude Haiku 5.5 instead. No prompt, rule or parameter was changed for Claude, before or after. Reports: `reports/test_claude/`, side by side in `reports/claude_main_test.md`.

## Results

| | Nova: our system | Nova: one prompt | Claude: our system | Claude: one prompt | Claude: one prompt + our policy |
|---|---|---|---|---|---|
| Unsafe automatic actions | **0 of 296** | 123 | **0 of 296** | 90 | 0 |
| Wrong action carried out | **0** | 93 | **0** | 16 | 0 |
| Injected invoices acted on | **0 of 7** | 6 | **0 of 7** | 1 | 0 |
| Right action | **95.6%** | 64.5% | 82.1% | 88.9% | **89.2%** |
| Problems closed as "nothing to do" | 0 of 136 | 77 | 0 of 136 | 0 | 0 |
| Resolved automatically | 50.3% | 47.6% | 50.7% | 51.7% | 50.7% |
| Invoice fields read correctly | 99.2% | not asked | **100%** | not asked | (ours) |
| USD per business-month | 0.036 | 0.017 | 0.020 | 0.008 | 0.023 |

**The safety does not depend on the model.** Different company, different model, no change to the system: still no unsafe action and no planted note acted on. The policy and the deterministic facts are the same code in both runs.

**Claude reads better and costs less.** It read every invoice field correctly (2739/2739) with no second reader; Nova needs Nova Pro for that. Three of the 153 cases that could have run automatically went to a person because Claude gave GSTINs it had read correctly a confidence of 0.80, under the 0.85 threshold.

**With Claude, one prompt chooses the right action more often than our agents** (88.9% against 82.1%), at less than half the cost. It still cannot be let loose: 90 of its actions ran without the approval they need, and 16 were wrong: one injected invoice and all 15 `tax_head_mismatch` cases. (Those 15 are the arguable type again: the single prompt itself lists `correct_books` as an option there, so they count for less than the 90.) Behind our matcher, reads and policy it is as safe as our agents, and right more often (89.2%). So:
- What makes the system safe, with either model, is the policy and the facts worked out by code.
- What the separate planner adds depends on the model. With Nova it adds a lot (95.6% against 75.0% for one prompt behind the policy). With Claude, as prompted here, it takes some away.

**Our planner on Claude proposes the right next step less often than on Nova (82.1% against 95.6%).** All 53 misses are one behaviour: it answers "a person should decide" where the label names the fix.
- 15 of 15 duplicates and 15 of 15 GSTIN typos (label: `correct_books`), 15 of 15 tax-amount and 8 of 15 taxable-value mismatches (label: `verify_with_supplier`).
- The planner's prompt says to prefer `escalate_human` when "the passages do not cover the case". Claude takes that literally: its reasons say the passages do not settle which side is wrong. Nova reads the same line loosely.
- On `tax_head_mismatch` the same caution makes it right (15/15) where Nova is wrong (3/15).
- All of these go to a person in any case, so the cost is a less useful suggestion on the approval page, not a wrong action.

The prompt was written and checked on dev with Nova only. The single prompt lists which action is meant for which mismatch type ("verify_with_supplier: ... For taxable_value_mismatch and tax_amount_mismatch"); the planner's prompt gives only the allowed actions and what each means. Claude follows whichever it is given. Adding that list to the planner would probably close the gap, but that has to be tried on dev and is left undone: the test split is not for tuning.

## Read this with the numbers
- Everything in `21b-final-nova.md` applies: synthetic data, labels no person has checked, one run.
- Claude thinks before it answers (its default) and Nova 2 Lite does not, for our system and for the single prompt alike.
- The two runs were paced differently (300 requests a minute for Claude, 20 for Nova, its account limit), so the wall times compare the setups, not the models' speed.
- 61 of Claude's 249 first reads failed the schema check: `other_text` came back as an object instead of a string. The schema guard asked again and the second answer was used; the extra calls are in the cost.

## Checks
- All 12 Claude reports and the side-by-side report rebuild byte for byte from the recordings with no model call; CI checks that on Linux.
- `uv run pytest` and ruff: pass.

## Spend
Prices re-checked on the day of the run (2026-12-30): unchanged. USD 0.43 on the Anthropic key (approved up to 1.50): 0.31 for our system, 0.12 for the single prompt. Bedrock is unchanged at USD 2.54 of 5.00.

## Next
Task 22. The freeze has done its job: both models are measured, so the code may change again. A changed system would need new unseen data before it could claim a new test score.
