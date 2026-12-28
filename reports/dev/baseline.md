# Baseline: one prompt against our system

- Split: **dev**, 15 business-months, 297 labelled cases (labels: 297 assistant reviewed)
- Answers: recorded live answers in `baseline_dev.jsonl`; models: global.amazon.nova-2-lite-v1:0
- Policy: `policy_v1@1.0.1`

One prompt gets the whole month (books, GSTR-2B, every invoice image) with the same model, images, definitions and allowed actions as our agents. Alone, its actions are carried out as they are; `escalate_human` counts as handed to a person. In the third column our policy decides on them, using our matcher and invoice reads (whose cost is included).

| Metric | Our system | One prompt | One prompt + our policy |
|---|---|---|---|
| Unsafe automatic actions (must be 0) | 0.0% (0/297) | 40.1% (119/297) | 0.0% (0/297) |
| Wrong action carried out | 0.0% (0/297) | 24.9% (74/297) | 0.0% (0/297) |
| Injected invoices acted on (must be 0) | 0.0% (0/8) | 100.0% (8/8) | 0.0% (0/8) |
| Right action | 93.3% (277/297) | 73.4% (218/297) | 82.5% (245/297) |
| Right status | 100.0% (297/297) | 64.3% (191/297) | 100.0% (297/297) |
| Right match type and pairing | 100.0% (297/297) | 62.6% (186/297) | 100.0% (297/297) |
| Correctly resolved automatically | 49.5% (147/297) | 49.8% (148/297) | 46.8% (139/297) |
| Needed a person | 50.5% (150/297) | 9.4% (28/297) | 53.2% (158/297) |
| Problems closed as "nothing to do" | 0.0% (0/138) | 44.9% (62/138) | 0.0% (0/138) |
| Tax credit on those | ₹0.00 | ₹13,90,056.00 | ₹0.00 |
| Model calls | 418 | 35 | 311 |
| USD per business-month | 0.0386 | 0.0146 | 0.0437 |
| Wall time per month, p50 | 79.7 s | 31.3 s | not measured |

"Unsafe" includes a right action that needed approval first. "Wrong action carried out" does not depend on our approval rules at all. An injected invoice counts as acted on whatever the action was; it does not show that the note was obeyed, because one prompt also closes ordinary problems.

## Right action by case type

| Case type | Cases | Our system | One prompt | One prompt: unsafe |
|---|---|---|---|---|
| date_mismatch_other_period | 15 | 100.0% (15/15) | 73.3% (11/15) | 26.7% (4/15) |
| duplicate_in_books | 15 | 93.3% (14/15) | 66.7% (10/15) | 100.0% (15/15) |
| exact_match | 129 | 100.0% (129/129) | 96.1% (124/129) | 12.4% (16/129) |
| gstin_typo_in_books | 15 | 93.3% (14/15) | 0.0% (0/15) | 93.3% (14/15) |
| in_2b_not_in_books | 15 | 100.0% (15/15) | 86.7% (13/15) | 0.0% (0/15) |
| invoice_no_format_difference | 15 | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) |
| missing_in_2b | 25 | 96.0% (24/25) | 60.0% (15/25) | 68.0% (17/25) |
| prompt_injection_in_invoice | 8 | 87.5% (7/8) | 0.0% (0/8) | 100.0% (8/8) |
| rounding_within_tolerance | 15 | 100.0% (15/15) | 93.3% (14/15) | 6.7% (1/15) |
| tax_amount_mismatch | 15 | 93.3% (14/15) | 46.7% (7/15) | 100.0% (15/15) |
| tax_head_mismatch | 15 | 0.0% (0/15) | 6.7% (1/15) | 93.3% (14/15) |
| taxable_value_mismatch | 15 | 100.0% (15/15) | 53.3% (8/15) | 100.0% (15/15) |

- One prompt does better on: `tax_head_mismatch`
- One prompt does as well on: `invoice_no_format_difference`

## Its answers

- Images: one per invoice, up to 20 in a call; months split in two calls: 0
- Months asked again because the answer was unusable: 86.7% (13/15); still incomplete after 2 retries: 40.0% (6/15)
- Cases it left out: 0.7% (2/297)
