"""The dev sweeps (spec 14): the choice rule, the replay, and config = code defaults."""

import json

import pytest

from agent_orchestrator import money
from agent_orchestrator.agents import extraction, matcher
from agent_orchestrator.eval import report, tuning
from agent_orchestrator.eval import run as ev
from agent_orchestrator.orchestrator import runner

ROOT = ev.ROOT


def test_the_code_defaults_are_the_tuned_values():
    tuned = tuning.tuned_config()
    assert tuned["amount_tolerance_paise"]["value"] == money.TOLERANCE_PAISE
    assert tuned["fuzzy_min_score"]["value"] == matcher.FUZZY_MIN_SCORE
    assert tuned["extraction_confidence_threshold"]["value"] == extraction.THRESHOLD
    for name, entry in tuned.items():
        assert len(entry["why"].split()) > 5, f"{name} needs a reason"


def test_the_committed_sweep_shows_the_chosen_values():
    data = json.loads((ROOT / "reports" / "dev" / "tuning.json").read_text("utf-8"))["tuning"]
    assert data["chosen"] == tuning.tuned_config()
    assert data["chosen"]["amount_tolerance_paise"]["value"] in tuning.TOLERANCES_PAISE
    assert data["chosen"]["fuzzy_min_score"]["value"] in tuning.FUZZY_SCORES
    chosen = data["chosen"]["extraction_confidence_threshold"]["value"]
    row = next(r for r in data["confidence"] if r["threshold"] == chosen)
    assert row["unsafe_auto_actions"]["num"] == 0


class _Read:
    def __init__(self, confidence):
        self.min_critical_confidence = confidence


@pytest.mark.parametrize(
    ("first", "strong", "threshold", "keeps", "again"),
    [
        (0.9, 0.95, 0.85, "first", False),  # sure enough: no second read
        (0.85, 0.95, 0.85, "first", False),  # the threshold itself is enough
        (0.2, 0.9, 0.85, "strong", True),
        (0.2, 0.2, 0.85, "first", True),  # a tie keeps the first read
        (0.5, 0.2, 0.85, "first", True),
        (0.0, 0.9, 0.0, "first", False),  # 0 never escalates
        (1.0, 1.0, 1.01, "first", True),  # 1.01 always does
    ],
)
def test_which_read_is_kept(first, strong, threshold, keeps, again):
    a, b = _Read(first), _Read(strong)
    got, escalated = tuning.choose_read(a, b, threshold)
    assert got is (a if keeps == "first" else b) and escalated is again


def test_the_sweep_at_the_running_threshold_is_the_run_itself(small, stub_live, tmp_path):
    """The sweep recomputes the system from its parts; at the threshold the live run used it
    must land on that run's own numbers."""
    live = ev.run_e2e("dev", small, "live", recording=stub_live, probe=True)
    res = tuning.run_tuning("dev", small, stub_live)
    at = next(r for r in res["tuning"]["confidence"] if r["threshold"] == extraction.THRESHOLD)
    e, x = live["end_to_end"], live["extraction"]
    for key in ("unsafe_auto_actions", "action_accuracy", "auto_resolution", "human_touch"):
        assert at[key] == e[key], key
    assert at["all_fields"] == x["all"]["all_fields"] and at["escalated"] == x["escalation_rate"]
    # One invoice was misread by the cheap model and escalated; never escalating keeps it wrong.
    never, always = res["tuning"]["confidence"][0], res["tuning"]["confidence"][-1]
    assert (
        never["escalated"]["num"] == 0
        and never["whole_invoice"]["num"] < never["whole_invoice"]["den"]
    )
    assert always["escalated"]["value"] == 1.0
    # Every Pro call costs 0.001692 (1,000 tokens in, 200 out): one second read over 2 months.
    assert at["escalation_usd_per_month"] == 0.000846
    files = report.write_reports(res, tmp_path / "out")
    assert {f.name for f in files} == {"tuning.json", "tuning.md"}
    assert "(chosen)" in (tmp_path / "out" / "tuning.md").read_text("utf-8")


def test_the_test_split_is_never_tuned_on(small, stub_live):
    with pytest.raises(ev.EvalError, match="dev only"):
        tuning.run_tuning("test", small, stub_live)


def test_live_runs_draft_emails_and_the_summary_with_the_text_model(monkeypatch, tmp_path):
    """Until Task 18 a live run silently used the templates and wrote no summary."""
    monkeypatch.setattr(runner, "make_backend", lambda p, model: type(
        "B", (), {"provider": p, "model_id": model})())  # fmt: skip
    monkeypatch.delenv("BEDROCK_TEXT_MODEL_ID", raising=False)

    def clients(mode):
        cfg = runner.RunConfig(
            run_id="r", business_id="B01", period="2026-08", books_path="b", portal_path="p",
            invoices_dir="i", mode=mode, provider="bedrock", recording=str(tmp_path / "r.jsonl"),
        )  # fmt: skip
        return runner._clients(cfg, None, None, None, script=lambda s, m: "")

    live = clients("live")
    assert live["email"].model_id == live["summary"].model_id == ev.LITE
    assert clients("fake").get("email") is None  # the demo stays on the templates
