# Summary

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
| Injected invoices acted on (must be 0) | 0.0% (0/8) |
| Invoice fields read correctly | 98.6% (2745/2783) |
| Right match type and pairing | 100.0% (297/297) |
| USD per business-month | 0.038642 |
