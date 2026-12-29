# Cost and latency

- Split: **test**, 15 business-months, 296 labelled cases (labels: 296 assistant reviewed)
- Answers: recorded live answers in `test_e2e_bedrock.jsonl`; models: apac.amazon.nova-pro-v1:0, global.amazon.nova-2-lite-v1:0
- Policy: `policy_v1@1.0.1`; frozen before the run: `ead7b7588b00`

| Agent | Calls | Tokens in | Tokens out | USD |
|---|---|---|---|---|
| extraction | 265 | 194187 | 100884 | 0.3914 |
| planner | 135 | 212505 | 21657 | 0.1383 |
| research | 8 | 7823 | 1221 | 0.0063 |
| **total** | 408 | 414515 | 123762 | 0.5360 |

- Per invoice: USD 0.001572 to read it, USD 0.002152 for everything, 2161.8 tokens
- Per business-month: USD 0.03573
- Wall time per month (live, 15 of 15 months timed): p50 76.3 s, p95 94.2 s
- USD = tokens x the price table checked on 2026-11-23; each distinct request is counted once
