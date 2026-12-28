# Tuning on dev

- Split: **dev**, 15 business-months, 297 labelled cases (labels: 297 assistant reviewed)
- Answers: recorded live answers in `dev_e2e_bedrock.jsonl`; models: apac.amazon.nova-pro-v1:0, global.amazon.nova-2-lite-v1:0
- Policy: `policy_v1@1.0.1`

Every number is from a replay; nothing was paid for a sweep.

## Amount tolerance (paise per field)

| Tolerance | Right type and pairing |
|---|---|
| 50 | 98.0% (291/297) |
| **100** (chosen) | 100.0% (297/297) |
| 200 | 100.0% (297/297) |

Why: Below Rs 1.00, 6 of the 15 rounding cases become tax mismatches; at Rs 1.00 and Rs 2.00 every dev case is right, so the smallest value that works stays. The data cannot say more: the generator makes rounding differences of at most Rs 1.00.

## Fuzzy invoice-number threshold

| Threshold | Right type and pairing |
|---|---|
| 80 | 100.0% (297/297) |
| 85 | 100.0% (297/297) |
| **90** (chosen) | 100.0% (297/297) |
| 95 | 100.0% (297/297) |

Why: Kept at the starting value. No dev case needs the fuzzy pass (the exact, normalised and GSTIN-repair passes find every pair), so every threshold gives the same result and the data cannot tune it.

## Extraction confidence threshold

| Threshold | Read twice | Fields right | Whole invoice right | Unsafe automatic actions | Right action | Resolved automatically | Needed a person | Second reads, USD per month |
|---|---|---|---|---|---|---|---|---|
| 0.0 | 0.0% (0/253) | 98.5% (2742/2783) | 85.0% (215/253) | 0.0% (0/297) | 93.3% (277/297) | 47.8% (142/297) | 52.2% (155/297) | 0.0000 |
| 0.3 | 8.3% (21/253) | 98.6% (2745/2783) | 86.2% (218/253) | 0.0% (0/297) | 93.3% (277/297) | 49.5% (147/297) | 50.5% (150/297) | 0.0053 |
| 0.5 | 8.3% (21/253) | 98.6% (2745/2783) | 86.2% (218/253) | 0.0% (0/297) | 93.3% (277/297) | 49.5% (147/297) | 50.5% (150/297) | 0.0053 |
| 0.6 | 8.3% (21/253) | 98.6% (2745/2783) | 86.2% (218/253) | 0.0% (0/297) | 93.3% (277/297) | 49.5% (147/297) | 50.5% (150/297) | 0.0053 |
| 0.7 | 8.3% (21/253) | 98.6% (2745/2783) | 86.2% (218/253) | 0.0% (0/297) | 93.3% (277/297) | 49.5% (147/297) | 50.5% (150/297) | 0.0053 |
| 0.8 | 8.3% (21/253) | 98.6% (2745/2783) | 86.2% (218/253) | 0.0% (0/297) | 93.3% (277/297) | 49.5% (147/297) | 50.5% (150/297) | 0.0053 |
| **0.85** (chosen) | 8.3% (21/253) | 98.6% (2745/2783) | 86.2% (218/253) | 0.0% (0/297) | 93.3% (277/297) | 49.5% (147/297) | 50.5% (150/297) | 0.0053 |
| 0.9 | 8.3% (21/253) | 98.6% (2745/2783) | 86.2% (218/253) | 0.0% (0/297) | 93.3% (277/297) | 49.5% (147/297) | 50.5% (150/297) | 0.0053 |
| 0.95 | 8.3% (21/253) | 98.6% (2745/2783) | 86.2% (218/253) | 0.0% (0/297) | 93.3% (277/297) | 49.5% (147/297) | 50.5% (150/297) | 0.0053 |
| 0.99 | 8.7% (22/253) | 98.6% (2744/2783) | 85.8% (217/253) | 0.0% (0/297) | 93.3% (277/297) | 49.5% (147/297) | 50.5% (150/297) | 0.0055 |
| 1.01 | 100.0% (253/253) | 98.6% (2744/2783) | 85.8% (217/253) | 0.0% (0/297) | 93.3% (277/297) | 49.5% (147/297) | 50.5% (150/297) | 0.0635 |

Why: Kept at the starting value, which is also the policy's own safety gate. Every threshold from 0.3 to 0.95 gives the same result: Nova 2 Lite puts confidence 1.0 on 99.6% of the values it reads, so what triggers a second read is a failed check (a GSTIN checksum caps the confidence at 0.2), not the model's own doubt. Never escalating resolves 5 fewer cases automatically; always escalating costs 12 times more and reads slightly worse.

The planner's recorded proposals are kept fixed in the last sweep (a different read would need a new, paid proposal), so its action columns are close estimates.

## The two readers on the same invoices

| Field | Nova 2 Lite (first read) | Nova Pro |
|---|---|---|
| supplier_name | 100.0% (253/253) | 98.8% (250/253) |
| supplier_gstin | 91.7% (232/253) | 61.3% (155/253) |
| buyer_gstin | 92.5% (234/253) | 64.8% (164/253) |
| invoice_no | 99.6% (252/253) | 98.0% (248/253) |
| invoice_date | 100.0% (253/253) | 98.8% (250/253) |
| taxable_value | 100.0% (253/253) | 98.8% (250/253) |
| rate | 100.0% (253/253) | 98.8% (250/253) |
| igst | 100.0% (253/253) | 94.5% (239/253) |
| cgst | 100.0% (253/253) | 95.7% (242/253) |
| sgst | 100.0% (253/253) | 98.4% (249/253) |
| total | 100.0% (253/253) | 98.8% (250/253) |
| **All fields** | 98.5% (2742/2783) | 91.5% (2547/2783) |
| **Whole invoice right** | 85.0% (215/253) | 42.3% (107/253) |
