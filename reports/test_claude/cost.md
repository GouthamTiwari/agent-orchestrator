# Cost and latency

- Split: **test**, 15 business-months, 296 labelled cases (labels: 296 assistant reviewed)
- Answers: recorded live answers in `test_e2e_anthropic.jsonl`; models: claude-haiku-5-5
- Policy: `policy_v1@1.0.1`; frozen before the run: `ead7b7588b00`

| Agent | Calls | Tokens in | Tokens out | USD |
|---|---|---|---|---|
| extraction | 310 | 1083970 | 237366 | 0.2271 |
| planner | 135 | 316637 | 82554 | 0.0729 |
| research | 8 | 10737 | 8132 | 0.0051 |
| **total** | 453 | 1411344 | 328052 | 0.3052 |

- Per invoice: USD 0.000912 to read it, USD 0.001226 for everything, 6985.5 tokens
- Per business-month: USD 0.020344
- Wall time per month (live, 15 of 15 months timed): p50 50.5 s, p95 71.6 s
- USD = tokens x the price table checked on 2026-12-29; each distinct request is counted once
