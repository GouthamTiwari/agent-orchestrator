"""The committed live answers (Task 18), replayed offline: the seed month through the real graph,
and the injection-guard report from its verdicts."""

import pytest

from agent_orchestrator.agents import extraction
from agent_orchestrator.eval import injection_guard
from agent_orchestrator.eval import run as ev
from agent_orchestrator.llm.client import LLMClient
from agent_orchestrator.llm.recording import Recorder, RecordingMissing
from agent_orchestrator.llm.types import ImagePart, Message
from agent_orchestrator.orchestrator import runner
from agent_orchestrator.orchestrator.graph import load_run_state
from agent_orchestrator.render import render_page_png

SEED_RECORDING = ev.RECORDINGS / "dev_seed_bedrock.jsonl"


@pytest.fixture
def seed_recording(monkeypatch):
    """Answers are looked up by a hash that covers the image bytes, so a machine that draws
    the invoices differently from the one that recorded them cannot replay."""
    for name in ("BEDROCK_VISION_MODEL_ID", "BEDROCK_TEXT_MODEL_ID",
                 "BEDROCK_VISION_ESCALATION_MODEL_ID"):  # fmt: skip
        monkeypatch.delenv(name, raising=False)
    pdf = next(iter(sorted((runner.SEED_DIR / "invoices").glob("*.pdf"))))
    client = LLMClient(
        runner.make_backend("bedrock", ev.LITE), mode="replay", recorder=Recorder(SEED_RECORDING)
    )
    image = ImagePart(render_page_png(pdf), "image/png")
    try:
        client.complete(
            "extract", [Message.user(image, extraction.USER_PROMPT)],
            system=extraction.SYSTEM_PROMPT, max_tokens=extraction.MAX_OUTPUT_TOKENS,
            temperature=0.0,
        )  # fmt: skip
    except RecordingMissing:
        pytest.skip("this machine renders the invoices to different bytes than the recording")
    return SEED_RECORDING


def test_the_seed_month_replays_with_the_real_models_answers(seed_recording, tmp_path):
    cfg = runner.demo_config("seed", mode="replay", recording=str(seed_recording))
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
