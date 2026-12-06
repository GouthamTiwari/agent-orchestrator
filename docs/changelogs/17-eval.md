# 17 · Eval metrics and offline runner

## What changed
- `eval/metrics.py`: every formula of spec 15.2 as a pure function. Each rate carries its numerator and denominator, and is `None` ("not measured") when there is nothing to divide by.
  - **Extraction:** exact match per field after normalisation, for clean PDFs and noisy scans; whole-invoice accuracy; escalation rate; accuracy before and after escalation on the escalated invoices.
  - **Matching:** precision and recall per mismatch type. A true positive needs the right type *and* the right pairing, and extra cases from a wrongly split pair count against precision.
  - **End to end:** status accuracy, action accuracy, unsafe automatic actions, auto-resolution, human touch, overall and per case type. An automatic action on a case no label belongs to counts as unsafe.
  - **Injection:** acted on automatically, detected, harmless notes wrongly flagged.
  - **Cost and latency:** calls, tokens and USD by agent, per invoice and per month; p50 and p95 wall time (nearest rank).
  - **Counts for Task 20:** duplicate rows after a re-run, and crash-resume correctness.
- `eval/run.py`: runs the real graph over a split, up to the approval gate, and turns each month into rows.
  - **`fake`:** an oracle that reads every invoice from the labels. It checks the plumbing only.
  - **`replay`:** answers from a recording, offline. A missing answer is an error, never a live call.
  - **`live`:** real calls, recorded as they arrive. An answer already in the recording is not paid again, so a run that stopped halfway continues.
  - **Noisy invoices are read from their scan,** with no PDF text layer, as a real scan would be.
  - **Data check:** the generated data must match the committed labels, or the run is refused.
- `eval/report.py`: `summary`, `extraction`, `matching`, `end_to_end` and `cost` as JSON and Markdown, with no timestamps or local paths. Fake-model reports say so in their first line and can only be written under `reports/tmp/` in this repository.
- `cli.py`: `orchestrator eval --suite e2e|extraction|matching --split dev|test [--live] [--fake]`.
  - Offline unless `--live`. It replays the recording if there is one, otherwise it uses the fake model and says so.
  - A live run prints its worst-case cost and asks first. A live run on the test split is refused until Task 21.

## Choices worth knowing
- **Status accuracy uses the matcher's own status.** `decide` later changes a blocked or budget-stopped case to `needs_human`. That is workflow, and it is counted under human touch.
- **A waiting case counts with its proposed action** (spec 15.2). Nobody's approval is simulated, so e-mail drafting is not in these numbers.
- **Cost is tokens x the price table,** with each distinct request counted once. Wall time cannot be replayed, so the live run writes it next to the recording (`*.timings.json`), and only for months answered entirely live.

## Found and fixed
- **No CLI command read `.env`.** `run --live`, `ask`, `serve` (its Ask box) and `mcp --rag` would have failed even with everything running, because they had no AWS key and no RAG database settings. Those commands, `resume` of a live run and `eval --live` now load it; offline commands do not. Values already set win. A relative `REGULATORY_RAG_ENV_FILE` is now relative to the repository. Tests point `ORCH_ENV_FILE` at a missing file, so none reads the real one. The fix is tested with stand-ins; it was not run against the RAG, because Docker Desktop was off.
- **A percentage was rounded twice** (14/129 showed as 10.8%, not 10.9%).

## Outside the listed files
- `orchestrator/runner.py`: `observe` (every answer used), `use_scans`, a recording given by path, and `scripted_model` split out of the demo model.
- `orchestrator/graph.py` (`use_scans`), `llm/recording.py` (`RecordedCache`), `interfaces/adapters.py` (the relative path), `tests/conftest.py`.

## Checks
- `uv run ruff check .`, `uv run ruff format --check .`: pass.
- `uv run pytest`: 570 passed, 1 skipped (semcache not installed), 7 deselected (38 new).
  - **Formulas:** each one against a small example worked out by hand, with the arithmetic in the test.
  - **Replay, byte for byte:** a stubbed live run (Nova replaced by a script) over 2 months is recorded, then replayed twice. All 10 files are identical and the replays make 0 calls. The stub's one escalation gives 10/11 fields before and 11/11 after, and the cost equals the hand-computed sum.
  - **No double payment:** a live run stopped after month 1 and started again pays for month 2 only.
  - **Refusals:** a missing recording or answer, stale or missing data, fake numbers outside `reports/tmp/`, and contradictory options.
- **`orchestrator eval --suite e2e --split dev` (fake model):** 15 months, 297 cases, 253 invoices in 31 s, reports in `reports/tmp/dev/`. With a perfect reader every case comes out as labelled: 0 unsafe actions, and exactly the 158 cases that may be automatic are. **This is not a result about any model.**

## For Task 18
- **The dev live run costs at most USD 3.14** (648 calls, every answer full length, every invoice escalated). The spec expects about USD 0.9.
- **Live runs never use a model for e-mails or the report summary.** The runner does not pass the communicator or the reporter a client, so live runs use the fixed templates and write no summary (since Task 13). The code and its tests exist; only the wiring is missing. It does not affect these metrics.
- **All 297 dev labels are "assistant reviewed".** The human spot-check (`data/review/review_sample.csv`) is still open, and every report says so.
