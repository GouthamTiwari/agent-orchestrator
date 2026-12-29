# 21a · Ready for the final run

Everything the one-time run on the test split needs. No model was called and nothing was spent; the test split is still unused.

## What changed
- **A recording now replays on any computer.** A request used to be identified by the pixels drawn from the invoice PDF, and two computers draw a page slightly differently, so the recordings worked only where they were made (CI skipped the replay). A page is now identified by its PDF (sha256, resolution, page). The recorded answers were given their new keys; no answer changed, and 17 that nothing used any more (from before the fixes of Task 18) were dropped.
- **The dataset is committed** (`data/generated/`, 13 MB: 502 PDFs, 214 scans, books and GSTR-2B files). A fresh clone can rebuild every dev report. CI now does that on Linux and compares the bytes.
- **`orchestrator freeze-test`** (`eval/freeze.py`) fingerprints all code, prompts, policy, parameters, labels, rule texts, dependencies and the test data into `data/test_freeze.json`. A live run on the test split refuses to start without it or after any change, and once there are test answers a changed system cannot be frozen again. The web pages and the report layout are left out, because they cannot change an answer. The fingerprint is printed in every test report.
- **Claude, checked against its documentation on 2026-12-29:**
  - Haiku 5.5 thinks by default. That stays on, for our system and for the single prompt alike: switching it off would weaken the opponent. Thinking counts towards the output limit, so each call gets 8,000 tokens on top of what the answer needs.
  - An invoice page costs 2,835 input tokens (the price table assumed 1,600), and prompts over 100,000 tokens cost five times as much (now in the table; ours stay under it).
  - Prices are unchanged: USD 0.10 and 0.50 per million tokens.
- **Reports:** `reports/test/` for Nova, `reports/test_claude/` for Claude, and `reports/claude_main_test.md` with both side by side (`--suite models`).

## The final run
1. `orchestrator freeze-test`, committed before anything is asked.
2. Nova: `eval --suite e2e --split test --live`, then `--suite baseline`.
3. If any automatic action was unsafe: stop and report it, with no fix on test data.
4. Claude, after a separate yes: the same two suites with `--provider anthropic`, then `--suite models`.

## Checks
- The whole sequence is rehearsed in a test with stand-ins for both models, then rebuilt from the recordings to the same bytes with no call.
- The freeze: a changed prompt, label or test file breaks it; a web page, the dev data or a line ending does not; it cannot be renewed once test answers exist.
