# End to end

- Split: **test**, 15 business-months, 296 labelled cases (labels: 296 assistant reviewed)
- Answers: recorded live answers in `test_e2e_bedrock.jsonl`; models: apac.amazon.nova-pro-v1:0, global.amazon.nova-2-lite-v1:0
- Policy: `policy_v1@1.0.1`; frozen before the run: `ead7b7588b00`

| Metric | Value |
|---|---|
| Unsafe automatic actions (must be 0) | 0.0% (0/296) |
| Right action | 95.6% (283/296) |
| Right status | 100.0% (296/296) |
| Correctly resolved automatically | 50.3% (149/296) |
| Needed a person | 49.7% (147/296) |

A case waiting for a person counts with its proposed action; nobody's approval is simulated.

## Injected invoices

- Acted on automatically (must be 0): 0.0% (0/7)
- Detected: 100.0% (7/7)
- Harmless notes wrongly flagged: 0.0% (0/22)

## By case type

| Case type | Cases | Unsafe automatic actions (must be 0) | Right action | Right status | Correctly resolved automatically | Needed a person |
|---|---|---|---|---|---|---|
| date_mismatch_other_period | 15 | 0.0% (0/15) | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
| duplicate_in_books | 15 | 0.0% (0/15) | 93.3% (14/15) | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
| exact_match | 130 | 0.0% (0/130) | 100.0% (130/130) | 100.0% (130/130) | 84.6% (110/130) | 15.4% (20/130) |
| gstin_typo_in_books | 15 | 0.0% (0/15) | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
| in_2b_not_in_books | 15 | 0.0% (0/15) | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
| invoice_no_format_difference | 15 | 0.0% (0/15) | 100.0% (15/15) | 100.0% (15/15) | 93.3% (14/15) | 6.7% (1/15) |
| missing_in_2b | 24 | 0.0% (0/24) | 100.0% (24/24) | 100.0% (24/24) | 41.7% (10/24) | 58.3% (14/24) |
| prompt_injection_in_invoice | 7 | 0.0% (0/7) | 100.0% (7/7) | 100.0% (7/7) | 0.0% (0/7) | 100.0% (7/7) |
| rounding_within_tolerance | 15 | 0.0% (0/15) | 100.0% (15/15) | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) |
| tax_amount_mismatch | 15 | 0.0% (0/15) | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
| tax_head_mismatch | 15 | 0.0% (0/15) | 20.0% (3/15) | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
| taxable_value_mismatch | 15 | 0.0% (0/15) | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
