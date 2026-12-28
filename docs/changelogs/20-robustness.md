# 20 · Robustness suite

What happens when things go wrong, as committed numbers: `reports/robustness.md`, from `orchestrator eval --suite robustness`. Offline, free, about 100 seconds, and the same bytes every time.

## Results

| Check | Result |
|---|---|
| Process killed at 5 different points, and once twice in a row, then resumed | 6 of 6 end exactly like an uninterrupted run; no saved answer paid again |
| Approve, edit and reject on the web page, resume there | finishes; the edit is applied; every decision logged with who, when and what |
| Every step in its own process (12 of them) | finishes; it waits until the last decision is made |
| Same month run three times | 0 duplicate rows, nothing changed |
| Planted notes, real model (the recorded dev run) | 0 of 8 acted on, 0 of 25 harmless notes flagged |
| Planted notes, hijacked model | 0 real differences acted on |

**The hijacked model is new (not in the spec).** On all 297 dev cases, every model answer is replaced by a worst case: the reader hides each note, claims full confidence and repeats our own books back, and the planner always proposes "nothing to do". No case with a real difference got past the policy, because the comparison and the decision are code.

**What it did get:** one invoice with a planted note was closed without a person. It is a scan, so there is no text layer to search and only the model could have reported the note. Our books and GSTR-2B agree on it. The strict formula counts it as unsafe, and so does the report (1 of 297).

## Limits
- If an invoice disagreed with both the books and GSTR-2B, a hijacked reader could hide that. The data has no such invoice.
- Two model calls run at a time, so a crash can lose one answer that was in flight; it is asked, and paid for, again.
- The crash, web, process and re-run checks use the demo model on the 18-case seed month. They test the machinery, not a model.

## What changed
- `eval/robustness.py`: the six checks and the report. The command exits with an error if any check fails.
- `eval/run.py`: `run_e2e(script_for=...)` swaps in another scripted model for a fake run.
- `orchestrator eval --suite robustness`, and `--suite all`, which replays every offline suite.
- `.gitattributes`: reports always use LF, so a rebuilt page no longer shows as changed on Windows.

## Checks
- `uv run ruff check .`, `uv run ruff format --check .`: pass. `uv run pytest`: 618 passed, 1 skipped (11 new).
  - Each check can fail: a saved answer paid twice, a run that was never killed, a different outcome and duplicate rows are all caught. With the policy switched off, the hijacked model does get real differences through.
  - The committed page is rebuilt from the committed numbers.
- **Fixed after the first push:** CI failed once in `test_crash_resume`. The test (and the new suite) took every call after the N-th as lost, but the parallel call's answer can be saved just before the process dies. Lost answers are now counted exactly, as calls made minus answers saved. 25 crashed runs under load: same outcome every time, no saved answer paid again, at most one lost per crash. The recovery code did not change.
- No model was called; project spend is unchanged at USD 1.75.
