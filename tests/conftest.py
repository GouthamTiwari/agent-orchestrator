import json

import pytest

from agent_orchestrator.agents import extraction as extraction_agent
from agent_orchestrator.eval import generate as gen
from agent_orchestrator.eval import run as ev
from agent_orchestrator.llm.budget import SpendLedger
from agent_orchestrator.llm.fake import RawAnswer
from agent_orchestrator.orchestrator import runner


@pytest.fixture(autouse=True)
def _feedback_in_tmp(tmp_path, monkeypatch):
    """No test ever appends to the real eval/human_feedback.jsonl."""
    monkeypatch.setenv("ORCH_FEEDBACK_FILE", str(tmp_path / "human_feedback.jsonl"))
    # ... and no test reads the real .env (keys, RAG settings)
    monkeypatch.setenv("ORCH_ENV_FILE", str(tmp_path / "missing.env"))


# --- a small rendered dataset and a stubbed live run (eval and tuning tests) ---


@pytest.fixture(scope="session")
def small(tmp_path_factory):
    """One business, two months, rendered (this seed has no Hindi invoice, so CI can do it)."""
    d = tmp_path_factory.mktemp("small")
    cfg = {**gen.load_config(), "businesses": 1, "periods": ["2026-08", "2026-09"]}
    gen.generate(cfg, out_dir=d / "data", labels_dir=d / "labels", overrides_path=d / "none")
    splits = d / "splits.json"
    splits.write_text(json.dumps({"dev": ["B01"], "test": []}), "utf-8")
    return ev.load_months("dev", d / "data", splits, d / "labels")


class StubBedrock:
    """Stands in for Nova: 1,000 tokens in, 200 out per call. The cheap model misreads one
    noisy invoice with low confidence, so it is escalated; the strong one reads it right."""

    provider = "bedrock"
    calls = 0

    def __init__(self, model_id, scripts, hard):
        self.model_id, self.scripts, self.hard = model_id, scripts, hard

    def invoke(self, system, messages, max_tokens, temperature):
        type(self).calls += 1
        for script in self.scripts:
            try:
                text = script(system, messages)
                break
            except KeyError:  # an invoice of another month
                continue
        if system == extraction_agent.SYSTEM_PROMPT and self.model_id == ev.LITE:
            image = next(p for p in messages[0].parts if not isinstance(p, str))
            if image.data == self.hard:
                data = json.loads(text)
                data["invoice_no"] = {"value": "XX/1", "confidence": 0.4}
                text = json.dumps(data)
        return RawAnswer(text, 1000, 200)


@pytest.fixture
def stub_live(small, tmp_path, monkeypatch):
    scripts = [ev.oracle(m) for m in small]
    noisy = next(x for x in small[0].labels if x["image_file"] and not x["injection"])
    hard = small[0].document(noisy).read_bytes()
    StubBedrock.calls = 0
    monkeypatch.setattr(runner, "make_backend", lambda p, model: StubBedrock(model, scripts, hard))
    ledger = tmp_path / "spend.jsonl"
    monkeypatch.setattr(runner, "SpendLedger", lambda path, caps: SpendLedger(ledger, caps=caps))
    monkeypatch.setenv("LLM_REQUESTS_PER_MINUTE", "60000")
    for name in ("BEDROCK_VISION_MODEL_ID", "BEDROCK_TEXT_MODEL_ID",
                 "BEDROCK_VISION_ESCALATION_MODEL_ID"):  # fmt: skip
        monkeypatch.delenv(name, raising=False)
    return tmp_path / "dev_e2e_bedrock.jsonl"
