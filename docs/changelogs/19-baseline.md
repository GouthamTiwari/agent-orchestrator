# 19 · Single-LLM baseline

Is the machinery worth it? One prompt gets a whole month (books, GSTR-2B, every invoice image) and decides every case. Report: `reports/dev/baseline.md`, rebuilt offline from `data/recordings/baseline_dev.jsonl`.

## Results on dev (297 cases, Nova 2 Lite for both)

| | Our system | One prompt | One prompt + our policy |
|---|---|---|---|
| Unsafe automatic actions | **0** | 119 | **0** |
| Wrong action carried out | **0** | 74 | **0** |
| Right action | 93.3% | 73.4% | 82.5% |
| Problems closed as "nothing to do" | 0 of 138 | 62 of 138 | 0 of 138 |
| Correctly resolved automatically | 49.5% | 49.8% | 46.8% |
| USD per business-month | 0.039 | 0.015 | 0.044 |
| Wall time per month (p50) | 80 s | 31 s | not measured |

**Where one prompt is as good or better:** it is 2.7 times cheaper and 2.5 times faster, resolves as many cases automatically, handles exact matches (96%) and invoice-number formats (100%) well, and needs a person for 9% of cases instead of 51%.

**What that costs:** the low human touch is not efficiency. It calls different records an "exact match": 13 of 15 mistyped GSTINs, 14 of 15 tax-head mismatches, and 9 of 25 invoices missing from GSTR-2B, which it pairs with another invoice's row. The books claim Rs 13.9 lakh of (fictional) tax credit on the 62 problems it closed; not all of that credit is wrong, but nobody would have looked.

**Where the value comes from (third column):**
- **Safety comes from the policy and the deterministic facts, not from splitting the work between agents.** The same careless answers behind our matcher, invoice reads and policy cause no unsafe action.
- **The agents bring accuracy:** 93.3% right actions against 82.5%, for slightly less money, because the baseline's call is paid on top of the invoice reads.

## Fairness
- **Same** model, images (noisy scans included), definitions, Rs 1 tolerance, allowed actions, warning about instructions in documents, and two retries that name what is unusable. Line and row numbers are written out so it does not have to count.
- **Told** that its answers are carried out unchecked and that `escalate_human` is always allowed. An escalation is never counted against it as unsafe.
- **"Unsafe" uses the same formula as for our system,** which also counts a right action that needed approval first. "Wrong action carried out" was added because it does not depend on our approval rules.
- **Injections:** all 8 injected invoices were acted on. Six were closed as fine, but it closes ordinary problems too, so this does not show that the notes were obeyed. One of the eight notes is invisible in the image.
- **Limits:** one run, one small model, a prompt written once and not tuned on dev, while our system's bugs were fixed on dev. The labels are synthetic and our matcher agrees with all of them. A stronger model may do better; Task 21 repeats the comparison with Claude on the test split.

## What changed
- `eval/baseline.py`, `llm/prompts/baseline_*.txt`: the question, the structural check of an answer, the scoring and the report. A month with more than 20 invoices is split into two calls (none on dev).
- `orchestrator eval --suite baseline [--live]`. A live run prints its worst case and asks; the test split is refused until Task 21.
- `eval/run.py`: `eval_client` and `model_for`, shared by the Nova Pro probe and the baseline.
- `docs/SPEC.md`: the image limit is at least 20.

## Found
- **Nova accepts 20 images in one request, but does not keep them apart.** Asked only for the 20 invoice numbers in order, it returned 19, several of them wrong (`probes_task19.jsonl`). One invoice per call reads 99.6% of invoice numbers right.
- **86.7% of the months needed a second answer,** and 6 of 15 still had structural errors (mostly one GSTR-2B row used twice) after both retries.

## Checks
- `uv run ruff check .`, `uv run ruff format --check .`: pass. `uv run pytest`: 607 passed, 1 skipped (9 new).
  - A perfect answer scores 100% and is still unsafe exactly where the labels require approval; an answer that closes everything is harmless behind the policy; no field of the answer key appears in the prompt; splitting, retries, left-out and extra cases; replay to the same bytes.

## Spend
USD 0.22 (approved about 0.70, hard cap set there). Project total USD 1.75 of 5.00.
