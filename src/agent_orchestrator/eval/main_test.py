"""Nova and Claude on the test split, side by side: our system and the single prompt with each
model (docs/SPEC.md sections 2.2 and 15.5). Built from the four committed baseline reports'
numbers, so it needs no model and no recording.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent_orchestrator.eval import baseline, report
from agent_orchestrator.eval import run as ev

PROVIDERS = {"bedrock": "Nova 2 Lite", "anthropic": "Claude Haiku 5.5"}


def build(split: str, reports: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"split": split, "models": {}}
    for provider in PROVIDERS:
        folder = reports / report.folder(split, provider)
        try:
            one = json.loads((folder / "baseline.json").read_text("utf-8"))
            fields = json.loads((folder / "extraction.json").read_text("utf-8"))
        except FileNotFoundError as exc:
            raise ev.EvalError(f"{exc.filename} is missing: run that suite first") from exc
        out["models"][provider] = {
            "meta": one["meta"],
            "scores": {
                k: {m: v for m, v in one["baseline"]["scores"][k].items() if m != "by_case_type"}
                for k in ("system", "alone")
            },
            "cost": {k: one["baseline"]["cost"][k] for k in ("system", "alone")},
            "all_fields": fields["extraction"]["all"]["all_fields"],
        }
    return out


def render(d: dict[str, Any]) -> str:
    pct = report._pct
    cols = [(p, k) for p in PROVIDERS for k in ("system", "alone")]
    get = {(p, k): d["models"][p] for p, k in cols}
    rows = [
        [label, *(pct(get[c]["scores"][c[1]][key]) for c in cols)] for key, label in baseline.LINES
    ]
    rows += [
        ["Invoice fields read correctly",
         *(pct(get[c]["all_fields"]) if c[1] == "system" else "not asked" for c in cols)],
        ["USD per business-month", *(f"{get[c]['cost'][c[1]]['usd']:.4f}" for c in cols)],
        ["Model calls", *(str(get[c]["cost"][c[1]]["calls"]) for c in cols)],
    ]  # fmt: skip
    head = ["Metric"]
    for p, k in cols:
        head.append(f"{PROVIDERS[p]}: {'our system' if k == 'system' else 'one prompt'}")
    meta = d["models"]["bedrock"]["meta"]
    return "\n".join(
        [
            "# Main test: the same system on two models",
            "",
            f"- Split: **{d['split']}**, {len(meta['months'])} business-months, {meta['cases']} "
            "labelled cases",
            *([f"- Frozen before the run: `{meta['frozen']}`"] if meta.get("frozen") else []),
            "- Claude thinks before it answers (its default); Nova 2 Lite does not. Nova reads "
            "that fail a check are read again by Nova Pro; Claude has no second reader.",
            "",
            *report._table(head, rows),
            "",
        ]
    )


def write(split: str, reports: Path) -> list[Path]:
    d = build(split, reports)
    js, md = reports / "claude_main_test.json", reports / "claude_main_test.md"
    js.write_text(json.dumps(d, indent=2, sort_keys=True) + "\n", "utf-8", newline="\n")
    md.write_text(render(d), "utf-8", newline="\n")
    return [js, md]
