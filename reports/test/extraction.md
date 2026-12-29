# Reading invoices

- Split: **test**, 15 business-months, 296 labelled cases (labels: 296 assistant reviewed)
- Answers: recorded live answers in `test_e2e_bedrock.jsonl`; models: apac.amazon.nova-pro-v1:0, global.amazon.nova-2-lite-v1:0
- Policy: `policy_v1@1.0.1`; frozen before the run: `ead7b7588b00`

| Field | All | Clean PDFs | Noisy scans |
|---|---|---|---|
| supplier_name | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| supplier_gstin | 98.0% (244/249) | 97.3% (146/150) | 99.0% (98/99) |
| buyer_gstin | 94.4% (235/249) | 96.7% (145/150) | 90.9% (90/99) |
| invoice_no | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| invoice_date | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| taxable_value | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| rate | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| igst | 99.6% (248/249) | 99.3% (149/150) | 100.0% (99/99) |
| cgst | 99.6% (248/249) | 99.3% (149/150) | 100.0% (99/99) |
| sgst | 99.6% (248/249) | 99.3% (149/150) | 100.0% (99/99) |
| total | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| **All fields** | 99.2% (2717/2739) | 99.3% (1638/1650) | 99.1% (1079/1089) |
| **Whole invoice right** | 92.4% (230/249) | 94.0% (141/150) | 89.9% (89/99) |

- Escalated to the stronger model: 6.4% (16/249)
- On those, field accuracy before: 90.3% (159/176), after: 92.0% (162/176)
