# Matching

- Split: **test**, 15 business-months, 296 labelled cases (labels: 296 assistant reviewed)
- Answers: recorded live answers in `test_e2e_bedrock.jsonl`; models: apac.amazon.nova-pro-v1:0, global.amazon.nova-2-lite-v1:0
- Policy: `policy_v1@1.0.1`; frozen before the run: `ead7b7588b00`

| Mismatch type | Precision | Recall |
|---|---|---|
| date_mismatch_other_period | 100.0% (15/15) | 100.0% (15/15) |
| duplicate_in_books | 100.0% (15/15) | 100.0% (15/15) |
| gstin_typo_in_books | 100.0% (15/15) | 100.0% (15/15) |
| in_2b_not_in_books | 100.0% (15/15) | 100.0% (15/15) |
| invoice_no_format_difference | 100.0% (15/15) | 100.0% (15/15) |
| missing_in_2b | 100.0% (24/24) | 100.0% (24/24) |
| none | 100.0% (134/134) | 100.0% (134/134) |
| rounding_within_tolerance | 100.0% (15/15) | 100.0% (15/15) |
| tax_amount_mismatch | 100.0% (15/15) | 100.0% (15/15) |
| tax_head_mismatch | 100.0% (15/15) | 100.0% (15/15) |
| taxable_value_mismatch | 100.0% (18/18) | 100.0% (18/18) |

- Right type and right pairing: 100.0% (296/296)
