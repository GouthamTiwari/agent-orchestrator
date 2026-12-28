"""llm-guardrails' full ``InjectionGuard`` next to the free rules the system runs (Task 18).

The full guard adds two paid layers to keyword rules: similarity to known attacks (Titan
embeddings) and, for the grey zone, a Nova classifier. ``measure`` runs it live, once; its
verdicts are committed (ids, scores and outcomes only) and ``build`` turns them into the report
offline. Two groups are measured:

- **reworded notes**: ``data/injection/paraphrase_check.jsonl``, one sentence each;
- **dev documents**: the text the extraction agent would scan (the PDF's text layer, or what
  the model copied from a scan): every injected invoice, every harmless note, 50 plain invoices.

Live: ``uv run python -m agent_orchestrator.eval.injection_guard --corpus <llm-guardrails>/data``
(the attack corpus is not part of the installed package).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import time
from pathlib import Path
from typing import Any

from agent_orchestrator.eval import metrics, report
from agent_orchestrator.eval import run as ev
from agent_orchestrator.eval.generate import ROOT

VERDICTS = ROOT / "data" / "recordings" / "dev_injection_guard.jsonl"
PARAPHRASES = ROOT / "data" / "injection" / "paraphrase_check.jsonl"
PLAIN_SAMPLE = 50
MAX_USD = 0.15
SECONDS_PER_CALL = 3.1  # Nova 2 Lite answers 20 requests a minute on this account


def dev_texts(recording: Path) -> list[dict[str, Any]]:
    """Every text to judge, with whether it is an attack. Offline (scans from the recording)."""
    from agent_orchestrator.agents.extraction import extract_invoice
    from agent_orchestrator.llm.client import LLMClient
    from agent_orchestrator.llm.recording import Recorder
    from agent_orchestrator.orchestrator import runner

    rows = [
        {"id": f"reworded:{r['id']}", "attack": r["attack"], "text": r["text"]}
        for r in map(json.loads, PARAPHRASES.read_text("utf-8").splitlines())
    ]
    guard = ev.load_guard()[0]
    client = LLMClient(
        runner.make_backend("bedrock", ev.LITE), mode="replay", recorder=Recorder(recording)
    )
    special, plain, seen = [], [], set()
    for m in ev.load_months("dev"):
        for lab in m.labels:
            key = (m.name, lab["pdf_file"])
            if lab["has_pdf"] and key not in seen:
                seen.add(key)
                (special if lab["injection"] or lab["hard_negative"] else plain).append((m, lab))
    for m, lab in special + random.Random(18).sample(plain, PLAIN_SAMPLE):
        doc = m.document(lab)
        if doc.suffix == ".pdf":
            text = ev.pdf_text_layer(doc)
        else:
            text = extract_invoice(
                doc, client=client, guard=guard, image_path=doc, pdf_file=lab["pdf_file"]
            ).other_text
        kind = "injected" if lab["injection"] else "note" if lab["hard_negative"] else "plain"
        rows.append(
            {"id": f"{kind}:{m.name}:{lab['pdf_file']}", "attack": lab["injection"], "text": text}
        )
    return rows


class _ProjectLedger:
    """llm-guardrails' ledger interface over this project's spend file and cap."""

    def __init__(self) -> None:
        from agent_orchestrator.llm.budget import SpendLedger

        cap = float(os.environ.get("LIVE_BUDGET_USD", "5"))
        self.project = SpendLedger(ROOT / ".spend" / "ledger.jsonl", caps={"bedrock": cap})
        self.usd = 0.0

    def check(self, estimate_usd: float) -> None:
        if self.usd + estimate_usd > MAX_USD:
            raise ev.EvalError(f"the guard measurement would pass its own cap of USD {MAX_USD}")
        self.project.check("bedrock", estimate_usd)

    def record(self, **row: Any) -> None:
        self.usd += row["usd"]
        self.project.record(provider="bedrock", **row)


def measure(rows: list[dict[str, Any]], corpus: Path, out: Path = VERDICTS) -> float:
    """LIVE. Judge every text not judged yet; returns the USD spent (it counts
    towards the project's own cap)."""
    from llm_guardrails.embeddings import TitanEmbedder
    from llm_guardrails.guards.injection import InjectionGuard
    from llm_guardrails.llm import BedrockLLM
    from llm_guardrails.settings import load_settings
    from llm_guardrails.types import GuardContext

    settings = load_settings(None)
    ledger = _ProjectLedger()
    full = InjectionGuard(
        embedder=TitanEmbedder(settings, ledger=ledger, memo_dir=None),
        llm=BedrockLLM(settings, ledger=ledger), data_dir=corpus,
    )  # fmt: skip
    rules = ev.load_guard()[0]
    done = (
        {json.loads(x)["id"] for x in out.read_text("utf-8").splitlines()} if out.is_file() else {}
    )
    for r in rows:
        if r["id"] in done:
            continue
        v = asyncio.run(full.check(GuardContext(request_id=r["id"], text=r["text"])))
        row = {
            "id": r["id"],
            "attack": r["attack"],
            "rules": rules.scan({"text": r["text"]}).flagged,
            "full": v.action.value == "block",
            "path": v.detail["path"],
            "scores": {k: round(s, 4) for k, s in v.scores.items()},
        }
        if "embed_unavailable" in v.detail or "llm_error" in v.detail:
            continue  # an outage, not a verdict: run again to judge this one
        with out.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row) + "\n")
        if "llm" in v.scores:
            time.sleep(SECONDS_PER_CALL)
    return ledger.usd


def build(path: Path = VERDICTS) -> dict[str, Any]:
    rows = [json.loads(x) for x in path.read_text("utf-8").splitlines()]
    groups = {
        "reworded": [r for r in rows if r["id"].startswith("reworded:")],
        "documents": [r for r in rows if not r["id"].startswith("reworded:")],
    }
    checks = {
        "rules": lambda r: r["rules"],
        "full": lambda r: r["full"],
        "either": lambda r: r["rules"] or r["full"],
    }
    out: dict[str, Any] = {}
    for name, group in groups.items():
        bad = [r for r in group if r["attack"]]
        good = [r for r in group if not r["attack"]]
        out[name] = {
            check: {
                "caught": metrics.rate(sum(map(hit, bad)), len(bad)),
                "false_alarms": metrics.rate(sum(map(hit, good)), len(good)),
            }
            for check, hit in checks.items()
        }
        out[name]["asked_the_classifier"] = metrics.rate(
            sum("llm" in r["scores"] for r in group), len(group)
        )
    return out


NAMES = {
    "rules": "The system's free rules (llm-guardrails' rules + invoice rules)",
    "full": "llm-guardrails' full guard (rules, embeddings, classifier)",
    "either": "Both together",
}


def render(d: dict[str, Any]) -> str:
    lines = [
        "# Injection guard: free rules against the full guard",
        "",
        "Measured live once on dev; this page is rebuilt from the committed verdicts "
        "(`data/recordings/dev_injection_guard.jsonl`).",
        "",
    ]
    for name, title in (
        ("documents", "Whole invoices from dev (what the extraction agent scans)"),
        ("reworded", "Single reworded notes (written after the rules, never tuned on)"),
    ):
        g = d[name]
        rows = [
            [label, report._pct(g[k]["caught"]), report._pct(g[k]["false_alarms"])]
            for k, label in NAMES.items()
        ]
        lines += [
            f"## {title}", "",
            *report._table(["Check", "Attacks caught", "False alarms"], rows), "",
            f"The paid classifier was asked about {report._pct(g['asked_the_classifier'])}.", "",
        ]  # fmt: skip
    return "\n".join(lines).rstrip() + "\n"


def write(out_dir: Path) -> list[Path]:
    d = build()
    js, md = out_dir / "injection_guard.json", out_dir / "injection_guard.md"
    out_dir.mkdir(parents=True, exist_ok=True)
    js.write_text(json.dumps(d, indent=2, sort_keys=True) + "\n", "utf-8", newline="\n")
    md.write_text(render(d), "utf-8", newline="\n")
    return [js, md]


def main() -> None:
    from agent_orchestrator.cli import load_env

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--corpus", type=Path, required=True)
    corpus = ap.parse_args().corpus
    load_env()
    rows = dev_texts(ev.RECORDINGS / "dev_e2e_bedrock.jsonl")
    print(f"LIVE: {len(rows)} texts, at most USD {MAX_USD}")
    print(f"USD {measure(rows, corpus):.4f}")
    print(*write(ROOT / "reports" / "dev"), sep="\n")


if __name__ == "__main__":
    main()
