"""Task 21, rehearsed without a model: the freeze and its guards, the Claude client's settings,
and the whole final sequence (Nova, then Claude, each with the single prompt) on stand-ins."""

import json
from types import SimpleNamespace

import pytest
from conftest import StubBedrock
from typer.testing import CliRunner

from agent_orchestrator import cli
from agent_orchestrator.eval import baseline as bl
from agent_orchestrator.eval import freeze, main_test, report
from agent_orchestrator.eval import run as ev
from agent_orchestrator.llm import pricing
from agent_orchestrator.llm.budget import SpendLedger
from agent_orchestrator.llm.client import AnthropicBackend, LLMClient
from agent_orchestrator.llm.fake import RawAnswer
from agent_orchestrator.llm.ledger import request_hash
from agent_orchestrator.llm.recording import Recorder
from agent_orchestrator.llm.types import ImagePart, Message
from agent_orchestrator.orchestrator import runner
from agent_orchestrator.render import page_image

CLAUDE = "claude-haiku-5-5"


# --- an invoice page is the same question on every computer ---------------------------------------


def test_a_page_is_identified_by_its_pdf_not_by_the_pixels_drawn_from_it():
    pdf = runner.SEED_DIR / "invoices" / "SAM_2026_0100.pdf"
    page = page_image(pdf)

    def key(image):
        return request_hash("bedrock", ev.LITE, "s", [Message.user(image)], 10, 0.0)

    elsewhere = ImagePart(page.data + b"drawn slightly differently", page.media_type, page.source)
    assert key(page) == key(elsewhere)
    other = page_image(pdf.with_name("IMA_2026_0117.pdf"))
    assert key(page) != key(other) and other.source != page.source
    # A scan has no source: its own bytes count.
    assert key(ImagePart(b"scan a", "image/jpeg")) != key(ImagePart(b"scan b", "image/jpeg"))


def test_a_backends_own_settings_are_part_of_the_question():
    args = ("anthropic", CLAUDE, "s", [Message.user("q")], 10, None)
    assert request_hash(*args) != request_hash(*args, "thinking=off")
    assert request_hash(*args) == request_hash(*args, "")  # Nova's recorded keys do not change


# --- Claude ---------------------------------------------------------------------------------------


def test_claude_keeps_its_default_thinking_and_gets_room_for_it(tmp_path):
    seen = {}

    def create(**kw):
        seen.update(kw)
        blocks = [
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text="ok"),
        ]
        usage = SimpleNamespace(input_tokens=1000, output_tokens=400)
        return SimpleNamespace(content=blocks, usage=usage, stop_reason="end_turn")

    sdk = SimpleNamespace(messages=SimpleNamespace(create=create))
    client = LLMClient(
        AnthropicBackend(client=sdk), mode="live", recorder=Recorder(tmp_path / "r.jsonl"),
        spend=SpendLedger(tmp_path / "s.jsonl"),
    )  # fmt: skip
    got = client.complete("extract", [Message.user("hi")], max_tokens=1500, temperature=0.0)
    assert got.text == "ok" and got.usd == pytest.approx(1000 * 0.1e-6 + 400 * 0.5e-6)
    assert seen["max_tokens"] == 1500 + 8000
    assert "thinking" not in seen and "temperature" not in seen  # this model rejects temperature
    # The price before the call assumes the whole room is used.
    broke = SpendLedger(tmp_path / "s2.jsonl", caps={"anthropic": 0.004})
    poor = LLMClient(AnthropicBackend(client=sdk), mode="live", spend=broke)
    with pytest.raises(Exception, match="cap"):
        poor.complete("extract", [Message.user("hi")], max_tokens=1500)


def test_claude_prices_follow_the_prompt_length():
    assert pricing.cost_usd(CLAUDE, 100_000, 1000) == pytest.approx(0.0105)
    assert pricing.cost_usd(CLAUDE, 100_001, 1000) == pytest.approx(0.0525005)
    assert pricing.IMAGE_TOKENS[CLAUDE] == 45 * 63  # an A4 page at 150 DPI in 28-pixel squares
    assert pricing.checked_on([CLAUDE]) > pricing.checked_on([ev.LITE, ev.PRO])


# --- the freeze -----------------------------------------------------------------------------------


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A tiny stand-in for the repository, with its freeze file and recordings folder."""
    root = tmp_path / "repo"
    for name, text in {
        "src/agent_orchestrator/agents/a.py": "x = 1\n",
        "src/agent_orchestrator/web/app.py": "page\n",
        "data/labels/B06.jsonl": "{}\n",
        "data/rules/s16.txt": "law\n",
        "data/generated/B06/2026-08/purchase_register.csv": "a,b\n",
        "data/generated/B01/2026-08/purchase_register.csv": "dev\n",
        "data/eval_config.yaml": "tuned: 1\n",
        "data/splits.json": json.dumps({"dev": ["B01"], "test": ["B06"]}),
    }.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(text.encode())
    real = freeze.fingerprint
    monkeypatch.setattr(freeze, "fingerprint", lambda: real(root))
    monkeypatch.setattr(ev, "RECORDINGS", root / "rec")
    (root / "rec").mkdir()
    return SimpleNamespace(root=root, path=root / "data" / "test_freeze.json")


def test_only_what_can_change_an_answer_breaks_the_freeze(repo):
    first = freeze.freeze(repo.path)
    assert first["files"] == 6  # not the web page, not the dev data
    assert freeze.require_frozen(repo.path) == first
    for free in (
        "src/agent_orchestrator/web/app.py",
        "data/generated/B01/2026-08/purchase_register.csv",
    ):
        (repo.root / free).write_text("other", "utf-8")
    crlf = repo.root / "src/agent_orchestrator/agents/a.py"
    crlf.write_bytes(b"x = 1\r\n")  # git may do this on Windows
    assert freeze.require_frozen(repo.path) == first
    crlf.write_bytes(b"x = 2\n")
    with pytest.raises(ev.EvalError, match="something changed .* freeze-test"):
        freeze.require_frozen(repo.path)
    assert freeze.freeze(repo.path)["fingerprint"] != first["fingerprint"]  # nothing used yet


def test_the_test_split_cannot_be_used_twice(repo):
    first = freeze.freeze(repo.path)
    (repo.root / "rec" / "test_e2e_bedrock.jsonl").write_text("{}\n", "utf-8")
    assert freeze.freeze(repo.path) == first  # continuing the same run is fine
    (repo.root / "src/agent_orchestrator/agents/a.py").write_text("better = True\n", "utf-8")
    with pytest.raises(ev.EvalError, match="has been used"):
        freeze.freeze(repo.path)
    with pytest.raises(ev.EvalError) as exc:
        freeze.require_frozen(repo.path)
    assert "freeze-test" not in str(exc.value)  # no way round it is offered


def test_no_live_test_run_without_a_freeze(repo, monkeypatch):
    monkeypatch.setattr(freeze.require_frozen, "__defaults__", (repo.path,))
    monkeypatch.setattr(ev, "run_e2e", lambda *a, **k: pytest.fail("it must not start"))
    monkeypatch.setattr(bl, "run_baseline", lambda *a, **k: pytest.fail("it must not start"))
    for suite in ("e2e", "baseline"):
        for provider in ("bedrock", "anthropic"):
            args = ["eval", "--suite", suite, "--split", "test", "--live", "--yes"]
            out = CliRunner().invoke(cli.app, [*args, "--provider", provider])
            assert out.exit_code == 1 and "freeze the system first" in out.output


# --- the whole sequence ---------------------------------------------------------------------------


def test_the_final_sequence_on_stand_ins(small, stub_live, tmp_path, monkeypatch):
    """Nova then Claude: system, single prompt, reports in their own folders, one comparison,
    and all of it again from the recordings with no call."""
    base = runner.make_backend

    class Both:
        """The stubbed models, with the single prompt answered by closing every case."""

        def __init__(self, provider, model):
            self.provider, self.model_id = provider, model
            self.inner = base("bedrock", ev.LITE if provider == "anthropic" else model)

        def invoke(self, system, messages, max_tokens, temperature):
            if system != bl.SYSTEM_PROMPT:
                return self.inner.invoke(system, messages, max_tokens, temperature)
            StubBedrock.calls += 1
            m = next(m for m in small if f"Period: {m.period}" in messages[0].parts[-1])
            cases = [
                {"line": x["book_lines"][0] if x["book_lines"] else None,
                 "row": x["portal_index"], "mismatch_type": "none", "status": "matched",
                 "action": "none"} for x in m.labels
            ]  # fmt: skip
            return RawAnswer(json.dumps({"cases": cases}), 60_000, 2000)

    monkeypatch.setattr(runner, "make_backend", Both)

    def everything(mode, out):
        for provider in ("bedrock", "anthropic"):
            rec = {k: tmp_path / f"{k}_{provider}.jsonl" for k in ("e2e", "single")}
            e2e = ev.run_e2e("test", small, mode, recording=rec["e2e"], provider=provider)
            one = bl.run_baseline("test", small, mode, recording=rec["single"],
                                  system_recording=rec["e2e"], provider=provider)  # fmt: skip
            for results in (e2e, one):
                report.write_reports(results, out / report.folder("test", provider))
        main_test.write("test", out)
        return {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*.*")}

    live = everything("live", tmp_path / "live")
    paid = StubBedrock.calls
    assert everything("replay", tmp_path / "again") == live and StubBedrock.calls == paid
    assert {"test/summary.md", "test_claude/summary.md", "claude_main_test.md"} <= set(live)
    page = live["claude_main_test.md"].decode()
    assert (
        "| Metric | Nova 2 Lite: our system | Nova 2 Lite: one prompt | Claude Haiku 5.5: our"
        in page
    )
    d = json.loads(live["claude_main_test.json"])["models"]
    assert d["anthropic"]["meta"]["models"] == [CLAUDE]
    assert d["anthropic"]["meta"]["prices_checked_on"] == "2026-12-29"
    for one in d.values():
        assert one["scores"]["system"]["unsafe_auto_actions"]["num"] == 0
        assert one["scores"]["alone"]["wrong_action_carried_out"]["num"] > 0
    # Claude has no second reader, and no Nova model is asked anything in its run.
    assert "models: claude-haiku-5-5" in live["test_claude/cost.md"].decode()
    assert b"0.0%" in live["test_claude/extraction.md"].split(b"Escalated to")[1][:40]


def test_the_comparison_says_what_is_missing(tmp_path):
    with pytest.raises(ev.EvalError, match="is missing: run that suite first"):
        main_test.write("test", tmp_path)
