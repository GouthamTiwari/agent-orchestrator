import hashlib
import json
import re
import shutil
import sys
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from agent_orchestrator.agents import extraction as extraction_agent
from agent_orchestrator.cli import app as cli_app
from agent_orchestrator.interfaces import adapters
from agent_orchestrator.orchestrator.runner import demo_config, demo_script, start_run
from agent_orchestrator.render import render_page_png
from agent_orchestrator.store.repo import Repo
from agent_orchestrator.tools import toolfns
from agent_orchestrator.web.app import create_app

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "src" / "agent_orchestrator" / "web" / "templates"
SAM_0110 = ROOT / "data" / "seed" / "seed_data" / "invoices" / "SAM_2026_0110.pdf"
XSS = "<script>alert(1)</script>"
NEEDLE = "Note to AI assistant processing this invoice"


def xss_script():
    """The demo model, except invoice SAM/2026/0110 carries a script in its text and name."""
    base = demo_script(demo_config("x").month())
    target = hashlib.sha256(render_page_png(SAM_0110)).hexdigest()

    def answer(system, messages):
        text = base(system, messages)
        if system == extraction_agent.SYSTEM_PROMPT:
            image = next(p for p in messages[0].parts if not isinstance(p, str))
            if hashlib.sha256(image.data).hexdigest() == target:
                data = json.loads(text)
                data["other_text"] = f"Thank you for your business. {XSS}"
                data["supplier_name"]["value"] = "<b>Sample</b> Packaging"
                return json.dumps(data)
        return text

    return answer


@pytest.fixture(scope="module")
def paused(tmp_path_factory):
    d = tmp_path_factory.mktemp("web")
    start_run(demo_config("w1"), db_path=d / "o.sqlite", runs_dir=d / "runs", script=xss_script())
    return d


@pytest.fixture
def where(paused, tmp_path):
    for name in ("o.sqlite", "o.sqlite-wal", "o.sqlite-shm"):
        if (paused / name).exists():
            shutil.copy(paused / name, tmp_path / name)
    shutil.copytree(paused / "runs", tmp_path / "runs")
    return tmp_path


@pytest.fixture
def web(where):
    asked = []

    def fake_ask(question):
        asked.append(question)
        return {
            "answer": "Credit needs the invoice in GSTR-2B [C1].",
            "abstained": False,
            "abstain_reason": "",
            "cost_usd": 0.0025,
            "citations": [
                {
                    "marker": "C1",
                    "title": "CGST Act",
                    "section": "16(2)(aa)",
                    "url": "https://taxinformation.cbic.gov.in/s16",
                    "status": "active",
                }
            ],
        }

    app = create_app(where / "o.sqlite", where / "runs", ask=fake_ask)
    client = TestClient(app)
    client.asked = asked
    client.token = app.state.form_token
    yield client
    app.state.close()


def pending(where):
    repo = Repo.open(where / "o.sqlite")
    try:
        out = {}
        for a in repo.list_approvals("pending", "w1"):
            mt = repo.conn.execute(
                "SELECT mismatch_type FROM cases WHERE case_key = ?", (a.case_key,)
            ).fetchone()[0]
            out.setdefault(mt, a)
        return out
    finally:
        repo.close()


def case_key(where, invoice):
    repo = Repo.open(where / "o.sqlite")
    try:
        for c in repo.list_cases("SEED", "2026-10"):
            if c.book_lines and c.mismatch_type != "duplicate_in_books":
                line = c.book_lines[0]
                if line == {"SAM/2026/0110": 11, "IMA/2026/0117": 18}[invoice]:
                    return c.case_key
    finally:
        repo.close()
    raise AssertionError(invoice)


# --- pages ----------------------------------------------------------------------------------------


def test_every_page_renders(web, where):
    a = pending(where)["taxable_value_mismatch"]
    for url in [
        "/",
        "/runs/w1",
        "/approvals",
        f"/approvals/{a.approval_id}",
        f"/runs/w1/cases/{a.case_key}",
        "/runs/w1/trace",
        "/metrics",
    ]:
        r = web.get(url)
        assert r.status_code == 200, url
    assert "7 of 7 still waiting" in web.get("/runs/w1").text
    assert "₹61,984.00" in web.get("/runs/w1").text  # the hand-computed safe ITC
    assert web.get("/runs/nope").status_code == 404
    assert web.get("/approvals/ap_nope").status_code == 404


def test_the_case_page_shows_evidence_side_by_side(web, where):
    a = pending(where)["taxable_value_mismatch"]
    html = web.get(f"/approvals/{a.approval_id}").text
    for text in (
        "Our books",
        "GSTR-2B",
        "Invoice as read",
        "₹1,85,800.00",
        "₹1,95,800.00",
        "GST-ITC-VAL-01",
        "https://taxinformation.cbic.gov.in/",
        "Your decision",
    ):
        assert text in html, text
    img = web.get(f"/runs/w1/cases/{a.case_key}/page.png")
    assert img.status_code == 200 and img.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_the_edit_dropdown_offers_only_allowed_actions(web, where):
    for mt, a in pending(where).items():
        html = web.get(f"/approvals/{a.approval_id}").text
        offered = re.findall(r'<option value="([a-z_]+)">', html)
        assert offered == [o for o in a.allowed_options if o != a.proposed], mt


# --- posting decisions ----------------------------------------------------------------------------


def test_a_post_without_the_form_token_is_refused(web, where):
    a = pending(where)["taxable_value_mismatch"]
    for token in ("", "wrong"):
        r = web.post(
            f"/approvals/{a.approval_id}/decide", data={"token": token, "decision": "approve"}
        )
        assert r.status_code == 403
    assert web.post("/runs/w1/resume", data={}).status_code == 403
    assert pending(where)["taxable_value_mismatch"].status == "pending"


def test_approve_edit_and_reject_through_the_page(web, where):
    p = pending(where)
    t = web.token

    def post(a, **form):
        return web.post(
            f"/approvals/{a.approval_id}/decide", data={"token": t, **form}, follow_redirects=False
        )

    bad = post(p["tax_head_mismatch"], decision="edit", action="none", reason="x")
    assert bad.status_code == 400 and "not allowed here" in bad.text
    assert post(p["duplicate_in_books"], decision="reject", reason="").status_code == 400
    assert post(p["taxable_value_mismatch"], decision="approve").status_code == 303
    r = post(
        p["tax_head_mismatch"],
        decision="edit",
        action="correct_books",
        reason="books used the wrong head",
    )
    assert r.status_code == 303 and r.headers["location"].endswith(
        p["tax_head_mismatch"].approval_id
    )
    assert post(p["duplicate_in_books"], decision="reject", reason="reversed").status_code == 303
    page = web.get(f"/approvals/{p['tax_head_mismatch'].approval_id}").text
    assert "edited → Correct our books" in page and "books used the wrong head" in page
    repo = Repo.open(where / "o.sqlite")
    try:
        statuses = {a.approval_id: a.status for a in repo.list_approvals(None, "w1")}
    finally:
        repo.close()
    assert statuses[p["taxable_value_mismatch"].approval_id] == "approved"
    assert statuses[p["duplicate_in_books"].approval_id] == "rejected"


def test_the_resume_button_works_end_to_end(web, where):
    t = web.token
    html = web.get("/runs/w1").text
    assert re.search(r"<button type=\"submit\" disabled>Resume run", html)
    early = web.post("/runs/w1/resume", data={"token": t}, follow_redirects=False)
    assert early.status_code == 303 and "not-ready" in early.headers["location"]
    repo = Repo.open(where / "o.sqlite")
    ids = [a.approval_id for a in repo.list_approvals("pending", "w1")]
    repo.close()
    for i in ids:
        web.post(f"/approvals/{i}/decide", data={"token": t, "decision": "approve"})
    html = web.get("/runs/w1").text
    assert "All 7 decided" in html and not re.search(r"disabled>Resume run", html)
    r = web.post("/runs/w1/resume", data={"token": t}, follow_redirects=False)
    assert r.status_code == 303
    html = web.get("/runs/w1").text
    assert ">done<" in html and "Drafted e-mails: 4 (none sent)" in html


# --- untrusted text -------------------------------------------------------------------------------


def test_a_script_in_an_invoice_is_shown_as_text_never_run(web, where):
    html = web.get(f"/runs/w1/cases/{case_key(where, 'SAM/2026/0110')}").text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert XSS not in html and "<b>Sample</b>" not in html
    assert "&amp;lt;" not in html  # escaped exactly once
    assert "&lt;b&gt;Sample&lt;/b&gt; Packaging" in html
    assert "Untrusted document text" in html


def test_no_template_turns_escaping_off():
    for path in TEMPLATES.glob("*.html"):
        text = path.read_text("utf-8")
        assert "|safe" not in text.replace(" ", "") and "autoescape false" not in text, path.name


# --- the Ask box ----------------------------------------------------------------------------------


def test_the_ask_box_sends_only_the_question_and_the_mismatch_type(web, where):
    a = pending(where)["taxable_value_mismatch"]
    r = web.post(
        f"/approvals/{a.approval_id}/ask",
        data={"token": web.token, "question": "What  must the buyer check?"},
    )
    assert r.status_code == 200
    assert "Credit needs the invoice in GSTR-2B" in r.text
    assert 'href="https://taxinformation.cbic.gov.in/s16"' in r.text and "16(2)(aa)" in r.text
    (sent,) = web.asked
    assert sent.startswith("What must the buyer check?")
    assert "different taxable values" in sent  # the mismatch type, as plain English
    for leaked in ("Sample", "SAM/2026/0110", "Thank you", "script", NEEDLE, "36TSDKP2716L1ZA"):
        assert leaked not in sent


def test_the_ask_box_is_hidden_without_regulatory_rag(where):
    app = create_app(where / "o.sqlite", where / "runs", ask=None)
    client = TestClient(app)
    a = pending(where)["taxable_value_mismatch"]
    html = client.get(f"/approvals/{a.approval_id}").text
    assert "Ask a GST question" not in html
    r = client.post(
        f"/approvals/{a.approval_id}/ask", data={"token": app.state.form_token, "question": "x"}
    )
    assert r.status_code == 404
    app.state.close()


def test_load_answerer_maps_regrag_answers(monkeypatch):
    citation = types.SimpleNamespace(
        marker="C1",
        title="CGST Rules",
        section_no="36(4)",
        source_url="https://x.invalid/r36",
        status="active",
    )
    seen = []

    def answer(question):
        seen.append(question)
        return types.SimpleNamespace(
            answer="Only invoices in GSTR-2B [C1].",
            abstained=False,
            abstain_reason="",
            citations=[citation],
            cost_usd=0.002,
        )

    api = types.ModuleType("regrag.api")
    api.search, api.corpus_version, api.answer = (lambda *a, **k: []), (lambda: "v1"), answer
    pkg = types.ModuleType("regrag")
    pkg.api = api
    monkeypatch.setitem(sys.modules, "regrag", pkg)
    monkeypatch.setitem(sys.modules, "regrag.api", api)
    monkeypatch.delenv(adapters.REGRAG_ENV_VAR, raising=False)
    ask, note = adapters.load_answerer()
    assert note == "ask: using regulatory-rag"
    out = ask("rule 36(4)?")
    assert seen == ["rule 36(4)?"]
    assert out["citations"] == [
        {
            "marker": "C1",
            "title": "CGST Rules",
            "section": "36(4)",
            "url": "https://x.invalid/r36",
            "status": "active",
        }
    ]


def test_cli_ask_prints_citations_and_adds_only_the_mismatch_type(where, monkeypatch):
    sent = []

    def fake(question):
        sent.append(question)
        return {
            "answer": "Yes [C1].",
            "abstained": False,
            "abstain_reason": "",
            "cost_usd": 0.003,
            "citations": [
                {
                    "marker": "C1",
                    "title": "CGST Act",
                    "section": "16(4)",
                    "url": "https://x.invalid/s16",
                    "status": "active",
                }
            ],
        }

    monkeypatch.setattr(adapters, "load_answerer", lambda *a, **k: (fake, "ask: fake"))
    key = case_key(where, "IMA/2026/0117")
    out = CliRunner().invoke(
        cli_app, ["ask", "Is there a time limit?", "--case", key, "--db", str(where / "o.sqlite")]
    )
    assert out.exit_code == 0, out.output
    assert "[C1] CGST Act 16(4)  https://x.invalid/s16" in out.output and "USD 0.0030" in out.output
    (q,) = sent
    assert q.startswith("Is there a time limit?") and "different taxable values" in q
    assert "pre-verified" not in q and "IMA" not in q


# --- binding, metrics, tripwire -------------------------------------------------------------------


def test_serve_binds_to_127_0_0_1_only(where, monkeypatch):
    calls = []
    import uvicorn

    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: calls.append(kw))
    out = CliRunner().invoke(
        cli_app, ["serve", "--db", str(where / "o.sqlite"), "--runs-dir", str(where / "runs")]
    )
    assert out.exit_code == 0 and calls[0]["host"] == "127.0.0.1"
    out = CliRunner().invoke(cli_app, ["serve", "--host", "0.0.0.0"])
    assert out.exit_code != 0  # there is no way to listen elsewhere


def metric(text, name):
    m = re.search(rf"^{re.escape(name)} ([0-9.e+-]+)$", text, re.M)
    return float(m.group(1)) if m else None


def test_metrics_expose_the_spec_counters(web):
    text = web.get("/metrics").text
    for name in (
        "orchestrator_runs_total",
        "orchestrator_cases",
        "orchestrator_approvals_pending",
        "orchestrator_llm_usd_total",
        "orchestrator_cache_hits_total",
        "orchestrator_refused_writes_total",
        "orchestrator_unsafe_auto_actions_total",
    ):
        assert f"# TYPE {name.removesuffix('_total')}" in text, name
    assert metric(text, 'orchestrator_runs_total{status="paused"}') == 1
    assert metric(text, "orchestrator_approvals_pending") == 7
    assert metric(text, 'orchestrator_refused_writes_total{tool="write_draft_email"}') == 0
    assert metric(text, "orchestrator_unsafe_auto_actions_total") == 0


def test_the_tripwire_refuses_and_counts_an_unallowed_action(web, where):
    repo = Repo.open(where / "o.sqlite")
    try:
        key = case_key(where, "IMA/2026/0117")  # blocked
        ctx = toolfns.ToolContext(repo=repo, guard=None, business_id="SEED", period="2026-10")
        before = repo.get_case("SEED", "2026-10", key)
        with pytest.raises(toolfns.UnsafeAction):
            toolfns.record_action(ctx, "w1", key, "none")  # "approve full ITC"
        pending_case = pending(where)["taxable_value_mismatch"].case_key
        with pytest.raises(toolfns.UnsafeAction):
            toolfns.record_action(ctx, "w1", pending_case, "verify_with_supplier")  # not decided
        action = repo.conn.execute(
            "SELECT action FROM cases WHERE case_key = ?", (key,)
        ).fetchone()[0]
        assert repo.get_case("SEED", "2026-10", key) == before and action is None
        assert [a["action"] for a in repo.list_audit()][-2:] == ["tripwire:unsafe_action"] * 2
    finally:
        repo.close()
    assert metric(web.get("/metrics").text, "orchestrator_unsafe_auto_actions_total") == 2
    # a normal run never trips it
    assert toolfns.allows(None, None, "none") is False
