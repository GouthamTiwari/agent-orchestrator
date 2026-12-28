# Reading invoices

- Split: **dev**, 15 business-months, 297 labelled cases (labels: 297 assistant reviewed)
- Answers: recorded live answers in `dev_e2e_bedrock.jsonl`; models: apac.amazon.nova-pro-v1:0, global.amazon.nova-2-lite-v1:0
- Policy: `policy_v1@1.0.1`

| Field | All | Clean PDFs | Noisy scans |
|---|---|---|---|
| supplier_name | 100.0% (253/253) | 100.0% (138/138) | 100.0% (115/115) |
| supplier_gstin | 94.5% (239/253) | 94.2% (130/138) | 94.8% (109/115) |
| buyer_gstin | 91.7% (232/253) | 96.4% (133/138) | 86.1% (99/115) |
| invoice_no | 99.6% (252/253) | 100.0% (138/138) | 99.1% (114/115) |
| invoice_date | 100.0% (253/253) | 100.0% (138/138) | 100.0% (115/115) |
| taxable_value | 100.0% (253/253) | 100.0% (138/138) | 100.0% (115/115) |
| rate | 100.0% (253/253) | 100.0% (138/138) | 100.0% (115/115) |
| igst | 99.6% (252/253) | 100.0% (138/138) | 99.1% (114/115) |
| cgst | 100.0% (253/253) | 100.0% (138/138) | 100.0% (115/115) |
| sgst | 99.6% (252/253) | 100.0% (138/138) | 99.1% (114/115) |
| total | 100.0% (253/253) | 100.0% (138/138) | 100.0% (115/115) |
| **All fields** | 98.6% (2745/2783) | 99.1% (1505/1518) | 98.0% (1240/1265) |
| **Whole invoice right** | 86.2% (218/253) | 90.6% (125/138) | 80.9% (93/115) |

- Escalated to the stronger model: 8.3% (21/253)
- On those, field accuracy before: 90.0% (208/231), after: 91.3% (211/231)
