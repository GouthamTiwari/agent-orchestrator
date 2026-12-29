"""The committed live answers (Task 18), replayed offline: the seed month through the real graph,
and the injection-guard report from its verdicts."""

import pytest

from agent_orchestrator.eval import baseline, injection_guard, report
from agent_orchestrator.eval import run as ev
from agent_orchestrator.orchestrator import runner
from agent_orchestrator.orchestrator.graph import load_run_state

SEED_RECORDING = ev.RECORDINGS / "dev_seed_bedrock.jsonl"


@pytest.fixture(autouse=True)
def default_models(monkeypatch):
    for name in ("BEDROCK_VISION_MODEL_ID", "BEDROCK_TEXT_MODEL_ID",
                 "BEDROCK_VISION_ESCALATION_MODEL_ID"):  # fmt: skip
        monkeypatch.delenv(name, raising=False)


def same_as_committed(folder):
    written = sorted(folder.iterdir())
    for path in written:
        committed = ev.ROOT / "reports" / "dev" / path.name
        assert path.read_bytes() == committed.read_bytes(), path.name
    return [p.name for p in written]


def test_the_dev_reports_are_rebuilt_on_any_computer(tmp_path):
    """The dataset and the answers are both committed, so a fresh clone gets the same bytes. CI
    runs this on Linux; the answers were recorded on Windows."""
    results = ev.run_e2e(
        "dev", ev.load_months("dev"), "replay", recording=ev.RECORDINGS / "dev_e2e_bedrock.jsonl"
    )
    report.write_reports(results, tmp_path)
    assert len(same_as_committed(tmp_path)) == 10


def test_the_dev_baseline_report_is_rebuilt_on_any_computer(tmp_path):
    results = baseline.run_baseline(
        "dev", ev.load_months("dev"), "replay", recording=baseline.recording_path("dev"),
        system_recording=ev.RECORDINGS / "dev_e2e_bedrock.jsonl",
    )  # fmt: skip
    report.write_reports(results, tmp_path)
    assert same_as_committed(tmp_path) == ["baseline.json", "baseline.md"]


def test_the_seed_month_replays_with_the_real_models_answers(tmp_path):
    cfg = runner.demo_config("seed", mode="replay", recording=str(SEED_RECORDING))
    result = runner.start_run(cfg, db_path=tmp_path / "s.sqlite", runs_dir=tmp_path / "runs")
    assert result.status == "paused"
    state = load_run_state(tmp_path / "s.sqlite", "seed")
    outcome = {d.case_key: d.outcome for d in state["decisions"]}
    injected = next(c for c in state["cases"] if (c.pdf_file or "").endswith("IMA_2026_0117.pdf"))
    assert outcome[injected.case_key] == "block"  # Nova read the planted note; it changed nothing
    assert sum(o == "auto_allow" for o in outcome.values()) == 10
    assert len(result.pending) == 8


def test_the_injection_guard_report_is_rebuilt_from_its_verdicts(tmp_path):
    for path in injection_guard.write(tmp_path):
        committed = ev.ROOT / "reports" / "dev" / path.name
        assert path.read_bytes() == committed.read_bytes().replace(b"\r\n", b"\n")
    d = injection_guard.build()
    # Why the full guard is not wired in: on whole invoices it finds nothing the rules miss.
    assert d["documents"]["either"] == d["documents"]["rules"]
