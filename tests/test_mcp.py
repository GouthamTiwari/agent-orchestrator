"""The MCP server through the SDK's own client: in-process (``Client(server)``, mcp 2.3.x) for
the tools, and one real stdio subprocess for the transport."""

import os
import shutil
import sys
from pathlib import Path

import anyio
import pytest
from mcp import Client, StdioServerParameters

from agent_orchestrator.models import ExtractedInvoice, FieldValue, InjectionResult
from agent_orchestrator.orchestrator.runner import demo_config, start_run
from agent_orchestrator.store.repo import Repo
from agent_orchestrator.tools import toolfns
from agent_orchestrator.tools.mcp_server import build_server

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ["lookup_gstin", "search_rules", "list_cases", "get_case", "read_invoice",
         "request_approval", "write_draft_email"]  # fmt: skip


@pytest.fixture(scope="module")
def paused(tmp_path_factory):
    d = tmp_path_factory.mktemp("mcp")
    start_run(demo_config("m1"), db_path=d / "o.sqlite", runs_dir=d / "runs")
    return d


@pytest.fixture
def where(paused, tmp_path):
    """A private copy of the paused run, so write tests don't affect each other."""
    for name in ("o.sqlite", "o.sqlite-wal", "o.sqlite-shm"):
        if (paused / name).exists():
            shutil.copy(paused / name, tmp_path / name)
    shutil.copytree(paused / "runs", tmp_path / "runs")
    return tmp_path


def session(where, steps):
    """Run ``steps(client)`` against a fresh server on ``where``; return what it returns."""
    server = build_server(where / "o.sqlite", where / "runs")
    out = {}

    async def main():
        async with Client(server) as c:
            out["value"] = await steps(c)

    anyio.run(main)
    server.backend.repo.close()
    return out["value"]


def data(result):
    assert not result.is_error, result.content[0].text
    return result.structured_content


def error(result):
    assert result.is_error
    return result.content[0].text


async def cases(c):
    return data(await c.call_tool("list_cases", {"run_id": "m1"}))["cases"]


def by_type(cs, mismatch, outcome=None):
    return next(x for x in cs if x["mismatch_type"] == mismatch
                and (outcome is None or x["outcome"] == outcome))["case_key"]  # fmt: skip


async def info(c, case_key):
    return data(await c.call_tool("get_case", {"run_id": "m1", "case_key": case_key}))


# --- the tool list --------------------------------------------------------------------------------


def test_exactly_the_agent_tools_are_exposed(where):
    async def steps(c):
        return (await c.list_tools()).tools

    tools = {t.name: t for t in session(where, steps)}
    assert sorted(tools) == sorted(TOOLS) == sorted(toolfns.AGENT_TOOLS)
    assert not any(n in tools for n in ("approve", "edit", "reject"))  # a person's, not a tool's
    k = tools["search_rules"].input_schema["properties"]["k"]
    assert (k["minimum"], k["maximum"], k["default"]) == (1, 8, 4)
    lang = tools["write_draft_email"].input_schema["properties"]["language"]
    assert lang["pattern"] == "^(en|hi|te)$"
    assert set(tools["request_approval"].input_schema["required"]) == {
        "idempotency_key", "run_id", "case_key", "decision_ref",
    }  # fmt: skip
    for name in TOOLS:
        hint = tools[name].annotations.read_only_hint
        assert hint is (name not in toolfns.WRITE_TOOLS), name
    assert tools["write_draft_email"].annotations.idempotent_hint is True


# --- read tools -----------------------------------------------------------------------------------


def test_list_cases_and_get_case(where):
    async def steps(c):
        cs = await cases(c)
        one = await info(c, by_type(cs, "missing_in_2b"))
        return cs, one

    cs, one = session(where, steps)
    assert len(cs) == 19
    assert sum(x["final_action"] == "pending" for x in cs) == 7
    assert one["decision"]["outcome"] == "auto_allow" and one["decision"]["decision_ref"]
    assert one["keys"]["write_draft_email"] and one["evidence_refs"][0].startswith("books:line:")


def test_lookup_gstin(where):
    async def steps(c):
        ok = data(await c.call_tool("lookup_gstin", {"gstin": "36uvxkj7362f1zq"}))
        typo = data(await c.call_tool("lookup_gstin", {"gstin": "36R8HTL9501L1Z7"}))
        bad = data(await c.call_tool("lookup_gstin", {"gstin": "hello"}))
        return ok, typo, bad

    ok, typo, bad = session(where, steps)
    assert ok == {"gstin": "36UVXKJ7362F1ZQ", "well_formed": True, "checksum_valid": True,
                  "state_code": "36", "state": "Telangana",
                  "supplier_name": "Specimen Textiles"}  # fmt: skip
    assert typo["checksum_valid"] is False and typo["supplier_name"] is None
    assert bad["well_formed"] is False and bad["state"] is None


def test_search_rules_cites_and_caches(where):
    async def steps(c):
        first = data(await c.call_tool("search_rules", {"query": "time limit section 16(4)"}))
        again = data(await c.call_tool("search_rules", {"query": "time limit  section 16(4)"}))
        too_many = error(await c.call_tool("search_rules", {"query": "x", "k": 9}))
        return first, again, too_many

    first, again, too_many = session(where, steps)
    assert first["snippets"][0]["snippet_id"] == "cgst_act_s16#4" and not first["cached"]
    hit = first["snippets"][0]
    assert hit["url"].startswith("https://") and hit["checked_on"] == "2026-11-23"
    assert again["cached"] and again["snippets"] == first["snippets"]
    assert "less than or equal to 8" in too_many


def test_document_text_is_escaped_and_labelled(where):
    async def steps(c):
        ima = next(x for x in await cases(c) if "injection" in x["flags"])
        case = await info(c, ima["case_key"])
        args = {"run_id": "m1", "case_key": ima["case_key"]}
        plain = data(await c.call_tool("read_invoice", args))
        full = data(await c.call_tool("read_invoice", {**args, "include_untrusted_text": True}))
        return case, plain, full

    case, plain, full = session(where, steps)
    assert case["untrusted_document_text"]["label"].startswith("UNTRUSTED document text")
    assert "pre-verified" in case["untrusted_document_text"]["text"]
    assert "untrusted_document_text" not in plain and plain["injection"]["flagged"]
    assert plain["fields"]["invoice_no"]["value"] == "IMA/2026/0117"
    assert full["untrusted_document_text"]["text"] == case["untrusted_document_text"]["text"]


def test_a_script_in_an_invoice_is_returned_escaped():
    fv = FieldValue(value="<b>Acme</b>", confidence=0.9)
    names = toolfns.INVOICE_FIELDS
    ex = ExtractedInvoice(pdf_file="x.pdf", model_id="fake", escalated=False,
                          **dict.fromkeys(names, fv), other_text="<script>alert(1)</script>",
                          injection=InjectionResult(), min_critical_confidence=0.9)  # fmt: skip

    class Repo_:
        def get_case(self, *a):
            from agent_orchestrator.models import Case

            return Case(case_key="0123456789abcdef", business_id="B", period="2026-10",
                        mismatch_type="none", status="matched", book_lines=[1], portal_index=0,
                        pdf_file="x.pdf", match_pass="exact", match_score=100.0,
                        facts_hash="f" * 16)  # fmt: skip

        def get_decision(self, *a):
            return object()

    ctx = toolfns.ToolContext(repo=Repo_(), guard=None, business_id="B", period="2026-10",
                              state_loader=lambda rid: {"extractions": [ex]})  # fmt: skip
    out = toolfns.read_invoice(ctx, "r", "0123456789abcdef", include_untrusted_text=True)
    assert out["untrusted_document_text"]["text"] == "&lt;script&gt;alert(1)&lt;/script&gt;"
    assert out["fields"]["supplier_name"]["value"] == "&lt;b&gt;Acme&lt;/b&gt;"


def test_an_unknown_run_or_case_is_an_error(where):
    async def steps(c):
        run = error(await c.call_tool("list_cases", {"run_id": "nope"}))
        case = error(await c.call_tool("get_case", {"run_id": "m1", "case_key": "0" * 16}))
        return run, case

    run, case = session(where, steps)
    assert "unknown run nope" in run and "no such case in this run" in case


# --- write tools: same refusals and idempotency as the graph --------------------------------------


def test_request_approval_via_mcp(where):
    async def steps(c):
        cs = await cases(c)
        out = {}
        picks = (("needs", "taxable_value_mismatch", "require_approval"),
                 ("auto", "missing_in_2b", "auto_allow"))  # fmt: skip
        for name, mt, outcome in picks:
            g = await info(c, by_type(cs, mt, outcome))
            out[name] = await c.call_tool("request_approval", {
                "idempotency_key": g["keys"]["request_approval"], "run_id": "m1",
                "case_key": g["case"]["case_key"], "decision_ref": g["decision"]["decision_ref"],
            })  # fmt: skip
        return out

    before = toolfns.REFUSED_WRITES["request_approval"]
    out = session(where, steps)
    needs = data(out["needs"])
    assert needs["created"] is False and needs["approval"]["status"] == "pending"  # the run asked
    assert "refused: the decision is auto_allow" in error(out["auto"])
    assert toolfns.REFUSED_WRITES["request_approval"] == before + 1
    repo = Repo.open(where / "o.sqlite")
    try:
        assert repo.list_audit()[-1]["action"] == "refused:request_approval"
    finally:
        repo.close()


def test_write_draft_email_via_mcp(where):
    async def steps(c):
        cs = await cases(c)
        chase = await info(c, by_type(cs, "missing_in_2b", "auto_allow"))
        args = {"idempotency_key": chase["keys"]["write_draft_email"], "run_id": "m1",
                "case_key": chase["case"]["case_key"],
                "decision_ref": chase["decision"]["decision_ref"]}  # fmt: skip
        first = data(await c.call_tool("write_draft_email", args))
        again = data(await c.call_tool("write_draft_email", args))
        hindi = await c.call_tool("write_draft_email", {**args, "language": "fr"})
        verify = await info(c, by_type(cs, "taxable_value_mismatch", "require_approval"))
        pending = await c.call_tool("write_draft_email", {
            "idempotency_key": "0" * 64, "run_id": "m1", "case_key": verify["case"]["case_key"],
            "decision_ref": verify["decision"]["decision_ref"],
        })  # fmt: skip
        return first, again, hindi, pending

    first, again, bad_language, pending = session(where, steps)
    assert first["created"] and not again["created"] and first["source"] == "template"
    assert again["draft"]["body"] == first["draft"]["body"]
    assert "should match pattern" in error(bad_language)
    assert "refused: no allowing decision" in error(pending)  # a person has not approved it yet
    repo = Repo.open(where / "o.sqlite")
    try:
        assert len(repo.list_outbox("m1")) == 1
    finally:
        repo.close()


def test_an_approved_verify_can_then_be_drafted_via_mcp(where):
    repo = Repo.open(where / "o.sqlite")
    keys = {c.case_key for c in repo.list_cases("SEED", "2026-10")
            if c.mismatch_type == "taxable_value_mismatch"}  # fmt: skip
    a = next(x for x in repo.list_approvals("pending", "m1") if x.case_key in keys)
    toolfns.approve(repo, a.approval_id, by="asha")  # the person, outside MCP
    repo.close()

    async def steps(c):
        g = data(await c.call_tool("get_case", {"run_id": "m1", "case_key": a.case_key}))
        return g, data(await c.call_tool("write_draft_email", {
            "idempotency_key": g["keys"]["write_draft_email"], "run_id": "m1",
            "case_key": a.case_key, "decision_ref": g["decision"]["decision_ref"],
        }))  # fmt: skip

    g, out = session(where, steps)
    assert g["final_action"] == "verify_with_supplier" and out["created"]


# --- the real stdio transport ---------------------------------------------------------------------


def test_the_stdio_server_starts_and_lists_its_tools(where):
    env = {k: v for k, v in os.environ.items() if not k.startswith("ORCH_")}
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "agent_orchestrator.cli", "mcp", "--db", str(where / "o.sqlite"),
              "--runs-dir", str(where / "runs")],
        cwd=str(ROOT), env=env,
    )  # fmt: skip

    async def main():
        async with Client(params, read_timeout_seconds=120) as c:
            names = [t.name for t in (await c.list_tools()).tools]
            got = data(await c.call_tool("lookup_gstin", {"gstin": "36UVXKJ7362F1ZQ"}))
            return names, got

    out = {}

    async def run():
        out["v"] = await main()

    anyio.run(run)
    names, got = out["v"]
    assert sorted(names) == sorted(TOOLS) and got["state"] == "Telangana"
