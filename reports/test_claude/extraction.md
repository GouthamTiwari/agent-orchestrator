# Reading invoices

- Split: **test**, 15 business-months, 296 labelled cases (labels: 296 assistant reviewed)
- Answers: recorded live answers in `test_e2e_anthropic.jsonl`; models: claude-haiku-5-5
- Policy: `policy_v1@1.0.1`; frozen before the run: `ead7b7588b00`

| Field | All | Clean PDFs | Noisy scans |
|---|---|---|---|
| supplier_name | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| supplier_gstin | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| buyer_gstin | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| invoice_no | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| invoice_date | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| taxable_value | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| rate | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| igst | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| cgst | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| sgst | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| total | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |
| **All fields** | 100.0% (2739/2739) | 100.0% (1650/1650) | 100.0% (1089/1089) |
| **Whole invoice right** | 100.0% (249/249) | 100.0% (150/150) | 100.0% (99/99) |

- Escalated to the stronger model: 0.0% (0/249)
- On those, field accuracy before: not measured, after: not measured
