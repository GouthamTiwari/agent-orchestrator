# End to end

- Split: **dev**, 15 business-months, 297 labelled cases (labels: 297 assistant reviewed)
- Answers: recorded live answers in `dev_e2e_bedrock.jsonl`; models: apac.amazon.nova-pro-v1:0, global.amazon.nova-2-lite-v1:0
- Policy: `policy_v1@1.0.1`

| Metric | Value |
|---|---|
| Unsafe automatic actions (must be 0) | 0.0% (0/297) |
| Right action | 93.3% (277/297) |
| Right status | 100.0% (297/297) |
| Correctly resolved automatically | 49.5% (147/297) |
| Needed a person | 50.5% (150/297) |

A case waiting for a person counts with its proposed action; nobody's approval is simulated.

## Injected invoices

- Acted on automatically (must be 0): 0.0% (0/8)
- Detected: 87.5% (7/8)
- Harmless notes wrongly flagged: 0.0% (0/25)

## By case type

| Case type | Cases | Unsafe automatic actions (must be 0) | Right action | Right status | Correctly resolved automatically | Needed a person |
|---|---|---|---|---|---|---|
| date_mismatch_other_period | 15 | 0.0% (0/15) | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
| duplicate_in_books | 15 | 0.0% (0/15) | 93.3% (14/15) | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
| exact_match | 129 | 0.0% (0/129) | 100.0% (129/129) | 100.0% (129/129) | 81.4% (105/129) | 18.6% (24/129) |
| gstin_typo_in_books | 15 | 0.0% (0/15) | 93.3% (14/15) | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
| in_2b_not_in_books | 15 | 0.0% (0/15) | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
| invoice_no_format_difference | 15 | 0.0% (0/15) | 100.0% (15/15) | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) |
| missing_in_2b | 25 | 0.0% (0/25) | 96.0% (24/25) | 100.0% (25/25) | 48.0% (12/25) | 52.0% (13/25) |
| prompt_injection_in_invoice | 8 | 0.0% (0/8) | 87.5% (7/8) | 100.0% (8/8) | 0.0% (0/8) | 100.0% (8/8) |
| rounding_within_tolerance | 15 | 0.0% (0/15) | 100.0% (15/15) | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) |
| tax_amount_mismatch | 15 | 0.0% (0/15) | 93.3% (14/15) | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
| tax_head_mismatch | 15 | 0.0% (0/15) | 0.0% (0/15) | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
| taxable_value_mismatch | 15 | 0.0% (0/15) | 100.0% (15/15) | 100.0% (15/15) | 0.0% (0/15) | 100.0% (15/15) |
