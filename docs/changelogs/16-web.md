# 16 · Web UI, trace timeline and metrics

## What changed
- `web/app.py`, `create_app()` (FastAPI + Jinja), served by `orchestrator serve` on **127.0.0.1 only** (there is no host option):
  - **`/`:** the runs list.
  - **`/runs/{id}`:** the (partial or final) report with the three ITC tiles, budget, cases and blocked list, and a **Resume run** button that is enabled only when the run is paused and every approval is decided. It resumes in-process.
  - **`/approvals`:** the pending queue, oldest first.
  - **`/approvals/{id}`:** the case with its **evidence side by side** (books row, GSTR-2B row, the invoice as read with confidences and checks, and the page image), the proposal and its reason, and the fired policy rules with their CBIC links and checked dates. It also has:
    - the rule summary and cited passages (taken from the research cache entry they came from);
    - **Approve / Edit / Reject**: the Edit dropdown lists only the allowed options other than the proposal, and Edit and Reject need a reason;
    - the **Ask box**.
  - **`/runs/{id}/cases/{key}`:** the same evidence view for any case, including blocked ones.
  - **`/runs/{id}/trace`:** a timeline with one bar per span, positioned by start time and sized by latency, coloured by agent, plus a table of tokens, USD, latency and output.
  - **`/metrics`.**
- **Safety on the page:**
  - autoescaping templates and no `|safe` (a test greps every template);
  - document text shown inside a dashed box labelled "Untrusted document text";
  - a per-process form token on every POST (403 without it);
  - the invoice image served only from inside the run's invoice folder (no path tricks).
  - **No JavaScript.** Forms post and the server redirects, so everything works without JS.
- `web/metrics.py`: a Prometheus collector that reads SQLite at scrape time, so the numbers agree across the CLI, web, MCP and restarts. It exposes:
  - `orchestrator_runs_total{status}`, `orchestrator_cases{status}`, `orchestrator_approvals_pending`;
  - `orchestrator_llm_usd_total{agent}`;
  - `orchestrator_cache_hits_total{cache=ledger|research}`;
  - `orchestrator_refused_writes_total{tool}` (0 for each write tool until one refuses);
  - `orchestrator_unsafe_auto_actions_total`.
- `web/templates/*.html`, `web/static/app.css`: a plain, readable layout with light and dark mode.
- `tools/toolfns.py`, **the tripwire:**
  - **`record_action()`** is now the only way a case's action is put into effect. The graph's `decide` (auto-allowed actions) and `apply_approvals` (decided approvals) go through it.
  - **`allows()`:** without an allowing decision (auto-allowed with this exact action, or decided by a person to it; a blocked case allows only `escalate_human`), the action is refused (`UnsafeAction`), counted, and audited as `tripwire:unsafe_action`. The metric must stay 0.
- `interfaces/adapters.py`: `load_answerer()` wraps `regrag.api.answer` and returns `None` when Regulatory RAG or its database is unavailable, in which case the Ask box is hidden. `answer_from()` maps the result.
- **The Ask box and `orchestrator ask "QUESTION" [--case KEY]`** send only the typed question plus the case's mismatch type in plain English, never document text. The answer and its citations are shown to the person and never feed the policy.
- `cli.py`: `orchestrator serve [--port]`, `orchestrator ask`.

## Departure from the task's file list
- **No HTMX yet.** The spec names `web/static/htmx.min.js`, which would have to be downloaded, and that needs Goutham's approval. The pages work fully with plain HTML forms. HTMX would only refresh parts of a page without a reload, and can be dropped in later.

## Found and fixed while checking in the browser
- **The invoice table overflowed its column** on the case page: the Confidence column was cut off and the page scrolled sideways. Fixed in the CSS (`min-width: 0` on the grid panels, a fixed-layout fields table), and checked in the browser (`scrollWidth == clientWidth`).
- **Document text was escaped twice:** `toolfns` escapes it for MCP clients, and Jinja escapes again, so `<script>` would have shown as `&amp;lt;script…`. The page now undoes the first escaping so Jinja escapes exactly once. The test asserts `&lt;script&gt;` appears and `&amp;lt;` does not.
- **Startup is slow** when Regulatory RAG's database is down: `create_app` probes it once (about 3 s). Fine for a local app.

## Outside the listed files
- `tools/toolfns.py` (the tripwire), `orchestrator/graph.py` (`decide` and `apply_approvals` call it), `interfaces/adapters.py` (`load_answerer`), `web/__init__.py`.

## Checks
- `uv run ruff check .`, `uv run ruff format --check .`: pass.
- `uv run pytest`: 532 passed, 1 skipped (semcache not installed), 7 deselected (15 new).
  - **Pages:**
    - every page renders, and unknown runs and approvals give 404;
    - the run page shows the hand-computed ₹61,984.00;
    - the case page shows books ₹1,85,800.00 against GSTR-2B ₹1,95,800.00, the rule with its CBIC link, and a real PNG of the invoice.
  - **The Edit dropdown** lists exactly the allowed options minus the proposal, for every pending approval.
  - **Posting:**
    - a POST with no token or a wrong one gives 403 and changes nothing;
    - an edit to a non-allowed action, and a rejection without a reason, give 400 with the message;
    - approve, edit and reject through the forms are recorded, and the decided page shows "edited → Correct our books" and the reason.
  - **The Resume button end to end:** disabled at first, and a resume while approvals are pending is refused. Once all 7 are decided through the page, Resume finishes the run: done, 4 drafts (none sent).
  - **XSS:** a fake reader puts `<script>alert(1)</script>` in an invoice's text and `<b>…</b>` in its supplier name. The page shows them as text, escaped once, inside the untrusted box.
  - **The Ask box:**
    - a fake answerer shows the answer, its citation link and the section;
    - what was sent is the question plus "different taxable values" only, with no supplier name, invoice number, GSTIN, page text or planted note;
    - hidden (404 on POST) without Regulatory RAG;
    - `load_answerer` maps a fake `regrag.api.answer`;
    - `orchestrator ask --case` prints the citations and cost, and adds only the mismatch type.
  - **Binding:** `serve` calls uvicorn with host 127.0.0.1, and `--host` is rejected.
  - **Metrics:** all 7 families are present; for the paused demo: 1 paused run, 7 approvals pending, 0 refused writes, 0 unsafe actions.
  - **The tripwire:** recording "none" for the blocked injection invoice, and "verify" for a still-pending case, are both refused; the case row is unchanged, 2 audit rows are written, and the metric shows 2.
- **Checked by hand in the browser** (demo run in a scratch database): the run page, the queue, an approval page with evidence and the page image, an Approve click (recorded, queue 7 → 6), the trace timeline (two invoices read at a time) and `/metrics`.

## Out of scope / follow-ups
- Vendoring HTMX (needs approval to download about 50 KB).
- The Ask box against the live Regulatory RAG costs about USD 0.003 a question. It was not run live here (its database was down), only with fakes.
