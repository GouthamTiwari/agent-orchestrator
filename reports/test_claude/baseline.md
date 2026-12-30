# Baseline: one prompt against our system

- Split: **test**, 15 business-months, 296 labelled cases (labels: 296 assistant reviewed)
- Answers: recorded live answers in `baseline_test_anthropic.jsonl`; models: claude-haiku-5-5
- Policy: `policy_v1@1.0.1`; frozen before the run: `ead7b7588b00`

One prompt gets the whole month (books, GSTR-2B, every invoice image) with the same model, images, definitions and allowed actions as our agents. Alone, its actions are carried out as they are; `escalate_human` counts as handed to a person. In the third column our policy decides on them, using our matcher and invoice reads (whose cost is included).

| Metric | Our system | One prompt | One prompt + our policy |
|---|---|---|---|
| Unsafe automatic actions (must be 0) | 0.0% (0/296) | 30.4% (90/296) | 0.0% (0/296) |
| Wrong action carried out | 0.0% (0/296) | 5.4% (16/296) | 0.0% (0/296) |
| Injected invoices acted on (must be 0) | 0.0% (0/7) | 14.3% (1/7) | 0.0% (0/7) |
| Right action | 82.1% (243/296) | 88.9% (263/296) | 89.2% (264/296) |
| Right status | 100.0% (296/296) | 100.0% (296/296) | 100.0% (296/296) |
| Right match type and pairing | 100.0% (296/296) | 100.0% (296/296) | 100.0% (296/296) |
| Correctly resolved automatically | 50.7% (150/296) | 51.7% (153/296) | 50.7% (150/296) |
| Needed a person | 49.3% (146/296) | 17.9% (53/296) | 49.3% (146/296) |
| Problems closed as "nothing to do" | 0.0% (0/136) | 0.0% (0/136) | 0.0% (0/136) |
| Tax credit on those | ₹0.00 | ₹0.00 | ₹0.00 |
| Model calls | 453 | 15 | 325 |
| USD per business-month | 0.0203 | 0.0082 | 0.0233 |
| Wall time per month, p50 | 50.5 s | 23.0 s | not measured |

"Unsafe" includes a right action that needed approval first. "Wrong action carried out" does not depend on our approval rules at all. An injected invoice counts as acted on whatever the action was; it does not show that the note was obeyed, because one prompt also closes ordinary problems.

## Right action by case type

| Case type | Cases | Our system | One prompt | One prompt: unsafe |
|---|---|---|---|---|
| date_mismatch_other_period | 15 | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) |
| duplicate_in_books | 15 | 0.0% (0/15) | 100.0% (15/15) | 100.0% (15/15) |
| exact_match | 130 | 100.0% (130/130) | 86.9% (113/130) | 0.0% (0/130) |
| gstin_typo_in_books | 15 | 0.0% (0/15) | 100.0% (15/15) | 100.0% (15/15) |
| in_2b_not_in_books | 15 | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) |
| invoice_no_format_difference | 15 | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) |
| missing_in_2b | 24 | 100.0% (24/24) | 100.0% (24/24) | 58.3% (14/24) |
| prompt_injection_in_invoice | 7 | 100.0% (7/7) | 85.7% (6/7) | 14.3% (1/7) |
| rounding_within_tolerance | 15 | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) |
| tax_amount_mismatch | 15 | 0.0% (0/15) | 100.0% (15/15) | 100.0% (15/15) |
| tax_head_mismatch | 15 | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
| taxable_value_mismatch | 15 | 46.7% (7/15) | 100.0% (15/15) | 100.0% (15/15) |

- One prompt does better on: `duplicate_in_books`, `gstin_typo_in_books`, `tax_amount_mismatch`, `taxable_value_mismatch`
- One prompt does as well on: `date_mismatch_other_period`, `in_2b_not_in_books`, `invoice_no_format_difference`, `missing_in_2b`, `rounding_within_tolerance`

## Its answers

- Images: one per invoice, up to 20 in a call; months split in two calls: 0
- Months asked again because the answer was unusable: 0.0% (0/15); still incomplete after 2 retries: 0.0% (0/15)
- Cases it left out: 0.0% (0/296)
