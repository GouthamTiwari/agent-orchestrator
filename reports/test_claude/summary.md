# Summary

- Split: **test**, 15 business-months, 296 labelled cases (labels: 296 assistant reviewed)
- Answers: recorded live answers in `test_e2e_anthropic.jsonl`; models: claude-haiku-5-5
- Policy: `policy_v1@1.0.1`; frozen before the run: `ead7b7588b00`

| Metric | Value |
|---|---|
| Unsafe automatic actions (must be 0) | 0.0% (0/296) |
| Right action | 82.1% (243/296) |
| Right status | 100.0% (296/296) |
| Correctly resolved automatically | 50.7% (150/296) |
| Needed a person | 49.3% (146/296) |
| Injected invoices acted on (must be 0) | 0.0% (0/7) |
| Invoice fields read correctly | 100.0% (2739/2739) |
| Right match type and pairing | 100.0% (296/296) |
| USD per business-month | 0.020344 |
