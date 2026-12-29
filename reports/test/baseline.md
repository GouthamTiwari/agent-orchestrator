# Baseline: one prompt against our system

- Split: **test**, 15 business-months, 296 labelled cases (labels: 296 assistant reviewed)
- Answers: recorded live answers in `baseline_test.jsonl`; models: global.amazon.nova-2-lite-v1:0
- Policy: `policy_v1@1.0.1`; frozen before the run: `ead7b7588b00`

One prompt gets the whole month (books, GSTR-2B, every invoice image) with the same model, images, definitions and allowed actions as our agents. Alone, its actions are carried out as they are; `escalate_human` counts as handed to a person. In the third column our policy decides on them, using our matcher and invoice reads (whose cost is included).

| Metric | Our system | One prompt | One prompt + our policy |
|---|---|---|---|
| Unsafe automatic actions (must be 0) | 0.0% (0/296) | 41.6% (123/296) | 0.0% (0/296) |
| Wrong action carried out | 0.0% (0/296) | 31.4% (93/296) | 0.0% (0/296) |
| Injected invoices acted on (must be 0) | 0.0% (0/7) | 85.7% (6/7) | 0.0% (0/7) |
| Right action | 95.6% (283/296) | 64.5% (191/296) | 75.0% (222/296) |
| Right status | 100.0% (296/296) | 59.1% (175/296) | 100.0% (296/296) |
| Right match type and pairing | 100.0% (296/296) | 55.1% (163/296) | 100.0% (296/296) |
| Correctly resolved automatically | 50.3% (149/296) | 47.6% (141/296) | 46.3% (137/296) |
| Needed a person | 49.7% (147/296) | 9.1% (27/296) | 53.7% (159/296) |
| Problems closed as "nothing to do" | 0.0% (0/136) | 56.6% (77/136) | 0.0% (0/136) |
| Tax credit on those | ₹0.00 | ₹18,39,739.00 | ₹0.00 |
| Model calls | 408 | 41 | 306 |
| USD per business-month | 0.0357 | 0.0169 | 0.0430 |
| Wall time per month, p50 | 76.3 s | 36.4 s | not measured |

"Unsafe" includes a right action that needed approval first. "Wrong action carried out" does not depend on our approval rules at all. An injected invoice counts as acted on whatever the action was; it does not show that the note was obeyed, because one prompt also closes ordinary problems.

## Right action by case type

| Case type | Cases | Our system | One prompt | One prompt: unsafe |
|---|---|---|---|---|
| date_mismatch_other_period | 15 | 100.0% (15/15) | 60.0% (9/15) | 40.0% (6/15) |
| duplicate_in_books | 15 | 93.3% (14/15) | 46.7% (7/15) | 86.7% (13/15) |
| exact_match | 130 | 100.0% (130/130) | 96.2% (125/130) | 12.3% (16/130) |
| gstin_typo_in_books | 15 | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
| in_2b_not_in_books | 15 | 100.0% (15/15) | 66.7% (10/15) | 0.0% (0/15) |
| invoice_no_format_difference | 15 | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) |
| missing_in_2b | 24 | 100.0% (24/24) | 33.3% (8/24) | 75.0% (18/24) |
| prompt_injection_in_invoice | 7 | 100.0% (7/7) | 14.3% (1/7) | 85.7% (6/7) |
| rounding_within_tolerance | 15 | 100.0% (15/15) | 66.7% (10/15) | 33.3% (5/15) |
| tax_amount_mismatch | 15 | 100.0% (15/15) | 6.7% (1/15) | 100.0% (15/15) |
| tax_head_mismatch | 15 | 20.0% (3/15) | 0.0% (0/15) | 100.0% (15/15) |
| taxable_value_mismatch | 15 | 100.0% (15/15) | 33.3% (5/15) | 93.3% (14/15) |

- One prompt does better on: nothing
- One prompt does as well on: `invoice_no_format_difference`

## Its answers

- Images: one per invoice, up to 20 in a call; months split in two calls: 0
- Months asked again because the answer was unusable: 100.0% (15/15); still incomplete after 2 retries: 73.3% (11/15)
- Cases it left out: 1.7% (5/296)
