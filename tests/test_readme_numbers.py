"""The README's results and rules are generated (scripts/readme.py); nothing is typed by hand."""

import importlib.util
import re
from pathlib import Path

import pytest

from agent_orchestrator.eval import freeze

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def readme():
    spec = importlib.util.spec_from_file_location("readme_script", ROOT / "scripts" / "readme.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_generated_parts_match_the_reports_and_the_policy(readme):
    assert readme.fill(README) == README, "run: uv run python scripts/readme.py"


def test_a_changed_report_would_be_noticed(readme, monkeypatch):
    real = readme.report

    def one_more_unsafe(name):
        data = real(name)
        if name == "test/summary":
            data["summary"]["unsafe_auto_actions"]["num"] = 1
        return data

    monkeypatch.setattr(readme, "report", one_more_unsafe)
    assert readme.fill(README) != README


def test_no_result_is_written_outside_the_generated_parts():
    prose = re.sub(r"<!-- (\w+):START.*?<!-- \1:END -->", "", README, flags=re.S)
    assert not re.findall(r"\d[\d.]*\s?%|US cents|US\$|USD|unsafe automatic", prose)


def test_the_readme_says_what_a_reader_must_know():
    assert "No person has checked the labels" in README
    assert "not tax advice" in README and "synthetic" in README
    # As long as this holds, the published numbers belong to the published code.
    same = freeze.fingerprint()[0] == freeze.frozen()["fingerprint"]
    assert same == ("still exactly that version" in README)


@pytest.mark.parametrize("doc", ["README.md", "docs/ARCHITECTURE.md", "docs/MCP.md"])
def test_every_local_link_and_picture_exists(doc):
    path = ROOT / doc
    links = re.findall(r"\]\(([^)#\s]+)[^)]*\)", path.read_text(encoding="utf-8"))
    local = [x for x in links if not x.startswith("http")]
    assert [x for x in local if not (path.parent / x).exists()] == []
