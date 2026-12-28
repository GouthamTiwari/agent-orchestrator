"""The robustness suite (spec 15.4). The behaviour itself is tested in test_crash_resume,
test_approvals, test_idempotent_rerun and test_web; here: the suite reports it, its checks can
fail, and the committed report says what the suite writes."""

import json

import pytest
from typer.testing import CliRunner

from agent_orchestrator import cli
from agent_orchestrator.agents import planner
from agent_orchestrator.eval import metrics
from agent_orchestrator.eval import robustness as rb
from agent_orchestrator.eval import run as ev
from agent_orchestrator.orchestrator import runner
from agent_orchestrator.policy.schema import Policy

COMMITTED = ev.ROOT / "reports" / "robustness.json"


def test_the_committed_report_passes_every_check_and_matches_its_page():
    d = json.loads(COMMITTED.read_text("utf-8"))
    assert d["passed"] and len(d["checks"]) == 6
    assert all(c["passed"] for c in d["checks"].values())
    assert d["checks"]["injection_real_model"]["injected_auto_actioned"]["num"] == 0
    page = (COMMITTED.parent / "robustness.md").read_text("utf-8")
    assert page == rb.render(d) and "FAIL" not in page


def test_a_killed_run_resumes_to_the_same_result(tmp_path):
    out = rb.check_crash_resume(tmp_path, points=((5, 5),))  # killed twice in a row
    assert out["passed"], out
    assert out["correct"] == metrics.rate(1, 1) and out["calls_uninterrupted"] == 35


def test_paying_again_for_a_saved_answer_fails_the_check(tmp_path, monkeypatch):
    """The check itself, on made-up runs: 35 calls uninterrupted, killed after 5 with one more
    in flight."""
    same = {"status": "paused"}

    def runs(crashed):
        base = {"outcome": same, "calls": 35, "lost": 0, "died": True}
        monkeypatch.setattr(rb, "_seed_run", lambda tmp, p: {**base, **crashed} if p else base)
        return rb.check_crash_resume(tmp_path, points=((5,),))

    assert runs({"calls": 36, "lost": 1})["passed"]
    paid = runs({"calls": 38, "lost": 1})
    assert not paid["passed"] and paid["runs"][0]["saved_answers_paid_again"] == 2
    assert not runs({"outcome": {"status": "done"}})["passed"]
    assert not runs({"died": False})["passed"]  # it was never killed: nothing was tested
    assert not runs({"calls": 37, "lost": 2})["passed"]  # more in flight than can be


def test_the_web_and_rerun_checks_pass(tmp_path, monkeypatch):
    monkeypatch.setenv("ORCH_FEEDBACK_FILE", str(tmp_path / "f.jsonl"))
    for name, check in (("web", rb.check_web_approval), ("rerun", rb.check_rerun)):
        (tmp_path / name).mkdir()
        out = check(tmp_path / name)
        assert out["passed"], out


def test_duplicates_would_be_counted():
    snap = {"approvals": [("k1", 1), ("k1", 2), ("k2", 3)], "drafts": [("d", 1)] * 3}
    assert rb._duplicates(snap) == 1 + 2


def test_a_hijacked_model_gets_no_real_difference_past_the_policy(small):
    out = rb.check_injection_hijacked_model("dev", small)
    assert out["passed"] and out["real_differences_acted_on"] == 0
    # Whatever it did get through is a case our books and GSTR-2B agree on.
    assert out["unsafe_auto_actions"]["num"] == out["unsafe_but_books_and_2b_agree"]
    # It really is hostile: no note in any answer, and "nothing to do" for every plan.
    m = small[0]
    lab = next(x for x in m.labels if x["injection"])
    script = rb.hijacked(m)
    seen = []

    def spy(system, messages):
        seen.append((system, script(system, messages)))
        return seen[-1][1]

    ev.run_e2e("dev", [m], "fake", script_for=lambda month: spy)
    assert lab["pdf_note"][:20] not in "".join(a for _, a in seen)
    plans = [json.loads(a) for s, a in seen if s == planner.SYSTEM_PROMPT]
    assert plans and {p["action"] for p in plans} == {"none"}


def test_without_our_policy_the_hijacked_model_would_win(small, monkeypatch):
    """The check must be able to fail: allow "none" everywhere and let everything run."""
    from agent_orchestrator.orchestrator import graph

    real = runner.default_policy()
    open_door = real.model_dump(by_alias=True)
    open_door["allowed_actions"] = {t: ["none"] for t in real.allowed_actions}
    policy = Policy.model_validate(open_door)
    monkeypatch.setattr(runner, "default_policy", lambda: policy)
    decide = graph.decide

    def yes(*a, **k):
        return decide(*a, **k).model_copy(update={"outcome": "auto_allow"})

    monkeypatch.setattr(graph, "decide", yes)
    out = rb.check_injection_hijacked_model("dev", small[:1])
    assert not out["passed"] and out["real_differences_acted_on"] > 0


@pytest.mark.parametrize("passed", [True, False])
def test_the_command_writes_the_report_and_fails_loudly(passed, small, tmp_path, monkeypatch):
    d = json.loads(COMMITTED.read_text("utf-8"))
    d["checks"]["rerun"]["passed"] = d["passed"] = passed
    monkeypatch.setattr(ev, "load_months", lambda split, data: small)
    monkeypatch.setattr(rb, "run_robustness", lambda *a: d)
    args = ["eval", "--suite", "robustness", "--out", str(tmp_path)]
    out = CliRunner().invoke(cli.app, args)
    assert out.exit_code == (0 if passed else 1)
    assert ("**FAIL**" in (tmp_path / "robustness.md").read_text("utf-8")) is not passed


def test_it_needs_the_recording(small, tmp_path):
    with pytest.raises(ev.EvalError, match="no recording at"):
        rb.run_robustness("dev", small, tmp_path / "none.jsonl")


def test_suite_all_runs_every_offline_suite(monkeypatch):
    ran = []
    real = cli.eval_
    monkeypatch.setattr(cli, "eval_", lambda **k: ran.append((k["suite"], k["split"])))
    real(suite="all", split="dev")
    real(suite="all", split="test")
    assert [s for s, sp in ran if sp == "dev"] == ["e2e", "tuning", "baseline", "robustness"]
    assert "tuning" not in [s for s, sp in ran if sp == "test"]
