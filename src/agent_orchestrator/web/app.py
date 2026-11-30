"""The approval UI (spec 11): FastAPI + Jinja, served on 127.0.0.1 only.

    uv run orchestrator serve          # http://127.0.0.1:8000

Pages: runs, one run (its report, budget and a Resume button), the approval queue, one case
with its evidence side by side, the trace timeline, and ``/metrics``.

Safety:
- Templates autoescape, and none uses ``|safe``: document text is shown escaped, in a box
  labelled untrusted. An injected ``<script>`` is displayed as text, never run (tested).
- Every POST carries a per-process form token, so another site cannot post a form here.
- Approve, edit and reject call ``toolfns`` as the person (``APPROVER_NAME``, else the OS user):
  edits only to allowed options, a reason for edits and rejections. Each is audited.
- The Ask box sends the typed question plus the case's mismatch type to Regulatory RAG; never
  document text. Its answers are for the person only and never feed the policy.
- Pages work without JavaScript: forms post, the server redirects (no HTMX yet).
"""

from __future__ import annotations

import datetime as dt
import html
import json
import secrets
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from agent_orchestrator.agents.research import MEANING
from agent_orchestrator.interfaces.adapters import load_answerer, load_guard
from agent_orchestrator.money import format_inr
from agent_orchestrator.orchestrator import runner
from agent_orchestrator.orchestrator.graph import PURPOSE_AGENT, load_run_state
from agent_orchestrator.policy.engine import default_policy
from agent_orchestrator.render import render_page_png
from agent_orchestrator.store.repo import StoreError
from agent_orchestrator.tools import toolfns
from agent_orchestrator.web import metrics

HERE = Path(__file__).resolve().parent
HOST = "127.0.0.1"  # one local user; never listen on other interfaces
ACTION_LABELS = {
    "none": "No action (records agree)",
    "chase_supplier_and_hold_itc": "Hold the credit and chase the supplier",
    "verify_with_supplier": "Verify the figures with the supplier",
    "correct_books": "Correct our books",
    "escalate_human": "Keep it with a person",
}
AGENT_ORDER = ["intake", "extraction", "matcher", "research", "planner", "policy", "approvals",
               "communicator", "reporter", "llm"]  # fmt: skip


def create_app(
    db_path: Path | str = runner.DEFAULT_DB,
    runs_dir: Path | str = runner.DEFAULT_RUNS,
    *,
    ask: Any = "auto",
) -> FastAPI:
    """``ask``: a callable ``question -> answer dict``, ``None`` to hide the Ask box, or
    ``"auto"`` to use Regulatory RAG when it is installed and its database is up."""
    db_path, runs_dir = Path(db_path), Path(runs_dir)
    repo = runner.ThreadRepo(db_path)
    guard, _ = load_guard()
    policy = default_policy()
    if ask == "auto":
        ask, _ = load_answerer()
    app = FastAPI(title="agent-orchestrator", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.form_token = secrets.token_urlsafe(32)
    app.state.repo = repo
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.filters["inr"] = lambda p: format_inr(int(p)) if p is not None else "-"
    templates.env.globals.update(action_label=lambda a: ACTION_LABELS.get(a, a))

    def page(request: Request, name: str, status: int = 200, **ctx: Any) -> HTMLResponse:
        pending = repo.conn.execute(
            "SELECT COUNT(*) FROM approvals WHERE status = 'pending'"
        ).fetchone()[0]
        return templates.TemplateResponse(request, name, {"token": app.state.form_token,
                                                          "pending_total": pending, **ctx},
                                          status_code=status)  # fmt: skip

    def check_token(token: str) -> None:
        if not secrets.compare_digest(token or "", app.state.form_token):
            raise HTTPException(403, "missing or wrong form token")

    def run_row(run_id: str) -> dict[str, Any]:
        try:
            return repo.get_run(run_id)
        except StoreError as exc:
            raise HTTPException(404, "no such run") from exc

    def ctx_for(run_id: str) -> toolfns.ToolContext:
        row = run_row(run_id)
        return toolfns.ToolContext(
            repo=repo, guard=guard, business_id=row["business_id"], period=row["period"],
            month_loader=month, state_loader=lambda rid: load_run_state(db_path, rid),
        )  # fmt: skip

    def month(run_id: str):
        from agent_orchestrator.agents.intake import run_intake

        cfg = runner.RunConfig.load(runs_dir, run_id)
        invoices = Path(cfg.invoices_dir) if cfg.invoices_dir else None
        r = run_intake(Path(cfg.books_path), Path(cfg.portal_path), cfg.period, invoices)
        return {b.line_no: b for b in r.books}, {p.index: p for p in r.portal}

    def report_of(run_id: str) -> dict[str, Any] | None:
        path = runs_dir / run_id / "report.json"
        return json.loads(path.read_text("utf-8")) if path.is_file() else None

    def run_approvals(run_id: str) -> list[Any]:
        ids = load_run_state(db_path, run_id).get("approval_ids", [])
        return [a for a in (repo.get_approval(i) for i in ids) if a is not None]

    # --- runs --------------------------------------------------------------------------------

    @app.get("/", response_class=HTMLResponse)
    def runs(request: Request):
        rows = [dict(r) for r in repo.conn.execute("SELECT * FROM runs ORDER BY started_at DESC")]
        return page(request, "runs.html", runs=rows)

    @app.get("/runs/{run_id}", response_class=HTMLResponse)
    def run_page(request: Request, run_id: str, error: str = ""):
        row = run_row(run_id)
        approvals = run_approvals(run_id)
        waiting = [a for a in approvals if a.status == "pending"]
        can_resume = row["status"] == "paused" and not waiting
        return page(request, "run.html", run=row, report=report_of(run_id),
                    approvals=approvals, waiting=waiting, can_resume=can_resume,
                    error=error)  # fmt: skip

    @app.post("/runs/{run_id}/resume")
    def resume(run_id: str, token: Annotated[str, Form()] = ""):
        check_token(token)
        row = run_row(run_id)
        if any(a.status == "pending" for a in run_approvals(run_id)) or row["status"] != "paused":
            return RedirectResponse(f"/runs/{run_id}?error=not-ready", status_code=303)
        runner.resume_run(run_id, db_path=db_path, runs_dir=runs_dir)
        return RedirectResponse(f"/runs/{run_id}", status_code=303)

    # --- one case and its evidence -----------------------------------------------------------

    def case_view(run_id: str, case_key: str) -> dict[str, Any]:
        ctx = ctx_for(run_id)
        try:
            info = toolfns.get_case(ctx, run_id, case_key)
            invoice = toolfns.read_invoice(ctx, run_id, case_key, include_untrusted_text=True)
        except toolfns.ToolRefused as exc:
            raise HTTPException(404, "no such case in this run") from exc
        _unescape_for_jinja(invoice)
        case = info["case"]
        books, portal = month(run_id)
        state = load_run_state(db_path, run_id)
        proposal = next((p for p in reversed(state.get("proposals", []))
                         if p.case_key == case_key), None)  # fmt: skip
        research = next((r for r in reversed(state.get("research", []))
                         if r.mismatch_type == case["mismatch_type"]), None)  # fmt: skip
        rules = {r.id: r for r in policy.rules}
        fired = [{"id": rid, "outcome": rules[rid].outcome if rid in rules else "",
                  "description": " ".join(rules[rid].description.split()) if rid in rules else "",
                  "sources": [s.model_dump() for s in rules[rid].sources] if rid in rules else []}
                 for rid in info["decision"]["fired_rules"]]  # fmt: skip
        return {
            "run_id": run_id,
            "info": info,
            "case": case,
            "meaning": MEANING.get(case["mismatch_type"], ""),
            "book": books.get(case["book_lines"][0]) if case["book_lines"] else None,
            "p2b": portal.get(case["portal_index"]) if case["portal_index"] is not None else None,
            "invoice": invoice,
            "proposal": proposal,
            "research": research,
            "snippets": snippet_details(research),
            "fired": fired,
        }

    def snippet_details(research: Any) -> list[dict[str, Any]]:
        """The cited passages with their links, from the research cache entry they came from."""
        if research is None:
            return []
        wanted = list(research.snippet_ids)
        found: dict[str, dict[str, Any]] = {}
        rows = []
        if _has_table("kv_cache"):
            pattern = f"research:%:{research.mismatch_type}:%"
            rows = repo.conn.execute("SELECT value FROM kv_cache WHERE key LIKE ?", (pattern,))
        for (value,) in rows:
            for s in json.loads(value).get("snippets", []):
                if s["snippet_id"] in wanted:
                    found[s["snippet_id"]] = s
        return [found.get(i, {"snippet_id": i}) for i in wanted]

    def _has_table(name: str) -> bool:
        return (
            repo.conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
            ).fetchone()
            is not None
        )

    @app.get("/runs/{run_id}/cases/{case_key}", response_class=HTMLResponse)
    def case_page(request: Request, run_id: str, case_key: str):
        view = case_view(run_id, case_key)
        approval = view["info"]["approval"]
        return page(request, "case.html", **view, approval=approval, ask_enabled=ask is not None)

    @app.get("/runs/{run_id}/cases/{case_key}/page.png")
    def page_image(run_id: str, case_key: str):
        row = run_row(run_id)
        case = repo.get_case(row["business_id"], row["period"], case_key)
        cfg = runner.RunConfig.load(runs_dir, run_id)
        if case is None or not case.pdf_file or not cfg.invoices_dir:
            raise HTTPException(404, "no invoice for this case")
        base = Path(cfg.invoices_dir).parent.resolve()
        pdf = (base / case.pdf_file).resolve()
        if not pdf.is_relative_to(base) or not pdf.is_file():  # no path tricks
            raise HTTPException(404, "no invoice for this case")
        return Response(render_page_png(pdf), media_type="image/png")

    # --- approvals ---------------------------------------------------------------------------

    @app.get("/approvals", response_class=HTMLResponse)
    def queue(request: Request):
        rows = []
        for a in repo.list_approvals("pending"):  # oldest first
            case = repo.conn.execute(
                "SELECT mismatch_type, case_json FROM cases WHERE case_key = ?", (a.case_key,)
            ).fetchone()
            at_risk = json.loads(case["case_json"])["itc_at_risk_paise"] if case else None
            rows.append({"approval": a, "mismatch_type": case[0] if case else "?",
                         "itc_at_risk_paise": at_risk})  # fmt: skip
        return page(request, "approvals.html", rows=rows)

    def approval_or_404(approval_id: str):
        a = repo.get_approval(approval_id)
        if a is None:
            raise HTTPException(404, "no such approval")
        return a

    @app.get("/approvals/{approval_id}", response_class=HTMLResponse)
    def approval_page(request: Request, approval_id: str, error: str = "", status: int = 200,
                      answer: dict[str, Any] | None = None, question: str = ""):  # fmt: skip
        a = approval_or_404(approval_id)
        view = case_view(a.run_id, a.case_key)
        return page(request, "case.html", status=status, **view, approval=a.model_dump(mode="json"),
                    approval_record=a, error=error, ask_enabled=ask is not None, answer=answer,
                    question=question,
                    edit_options=[o for o in a.allowed_options if o != a.proposed])  # fmt: skip

    @app.post("/approvals/{approval_id}/decide")
    def decide(
        request: Request,
        approval_id: str,
        token: Annotated[str, Form()] = "",
        decision: Annotated[str, Form()] = "",
        action: Annotated[str, Form()] = "",
        reason: Annotated[str, Form()] = "",
    ):
        check_token(token)
        approval_or_404(approval_id)
        try:
            if decision == "approve":
                toolfns.approve(repo, approval_id)
            elif decision == "edit":
                toolfns.edit(repo, approval_id, action, reason=reason)
            elif decision == "reject":
                toolfns.reject(repo, approval_id, reason=reason)
            else:
                raise toolfns.HumanActionError("choose approve, edit or reject")
        except toolfns.HumanActionError as exc:
            return approval_page(request, approval_id, error=str(exc), status=400)
        return RedirectResponse(f"/approvals/{approval_id}", status_code=303)

    @app.post("/approvals/{approval_id}/ask", response_class=HTMLResponse)
    def ask_box(
        request: Request,
        approval_id: str,
        token: Annotated[str, Form()] = "",
        question: Annotated[str, Form()] = "",
    ):
        check_token(token)
        a = approval_or_404(approval_id)
        if ask is None:
            raise HTTPException(404, "the Ask box needs Regulatory RAG")
        q = " ".join(question.split())[:500]
        if not q:
            return approval_page(request, approval_id, error="type a question first", status=400)
        case = repo.conn.execute(
            "SELECT mismatch_type FROM cases WHERE case_key = ?", (a.case_key,)
        ).fetchone()
        mt = case[0] if case else ""
        # Only the typed question and the mismatch type: never text from the invoice.
        prompt = f"{q}\n\n(Context: GST input tax credit; {MEANING.get(mt, mt)})"
        return approval_page(request, approval_id, answer=ask(prompt), question=q)

    # --- trace and metrics -------------------------------------------------------------------

    @app.get("/runs/{run_id}/trace", response_class=HTMLResponse)
    def trace(request: Request, run_id: str):
        run_row(run_id)
        spans = repo.list_spans(run_id)
        bars = timeline(spans)
        return page(request, "trace.html", run_id=run_id, bars=bars,
                    totals=totals(spans))  # fmt: skip

    @app.get("/metrics")
    def metrics_page():
        return Response(metrics.render(lambda: repo), media_type=metrics.CONTENT_TYPE_LATEST)

    app.state.close = repo.close
    return app


def _unescape_for_jinja(invoice: dict[str, Any]) -> None:
    """``toolfns`` HTML-escapes document text for MCP clients. Jinja escapes everything it
    prints, so undo the first escaping here: the page then escapes exactly once (and shows
    ``<script>`` as text, not ``&lt;script&gt;``)."""
    for f in invoice.get("fields", {}).values():
        if f["value"] is not None:
            f["value"] = html.unescape(f["value"])
    box = invoice.get("untrusted_document_text")
    if box:
        box["text"] = html.unescape(box["text"])


def timeline(spans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One bar per span: left offset and width as a share of the run's wall time."""
    if not spans:
        return []

    def t(s: str) -> float:
        return dt.datetime.fromisoformat(s).timestamp()

    start = min(t(s["started_at"]) for s in spans)
    end = max(t(s["finished_at"]) for s in spans)
    total = max(end - start, 1e-6)
    out = []
    for s in sorted(spans, key=lambda x: (x["started_at"], x["span_id"])):
        agent = s["agent"]
        label = PURPOSE_AGENT.get(s["name"].split("-")[0], agent) if agent == "llm" else agent
        out.append({
            **s,
            "label": label,
            "css": agent if agent in AGENT_ORDER else "other",
            "left": round(100 * (t(s["started_at"]) - start) / total, 3),
            "width": max(round(100 * s["latency_ms"] / 1000 / total, 3), 0.2),
        })  # fmt: skip
    return out


def totals(spans: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "spans": len(spans),
        "llm_calls": sum(1 for s in spans if s["agent"] == "llm"),
        "tokens": sum(s["input_tokens"] + s["output_tokens"] for s in spans),
        "usd": round(sum(s["usd"] for s in spans), 6),
        "errors": sum(1 for s in spans if s["error"]),
    }
