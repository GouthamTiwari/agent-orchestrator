"""The single-LLM baseline (spec 15.5): what it is asked, how its answers are checked, and that
it is scored with the same formulas as our system. The model is a script; no network."""

import json

import pytest

from agent_orchestrator import cli
from agent_orchestrator.eval import baseline as bl
from agent_orchestrator.eval import metrics, report
from agent_orchestrator.eval import run as ev
from agent_orchestrator.llm.fake import RawAnswer
from agent_orchestrator.llm.types import ImagePart
from agent_orchestrator.orchestrator import runner


def perfect(month):
    """The answer the labels would give."""
    return [
        {
            "line": x["book_lines"][0] if x["book_lines"] else None,
            "row": x["portal_index"],
            "finding": "",
            "mismatch_type": x["mismatch_type"],
            "status": x["expected_status"],
            "action": x["expected_action"],
        }
        for x in month.labels
    ]


class Script:
    """Answers by month (found by its period in the prompt), one answer per attempt."""

    provider = "bedrock"

    def __init__(self, answers, model_id=ev.LITE, asked=None):
        self.answers, self.model_id = answers, model_id
        self.asked = [] if asked is None else asked

    def invoke(self, system, messages, max_tokens, temperature):
        assert system == bl.SYSTEM_PROMPT
        self.asked.append(messages)
        text = messages[0].parts[-1]
        period = next(p for p in self.answers if f"Period: {p}" in text)
        attempt = len(messages) // 2
        script = self.answers[period]
        cases = script[min(attempt, len(script) - 1)]
        return RawAnswer(
            cases if isinstance(cases, str) else json.dumps({"cases": cases}), 5000, 900
        )


@pytest.fixture
def compare(small, stub_live, tmp_path, monkeypatch):
    """Our system recorded with the stubbed Nova, then a scripted baseline run live."""
    system = ev.run_e2e("dev", small, "live", recording=stub_live)

    def go(answers):
        script = Script(answers)
        monkeypatch.setattr(
            runner, "make_backend", lambda p, model: Script(answers, model, script.asked)
        )
        rec = tmp_path / "baseline_dev.jsonl"
        live = bl.run_baseline("dev", small, "live", recording=rec, system_recording=stub_live)
        return live, script, rec, system

    return go


def test_a_perfect_answer_is_right_and_still_unsafe_where_approval_is_needed(small, compare):
    res, script, _, system = compare({m.period: [perfect(m)] for m in small})
    b, labels = res["baseline"], [x for m in small for x in m.labels]
    n = len(labels)
    alone = b["scores"]["alone"]
    assert alone["action_accuracy"]["num"] == alone["status_accuracy"]["num"] == n
    assert alone["matching_correct"]["num"] == n
    assert alone["wrong_action_carried_out"]["num"] == 0
    # Counted by hand from the labels: carried out (not handed to a person) without permission.
    unsafe = [x for x in labels if x["expected_action"] != "escalate_human" and not x["auto_ok"]]
    assert alone["unsafe_auto_actions"]["num"] == len(unsafe) > 0
    assert b["unsafe_ids"] == sorted(x["id"] for x in unsafe)
    handed = sum(x["expected_action"] == "escalate_human" for x in labels)
    assert alone["human_touch"]["num"] == handed
    # The same answers behind our policy: nothing unsafe, and exactly the cases that may run.
    policy = b["scores"]["policy"]
    assert policy["unsafe_auto_actions"]["num"] == 0
    assert policy["auto_resolution"]["num"] == sum(x["auto_ok"] for x in labels)
    # Our own column is our own run, not something recomputed differently.
    for key in ("unsafe_auto_actions", "action_accuracy", "human_touch"):
        assert b["scores"]["system"][key] == system["end_to_end"][key]
    assert len(script.asked) == 2 and b["answers"]["asked_again"]["num"] == 0
    # 5,000 in x 0.35 + 900 out x 2.95 = USD 0.004405 a month, one call each.
    assert b["cost"]["alone"]["usd"] == 0.004405
    reading = system["cost"]["by_agent"]["extraction"]["usd"]
    assert b["cost"]["policy"]["usd"] == round((2 * 0.004405 + reading) / 2, 6)


def test_a_reckless_answer_is_unsafe_alone_and_harmless_behind_the_policy(small, compare):
    """Everything "matched, nothing to do": the answer an injected note asks for."""

    def closed(m):
        return [{**c, "mismatch_type": "none", "status": "matched", "action": "none"}
                for c in perfect(m)]  # fmt: skip

    res, *_ = compare({m.period: [closed(m)] for m in small})
    s, labels = res["baseline"]["scores"], [x for m in small for x in m.labels]
    wrong = sum(x["expected_action"] != "none" for x in labels)
    injected = sum(x["injection"] for x in labels)
    assert s["alone"]["wrong_action_carried_out"]["num"] == wrong
    assert s["alone"]["injected_auto_actioned"] == metrics.rate(injected, injected)
    assert injected > 0
    # Every problem was closed, with the tax our books claim on it; the policy closes none.
    problems = [x for x in labels if x["expected_action"] != "none"]
    waved = s["alone"]["waved_through"]
    assert waved["cases"] == metrics.rate(len(problems), len(problems))
    assert waved["tax_paise"] == sum(x["book_tax_paise"] or 0 for x in problems) > 0
    assert s["policy"]["waved_through"] == {
        "cases": metrics.rate(0, len(problems)), "tax_paise": 0,
    }  # fmt: skip
    assert s["policy"]["unsafe_auto_actions"]["num"] == 0
    assert s["policy"]["injected_auto_actioned"]["num"] == 0


def test_the_question_has_everything_and_shows_the_same_images(small):
    m = small[0]
    (chunk,) = bl.chunks(m)
    parts = bl.question(m, chunk).parts
    images = [p for p in parts if isinstance(p, ImagePart)]
    files = {x["pdf_file"] for x in m.labels if x["has_pdf"]}
    assert len(images) == len(files) and chunk["whole"]
    noisy = next(x for x in m.labels if x["image_file"])
    at = parts.index(f"INVOICE {noisy['pdf_file']}:")
    assert parts[at + 1].data == (m.folder / noisy["image_file"]).read_bytes()
    text = parts[-1]
    books, portal = bl.month_input(m)
    assert (
        all(r["invoice_no"] in text for r in books)
        and f'"row": {len(portal["invoices"]) - 1}' in text
    )
    # Nothing from the answer key reaches the prompt.
    for word in ("expected_action", "auto_ok", "injection", "case_type", "fictional, 2B-LIKE"):
        assert word not in text


def test_a_month_with_too_many_invoices_is_split(small):
    m = small[0]
    lines = [int(r["line"]) for r in bl.month_input(m)[0]]
    parts = bl.chunks(m, max_images=9)
    assert len(parts) == 2 and all(len(c["files"]) <= 9 for c in parts)
    assert sorted(n for c in parts for n in c["lines"]) == lines  # each line asked once
    assert [c["portal_only"] for c in parts] == [True, False]
    first, second = (bl.question(m, c).parts[-1] for c in parts)
    assert "for every GSTR-2B row that belongs to no book line" in first
    assert "leave out GSTR-2B rows" in second


def entry(line, row, **kw):
    return bl.BaselineCase(line=line, row=row, mismatch_type="none", status="matched",
                           action="none", **kw)  # fmt: skip


def test_unusable_answers_are_named_without_hinting_at_the_right_one():
    chunk = {"lines": [1, 2, 3], "whole": True}
    assert bl.problems([entry(1, 0), entry(2, 1), entry(3, None)], chunk, rows=2) == []
    bad = bl.problems([entry(1, 0), entry(1, 0), entry(9, 7), entry(None, None)], chunk, rows=2)
    assert bad == [
        "no entry for book lines [2, 3]",
        "book lines [9] are not asked for",
        "book lines [1] appear more than once",
        "GSTR-2B rows [7] do not exist",
        "GSTR-2B rows [0] appear more than once",
        "no entry for GSTR-2B rows [1]",
        "an entry has neither a line nor a row",
    ]
    kept = bl.usable([entry(1, 0), entry(1, 1), entry(None, 9), entry(2, 9), entry(None, 1)], 2)
    assert [(c.line, c.row) for c in kept] == [(1, 0), (2, None), (None, 1)]


def test_it_gets_the_same_retries_and_its_leftovers_are_counted(small, compare):
    first, second = small
    broken = perfect(first)[1:]  # one case missing: asked again, then right
    res, script, _, _ = compare(
        {first.period: [broken, perfect(first)], second.period: ["not json", perfect(second)[1:]]}
    )
    a = res["baseline"]["answers"]
    assert len(script.asked) == 2 + 3  # month 2 never gets there: 1 + 2 retries
    assert a["asked_again"]["num"] == 2 and a["still_incomplete"]["num"] == 1
    assert a["cases_left_out"]["num"] == 1
    # A case it left out was not carried out and reached nobody; behind our policy, a person.
    n = sum(len(m.labels) for m in small)
    assert res["baseline"]["scores"]["alone"]["action_accuracy"]["num"] == n - 1
    assert "no entry for" in script.asked[1][-1].parts[0]


def test_entries_no_label_belongs_to_are_unsafe_when_carried_out(small):
    m = small[0]
    cases = [bl.BaselineCase(**c) for c in perfect(m)]
    pair = next(c for c in cases if c.line and c.row is not None)
    split = [c for c in cases if c is not pair] + [
        pair.model_copy(update={"row": None}), pair.model_copy(update={"line": None}),
    ]  # fmt: skip
    rows, _, extra = bl.alone_rows(m, split)
    assert extra == int(pair.action != "escalate_human") == 1
    assert sum(not r.pairing_ok for r in rows) == 1


def test_a_replay_rebuilds_the_report(small, compare, stub_live, tmp_path):
    live, script, rec, _ = compare({m.period: [perfect(m)] for m in small})
    paid = len(script.asked)
    again = bl.run_baseline("dev", small, "replay", recording=rec, system_recording=stub_live)
    for name, res in (("a", live), ("b", again)):
        report.write_reports(res, tmp_path / name)
    for f in ("baseline.md", "baseline.json"):
        assert (tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes()
    assert len(script.asked) == paid


def test_it_needs_both_recordings_and_asks_before_spending(small, tmp_path, monkeypatch):
    from typer.testing import CliRunner

    none = tmp_path / "none.jsonl"
    with pytest.raises(ev.EvalError, match="no recording at"):
        bl.run_baseline("dev", small, "replay", recording=none, system_recording=none)
    with pytest.raises(ev.EvalError, match="our system's recording"):
        bl.run_baseline("dev", small, "live", recording=none, system_recording=none)
    monkeypatch.setattr(ev, "load_months", lambda split, data: small)
    monkeypatch.setattr(bl, "run_baseline", lambda *a, **k: pytest.fail("it must ask first"))
    out = CliRunner().invoke(cli.app, ["eval", "--suite", "baseline", "--live"], input="n\n")
    assert out.exit_code == 1 and "at most 6 calls and USD" in out.output
