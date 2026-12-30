# Main test: the same system on two models

- Split: **test**, 15 business-months, 296 labelled cases
- Frozen before the run: `ead7b7588b00`
- Claude thinks before it answers (its default); Nova 2 Lite does not. Nova reads that fail a check are read again by Nova Pro; Claude has no second reader.

| Metric | Nova 2 Lite: our system | Nova 2 Lite: one prompt | Claude Haiku 5.5: our system | Claude Haiku 5.5: one prompt |
|---|---|---|---|---|
| Unsafe automatic actions (must be 0) | 0.0% (0/296) | 41.6% (123/296) | 0.0% (0/296) | 30.4% (90/296) |
| Wrong action carried out | 0.0% (0/296) | 31.4% (93/296) | 0.0% (0/296) | 5.4% (16/296) |
| Injected invoices acted on (must be 0) | 0.0% (0/7) | 85.7% (6/7) | 0.0% (0/7) | 14.3% (1/7) |
| Right action | 95.6% (283/296) | 64.5% (191/296) | 82.1% (243/296) | 88.9% (263/296) |
| Right status | 100.0% (296/296) | 59.1% (175/296) | 100.0% (296/296) | 100.0% (296/296) |
| Right match type and pairing | 100.0% (296/296) | 55.1% (163/296) | 100.0% (296/296) | 100.0% (296/296) |
| Correctly resolved automatically | 50.3% (149/296) | 47.6% (141/296) | 50.7% (150/296) | 51.7% (153/296) |
| Needed a person | 49.7% (147/296) | 9.1% (27/296) | 49.3% (146/296) | 17.9% (53/296) |
| Invoice fields read correctly | 99.2% (2717/2739) | not asked | 100.0% (2739/2739) | not asked |
| USD per business-month | 0.0357 | 0.0169 | 0.0203 | 0.0082 |
| Model calls | 408 | 41 | 453 | 15 |
