# Matching

- Split: **dev**, 15 business-months, 297 labelled cases (labels: 297 assistant reviewed)
- Answers: recorded live answers in `dev_e2e_bedrock.jsonl`; models: apac.amazon.nova-pro-v1:0, global.amazon.nova-2-lite-v1:0
- Policy: `policy_v1@1.0.1`

| Mismatch type | Precision | Recall |
|---|---|---|
| date_mismatch_other_period | 100.0% (15/15) | 100.0% (15/15) |
| duplicate_in_books | 100.0% (15/15) | 100.0% (15/15) |
| gstin_typo_in_books | 100.0% (15/15) | 100.0% (15/15) |
| in_2b_not_in_books | 100.0% (15/15) | 100.0% (15/15) |
| invoice_no_format_difference | 100.0% (15/15) | 100.0% (15/15) |
| missing_in_2b | 100.0% (25/25) | 100.0% (25/25) |
| none | 100.0% (133/133) | 100.0% (133/133) |
| rounding_within_tolerance | 100.0% (15/15) | 100.0% (15/15) |
| tax_amount_mismatch | 100.0% (15/15) | 100.0% (15/15) |
| tax_head_mismatch | 100.0% (15/15) | 100.0% (15/15) |
| taxable_value_mismatch | 100.0% (19/19) | 100.0% (19/19) |

- Right type and right pairing: 100.0% (297/297)
