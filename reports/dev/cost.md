# Cost and latency

- Split: **dev**, 15 business-months, 297 labelled cases (labels: 297 assistant reviewed)
- Answers: recorded live answers in `dev_e2e_bedrock.jsonl`; models: apac.amazon.nova-pro-v1:0, global.amazon.nova-2-lite-v1:0
- Policy: `policy_v1@1.0.1`

| Agent | Calls | Tokens in | Tokens out | USD |
|---|---|---|---|---|
| extraction | 276 | 216274 | 108331 | 0.4373 |
| planner | 134 | 209458 | 21290 | 0.1361 |
| research | 8 | 7823 | 1170 | 0.0062 |
| **total** | 418 | 433555 | 130791 | 0.5796 |

- Per invoice: USD 0.001729 to read it, USD 0.002291 for everything, 2230.6 tokens
- Per business-month: USD 0.038642
- Wall time per month (live, 10 of 15 months timed): p50 79.7 s, p95 97.8 s
- USD = tokens x the price table checked on 2026-11-23; each distinct request is counted once
