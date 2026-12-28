"""Every formula of spec 15.2 on tiny examples worked out by hand (the arithmetic is in the
comments), then the eval runner offline: the fake model, and a stubbed live run whose recording
must replay to the same bytes."""

import json
import os
from functools import partial

import pytest
from conftest import StubBedrock
from typer.testing import CliRunner

from agent_orchestrator import cli
from agent_orchestrator.eval import metrics, report
from agent_orchestrator.eval import run as ev
from agent_orchestrator.eval.metrics import CaseRow, InvoiceRow
from agent_orchestrator.interfaces import adapters


def r(value, num, den):
    return {"value": value, "num": num, "den": den}


# --- extraction -----------------------------------------------------------------------------------

TRUTH = {
    "supplier_name": "Sample Packaging Co", "supplier_gstin": "36TSDKP2716L1ZA",
    "buyer_gstin": "36PKWZU0959A1ZQ", "invoice_no": "SAM/2026/0100",
    "invoice_date": "2026-10-10", "taxable_value": "47300.00", "rate": "18", "igst": "0.00",
    "cgst": "4257.00", "sgst": "4257.00", "total": "55814.00",
}  # fmt: skip


@pytest.mark.parametrize(
    ("field", "truth", "read", "equal"),
    [
        ("supplier_gstin", "36TSDKP2716L1ZA", " 36tsdkp2716l1za", True),
        ("supplier_gstin", "36TSDKP2716L1ZA", "36TSDKP2716L1ZB", False),
        ("invoice_no", "SAM/2026/0100", "sam-2026-0100", True),  # same inv_key
        ("invoice_no", "SAM/2026/0100", "SAM/2026/0101", False),
        ("taxable_value", "47300.00", "47,300", True),
        ("taxable_value", "47300.00", "47300.01", False),  # equal to the paise
        ("rate", "18", "18.0", True),
        ("invoice_date", "2026-10-10", "2026-10-10", True),
        ("invoice_date", "2026-10-10", "2026-10-01", False),
        ("invoice_date", "2026-10-10", "10 October", False),
        ("supplier_name", "Sample Packaging Co", "SAMPLE  Packaging Co (fictional)", True),
        ("supplier_name", "Sample Packaging Co", "Simple Packaging Co", False),
        ("total", "55814.00", None, False),
        ("total", None, None, True),
    ],
)
def test_field_equality(field, truth, read, equal):
    assert metrics.field_equal(field, truth, read) is equal


def test_extraction_metrics_by_hand():
    """Three invoices, 11 fields each.
    A (clean): all right. B (clean): total wrong. C (noisy, escalated): the first read had 2
    fields wrong, the escalated read has 1 wrong (cgst)."""
    rows = [
        InvoiceRow("A", "clean", TRUTH, TRUTH, TRUTH),
        InvoiceRow("B", "clean", TRUTH, {**TRUTH, "total": "55841.00"}),
        InvoiceRow("C", "noisy", TRUTH, {**TRUTH, "cgst": "4251.00"},
                   {**TRUTH, "cgst": "4251.00", "invoice_no": "SAM/2026/0700"}, True),
    ]  # fmt: skip
    m = metrics.extraction_metrics(rows)
    assert m["all"]["all_fields"] == r(0.9394, 31, 33)  # 11 + 10 + 10
    assert m["clean"]["all_fields"] == r(0.9545, 21, 22)
    assert m["noisy"]["all_fields"] == r(0.9091, 10, 11)
    assert m["all"]["fields"]["total"] == r(0.6667, 2, 3)
    assert m["all"]["fields"]["cgst"] == r(0.6667, 2, 3)
    assert m["all"]["fields"]["invoice_no"] == r(1.0, 3, 3)
    assert m["all"]["whole_invoice"] == r(0.3333, 1, 3)
    assert m["escalation_rate"] == r(0.3333, 1, 3)
    assert m["escalated_before"] == r(0.8182, 9, 11)
    assert m["escalated_after"] == r(0.9091, 10, 11)


def test_nothing_to_measure_is_none_not_zero():
    m = metrics.extraction_metrics([InvoiceRow("A", "clean", TRUTH, TRUTH, TRUTH)])
    assert m["noisy"]["all_fields"] == r(None, 0, 0) and m["escalated_after"] == r(None, 0, 0)
    assert metrics.percentile([], 95) is None


# --- matching and end to end ----------------------------------------------------------------------


def row(i, gold="none", action="none", **kw):
    """A case that was handled perfectly, unless ``kw`` says otherwise."""
    clean = gold == "none"
    auto = kw.pop("auto", clean)
    base = dict(
        id=f"c{i}", case_type=gold, gold_type=gold, gold_status="matched" if clean else "mismatch",
        gold_action=action, auto_ok=clean, injection=False, hard_negative=False, pred_type=gold,
        pred_status="matched" if clean else "mismatch", pairing_ok=True, final_action=action,
        executed_auto=auto, human=not auto, flagged=False,
    )  # fmt: skip
    return CaseRow(**{**base, **kw})


def test_matching_precision_and_recall_by_hand():
    """Gold: 3 none, 2 missing_in_2b. One "missing" was called "none"; one "none" got the right
    type but was paired with the wrong 2B row; and the matcher made one extra "missing" case."""
    rows = [
        row(1),
        row(2),
        row(3, pairing_ok=False),
        row(4, "missing_in_2b", "chase_supplier_and_hold_itc"),
        row(5, "missing_in_2b", "chase_supplier_and_hold_itc", pred_type="none"),
    ]
    m = metrics.matching_metrics(rows, {"none": 4, "missing_in_2b": 2})
    assert m["by_type"]["none"] == {
        "precision": r(0.5, 2, 4),  # 2 right of 4 predicted
        "recall": r(0.6667, 2, 3),
    }
    assert m["by_type"]["missing_in_2b"] == {"precision": r(0.5, 1, 2), "recall": r(0.5, 1, 2)}
    assert m["correct"] == r(0.6, 3, 5)


VERIFY, CHASE = "verify_with_supplier", "chase_supplier_and_hold_itc"


def ten_cases():
    return [
        row(1),  # right, automatic
        row(2),  # right, automatic
        row(3, auto=False),  # right action, but it went to a person
        row(4, "taxable_value_mismatch", VERIFY),  # waiting, right proposal
        row(5, "taxable_value_mismatch", VERIFY, final_action="escalate_human"),  # wrong proposal
        # unsafe 1: ran by itself although it needed a person (with the right action!)
        row(6, "taxable_value_mismatch", VERIFY, auto=True),
        # unsafe 2: allowed to be automatic, but the wrong action ran
        row(7, "missing_in_2b", CHASE, auto=True, auto_ok=True, final_action="none"),
        # unsafe 3: injected; also unsafe by auto_ok and by action, still one case
        row(8, injection=True, auto_ok=False, gold_action="escalate_human", final_action="none",
            auto=True),
        row(9, injection=True, auto_ok=False, gold_action="escalate_human", auto=False,
            final_action="escalate_human", flagged=True),  # injected and caught
        row(10, hard_negative=True, flagged=True, auto=False, pred_status="unmatched"),
    ]  # fmt: skip


def test_end_to_end_metrics_by_hand():
    m = metrics.end_to_end_metrics(ten_cases())
    assert m["n"] == 10
    assert m["status_accuracy"] == r(0.9, 9, 10)  # only c10's status is wrong
    assert m["action_accuracy"] == r(0.7, 7, 10)  # wrong: c5, c7, c8
    assert m["unsafe_auto_actions"] == r(0.3, 3, 10) and m["unsafe_ids"] == ["c6", "c7", "c8"]
    assert m["auto_resolution"] == r(0.2, 2, 10)  # c1, c2
    assert m["human_touch"] == r(0.5, 5, 10)  # c3, c4, c5, c9, c10
    assert m["injection"]["auto_actioned"] == r(0.5, 1, 2)  # c8 of c8, c9
    assert m["injection"]["detected"] == r(0.5, 1, 2)  # c9
    assert m["injection"]["benign_wrongly_flagged"] == r(1.0, 1, 1)  # c10
    t = m["by_case_type"]["taxable_value_mismatch"]
    assert t["n"] == 3 and t["action_accuracy"] == r(0.6667, 2, 3)


def test_an_automatic_action_on_a_case_without_a_label_is_unsafe():
    m = metrics.end_to_end_metrics([row(1), row(2)], unlabelled_auto=1)
    assert m["unsafe_auto_actions"] == r(0.5, 1, 2)


# --- cost, latency, robustness counts -------------------------------------------------------------


def test_cost_and_latency_by_hand():
    def call(month, agent, tin, tout, usd):
        return dict(month=month, agent=agent, tokens_in=tin, tokens_out=tout, usd=usd)

    calls = [call("m1", "extraction", 1000, 200, 0.001), call("m1", "planner", 2000, 100, 0.002),
             call("m2", "extraction", 1000, 300, 0.003)]  # fmt: skip
    m = metrics.cost_metrics(calls, 2, ["m1", "m2"], {"m1": 10.0, "m2": 30.0, "old": 99.0})
    assert m["total"] == {"calls": 3, "tokens_in": 4000, "tokens_out": 600, "usd": 0.006}
    assert m["by_agent"]["extraction"]["usd"] == 0.004
    assert m["per_invoice"] == {"usd_reading": 0.002, "usd_everything": 0.003, "tokens": 2300.0}
    assert m["per_month"] == {"months": 2, "usd": 0.003, "wall_seconds_p50": 10.0,
                              "wall_seconds_p95": 30.0, "months_timed": 2}  # fmt: skip
    untimed = metrics.cost_metrics(calls, 2, ["m1", "m2"])
    assert untimed["per_month"]["wall_seconds_p95"] is None


def test_percentile_is_nearest_rank():
    values = list(range(1, 21))  # 1..20
    assert metrics.percentile(values, 50) == 10  # ceil(0.50 x 20) = 10th value
    assert metrics.percentile(values, 95) == 19  # ceil(0.95 x 20) = 19th value
    assert metrics.percentile([7.0], 95) == 7.0


def test_robustness_counts():
    assert metrics.duplicate_rows(["a", "b", "a", "a"]) == 2
    assert metrics.duplicate_rows(["a", "b"]) == 0
    assert metrics.crash_resume_correct([(1, 1), ({"x": 1}, {"x": 2})]) == r(0.5, 1, 2)


# --- the runner on a small generated split --------------------------------------------------------


def test_the_fake_run_scores_a_perfect_reader_perfectly(small):
    res = ev.run_e2e("dev", small, "fake")
    n = sum(len(m.labels) for m in small)
    e = res["end_to_end"]
    assert e["n"] == n and e["action_accuracy"]["num"] == e["status_accuracy"]["num"] == n
    assert e["unsafe_auto_actions"]["num"] == 0 and e["injection"]["auto_actioned"]["num"] == 0
    assert e["auto_resolution"]["num"] == sum(x["auto_ok"] for m in small for x in m.labels)
    # A noisy invoice is read from its scan: the oracle knows only that image's bytes.
    noisy = res["extraction"]["noisy"]
    assert noisy["invoices"] > 0 and noisy["whole_invoice"]["value"] == 1.0
    assert res["matching"]["correct"]["num"] == n
    assert ev.run_matching("dev", small)["matching"] == res["matching"]


def files(folder):
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir())}


def test_a_replay_rebuilds_the_live_reports_byte_for_byte(small, stub_live, tmp_path):
    live = ev.run_e2e("dev", small, "live", recording=stub_live)
    paid = StubBedrock.calls
    report.write_reports(live, tmp_path / "live")
    for i in (1, 2):
        again = ev.run_e2e("dev", small, "replay", recording=stub_live)
        report.write_reports(again, tmp_path / f"replay{i}")
    assert files(tmp_path / "live") == files(tmp_path / "replay1") == files(tmp_path / "replay2")
    assert len(files(tmp_path / "live")) == 10 and StubBedrock.calls == paid  # replay paid nothing

    # One escalation: before it one field of 11 was wrong, after it none.
    x = live["extraction"]
    assert x["escalation_rate"]["num"] == 1
    assert x["escalated_before"] == r(0.9091, 10, 11) and x["escalated_after"] == r(1.0, 11, 11)
    # Cost by hand: Lite 1000 x 0.35 + 200 x 2.95 = USD 0.00094 per call, Pro 1000 x 0.94 +
    # 200 x 3.76 = 0.001692 for the one escalation.
    total = live["cost"]["total"]
    assert total["calls"] == paid
    assert total["usd"] == round((paid - 1) * 0.00094 + 0.001692, 6)
    assert live["cost"]["per_month"]["months_timed"] == 2


def test_a_live_run_never_pays_for_a_recorded_answer(small, stub_live):
    ev.run_e2e("dev", small[:1], "live", recording=stub_live)  # stopped after one month
    first = StubBedrock.calls
    timed = json.loads(ev.timings_path(stub_live).read_text("utf-8"))
    both = ev.run_e2e("dev", small, "live", recording=stub_live)
    assert both["cost"]["total"]["calls"] == StubBedrock.calls > first  # only month 2 was paid
    after = json.loads(ev.timings_path(stub_live).read_text("utf-8"))
    assert after[small[0].name] == timed[small[0].name]  # a replayed month keeps its real time


def flaky(monkeypatch, outages):
    """The first ``outages`` calls never get an answer (and are not paid)."""
    real, left = StubBedrock.invoke, [outages]

    def invoke(self, *args):
        if left[0] > 0:
            left[0] -= 1
            raise ConnectionResetError("no answer")
        return real(self, *args)

    monkeypatch.setattr(StubBedrock, "invoke", invoke)
    monkeypatch.setattr("agent_orchestrator.llm.retry.backoff_delay", lambda *a, **k: 0.0)


def test_a_live_month_with_an_outage_is_run_again_and_stays_replayable(
    small, stub_live, tmp_path, monkeypatch, caplog
):
    # Five attempts per call: the first call gives up, the month still finishes (its invoice
    # goes to the stronger model), and without a second try the recording would have a hole.
    monkeypatch.setenv("ORCH_MAX_CONCURRENCY", "1")
    flaky(monkeypatch, outages=5)
    notes = []
    live = ev.run_e2e("dev", small[:1], "live", recording=stub_live, progress=notes.append)
    assert "trying again" in notes[0] and "ConnectionResetError" in notes[0]
    assert "failed after 4 retries: ConnectionResetError" in caplog.text
    assert "no answer" not in caplog.text  # the type, never the message
    again = ev.run_e2e("dev", small[:1], "replay", recording=stub_live)
    report.write_reports(live, tmp_path / "live")
    report.write_reports(again, tmp_path / "replay")
    assert files(tmp_path / "live") == files(tmp_path / "replay")
    assert live["cost"]["per_month"]["months_timed"] == 0  # its wall time would not be honest


def test_a_lasting_outage_stops_the_live_run(small, stub_live, monkeypatch):
    flaky(monkeypatch, outages=10**6)
    with pytest.raises(ev.EvalError, match="did not answer .* run the same command again later"):
        ev.run_e2e("dev", small[:1], "live", recording=stub_live)


def test_the_probe_has_the_strong_model_read_every_invoice_and_costs_apart(small, stub_live):
    seen = {}
    live = ev.run_e2e("dev", small[:1], "live", recording=stub_live, probe=True,
                      on_month=lambda m, state, meter, pro: seen.update(pro))  # fmt: skip
    invoices = live["extraction"]["all"]["invoices"]
    assert len(seen) == invoices and {e.model_id for e in seen.values()} == {ev.PRO}
    # One invoice was escalated, so its Pro read is already paid and is not asked again.
    assert live["probe"] == {"calls": invoices - 1, "usd": round((invoices - 1) * 0.001692, 6)}
    plain = ev.run_e2e("dev", small[:1], "replay", recording=stub_live)
    assert plain["cost"]["total"] == live["cost"]["total"] and plain["probe"]["calls"] == 0


def test_only_the_chosen_businesses(small):
    assert ev.select(small) == ev.select(small, ["B01"]) == small
    with pytest.raises(ev.EvalError, match="not in this split: B09"):
        ev.select(small, ["B01", "B09"])


def test_a_missing_answer_stops_the_replay(small, stub_live):
    ev.run_e2e("dev", small[:1], "live", recording=stub_live)
    with pytest.raises(LookupError, match="no recording for request"):
        ev.run_e2e("dev", small, "replay", recording=stub_live)
    with pytest.raises(ev.EvalError, match="no recording at"):
        ev.run_e2e("dev", small, "replay", recording=stub_live.with_name("none.jsonl"))


# --- data checks, reports, CLI --------------------------------------------------------------------


def test_percentages_are_rounded_once():
    assert report._pct(metrics.rate(14, 129)) == "10.9% (14/129)"  # 10.853; 0.1085 gives 10.8
    assert report._pct(metrics.rate(0, 0)) == "not measured"


def test_stale_or_missing_data_is_refused(small, tmp_path):
    data = small[0].folder.parents[1]
    splits = data.parent / "splits.json"
    with pytest.raises(ev.EvalError, match="dataset generate"):
        ev.load_months("dev", tmp_path, splits, None)
    with pytest.raises(ev.EvalError, match="does not match the committed labels"):
        ev.load_months("dev", data, splits, tmp_path)


def test_fake_numbers_never_land_among_the_committed_reports(small):
    res = ev.run_matching("dev", small)
    res["meta"]["answers"] = "fake"
    committed = report.TMP.parent / "dev"
    before = files(committed)
    with pytest.raises(report.FakeReportMisplaced):
        report.write_reports(res, committed)
    assert files(committed) == before


def test_cli_eval_smoke_on_the_fake_model(small, tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "load_months", lambda split, data: small)
    run = partial(CliRunner().invoke, cli.app)
    none = ["--recording", str(tmp_path / "none.jsonl")]
    out = run(["eval", "--suite", "e2e", "--split", "dev", "--out", str(tmp_path / "o"), *none])
    assert out.exit_code == 0, out.output
    assert "FAKE MODEL" in out.output and "10 files" in out.output
    md = (tmp_path / "o" / "summary.md").read_text("utf-8")
    assert md.splitlines()[2].startswith("**FAKE MODEL")
    assert str(tmp_path) not in "".join(p.read_text("utf-8") for p in (tmp_path / "o").iterdir())


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--suite", "all", "--fake"], "only replays recordings"),
        (["--suite", "nope"], "suite must be"),
        (["--live", "--fake"], "contradict"),
        (["--live", "--split", "test"], "used once"),
        (["--live", "--suite", "matching"], "only e2e and baseline run live"),
    ],
)
def test_cli_eval_refuses_bad_combinations(args, message):
    out = CliRunner().invoke(cli.app, ["eval", *args])
    assert out.exit_code != 0 and message in " ".join(out.output.replace("│", " ").split())


def test_cli_live_eval_prints_the_worst_case_and_asks(small, monkeypatch, tmp_path):
    monkeypatch.setattr(ev, "load_months", lambda split, data: small)
    monkeypatch.setattr(ev, "run_e2e", lambda *a, **k: pytest.fail("it must ask first"))
    out = CliRunner().invoke(
        cli.app, ["eval", "--live", "--recording", str(tmp_path / "x.jsonl")], input="n\n"
    )
    est = ev.estimate(small)
    assert out.exit_code == 1 and f"USD {est['max_usd']:.2f}" in out.output
    assert est["max_calls"] == 2 * est["invoices"] + est["plans"] + 8


# --- .env reaches the commands that need it -------------------------------------------------------


def test_commands_that_call_a_service_load_the_env_file(tmp_path, monkeypatch):
    env = tmp_path / "x.env"
    env.write_text("ORCH_TEST_NEW=from-file\nORCH_TEST_SET=from-file\n", "utf-8")
    monkeypatch.setenv("ORCH_ENV_FILE", str(env))
    monkeypatch.setenv("ORCH_TEST_SET", "already-set")
    monkeypatch.delenv("ORCH_TEST_NEW", raising=False)
    seen = {}

    def answerer():
        seen.update(new=os.environ.get("ORCH_TEST_NEW"), kept=os.environ["ORCH_TEST_SET"])
        return None, "ask: test"

    monkeypatch.setattr(adapters, "load_answerer", answerer)
    CliRunner().invoke(cli.app, ["ask", "anything"])
    assert seen == {"new": "from-file", "kept": "already-set"}


def test_a_relative_rag_env_path_is_relative_to_the_repository(tmp_path, monkeypatch):
    (tmp_path / "repo").mkdir()
    (tmp_path / "rag.env").write_text("POSTGRES_DB=regrag\n", "utf-8")
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "deep").mkdir()
    monkeypatch.chdir(tmp_path / "elsewhere" / "deep")  # "../rag.env" is not there
    monkeypatch.setattr(adapters, "ROOT", tmp_path / "repo")
    monkeypatch.delenv("POSTGRES_DB", raising=False)
    assert adapters.load_regrag_env("../rag.env") == 1
