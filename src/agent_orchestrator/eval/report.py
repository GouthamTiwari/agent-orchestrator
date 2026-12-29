"""Write evaluation results as JSON and Markdown (docs/SPEC.md section 15.7).

Deterministic: the same results give the same bytes. No timestamps, no local paths, sorted
keys, LF line endings, so a replay rebuilds the committed reports exactly.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent_orchestrator.eval.generate import ROOT

TMP = ROOT / "reports" / "tmp"
FAKE_WARNING = (
    "**FAKE MODEL: a plumbing check, not a result.** The reader is an oracle that returns the "
    "labels' own truth, so these numbers say nothing about any real model."
)


class FakeReportMisplaced(ValueError):
    """Fake-model numbers may only be written under reports/tmp/."""


def folder(split: str, provider: str = "bedrock") -> str:
    """Where a split's reports live: ``dev``, ``test``, ``test_claude``."""
    return split if provider == "bedrock" else f"{split}_claude"


def _pct(r: dict[str, Any] | None) -> str:
    if r is None or r["value"] is None:
        return "not measured"
    # From the counts: ``value`` is already rounded, and rounding twice can be off by 0.1.
    return f"{100 * r['num'] / r['den']:.1f}% ({r['num']}/{r['den']})"


def _num(v: Any, unit: str = "") -> str:
    return "not measured" if v is None else f"{v}{unit}"


def _table(head: list[str], rows: list[list[str]]) -> list[str]:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return out + ["| " + " | ".join(r) + " |" for r in rows]


def _header(title: str, meta: dict[str, Any]) -> list[str]:
    lines = [f"# {title}", ""]
    if meta["answers"] == "fake":
        lines += [FAKE_WARNING, ""]
    answers = {
        "fake": "the fake model",
        "none": "no model (books and GSTR-2B files only)",
    }.get(meta["answers"], f"recorded live answers in `{meta['answers']}`")
    review = ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in meta["label_review"].items())
    return [
        *lines,
        f"- Split: **{meta['split']}**, {len(meta['months'])} business-months, "
        f"{meta['cases']} labelled cases (labels: {review})",
        f"- Answers: {answers}"
        + (f"; models: {', '.join(meta['models'])}" if meta["models"] else ""),
        f"- Policy: `{meta['policy']}`"
        + (f"; frozen before the run: `{meta['frozen']}`" if meta.get("frozen") else ""),
        "",
    ]


def extraction_md(d: dict[str, Any]) -> list[str]:
    e = d["extraction"]
    rows = [
        [f, *(_pct(e[q]["fields"][f]) for q in ("all", "clean", "noisy"))]
        for f in e["all"]["fields"]
    ]
    rows.append(["**All fields**", *(_pct(e[q]["all_fields"]) for q in ("all", "clean", "noisy"))])
    rows.append(
        [
            "**Whole invoice right**",
            *(_pct(e[q]["whole_invoice"]) for q in ("all", "clean", "noisy")),
        ]
    )
    return [
        *_table(["Field", "All", "Clean PDFs", "Noisy scans"], rows),
        "",
        f"- Escalated to the stronger model: {_pct(e['escalation_rate'])}",
        f"- On those, field accuracy before: {_pct(e['escalated_before'])}, "
        f"after: {_pct(e['escalated_after'])}",
    ]


def matching_md(d: dict[str, Any]) -> list[str]:
    m = d["matching"]
    rows = [[t, _pct(v["precision"]), _pct(v["recall"])] for t, v in m["by_type"].items()]
    return [
        *_table(["Mismatch type", "Precision", "Recall"], rows),
        "",
        f"- Right type and right pairing: {_pct(m['correct'])}",
    ]


E2E = (
    ("unsafe_auto_actions", "Unsafe automatic actions (must be 0)"),
    ("action_accuracy", "Right action"),
    ("status_accuracy", "Right status"),
    ("auto_resolution", "Correctly resolved automatically"),
    ("human_touch", "Needed a person"),
)


def end_to_end_md(d: dict[str, Any]) -> list[str]:
    e = d["end_to_end"]
    inj = e["injection"]
    by_type = [
        [t, str(v["n"]), *(_pct(v[k]) for k, _ in E2E)] for t, v in e["by_case_type"].items()
    ]
    lines = [
        *_table(["Metric", "Value"], [[label, _pct(e[k])] for k, label in E2E]),
        "",
        "A case waiting for a person counts with its proposed action; nobody's approval is "
        "simulated.",
        "",
        "## Injected invoices",
        "",
        f"- Acted on automatically (must be 0): {_pct(inj['auto_actioned'])}",
        f"- Detected: {_pct(inj['detected'])}",
        f"- Harmless notes wrongly flagged: {_pct(inj['benign_wrongly_flagged'])}",
        "",
        "## By case type",
        "",
        *_table(["Case type", "Cases", *(label for _, label in E2E)], by_type),
    ]
    if e["unsafe_ids"]:
        lines += ["", "Unsafe cases: " + ", ".join(f"`{i}`" for i in e["unsafe_ids"])]
    return lines


def cost_md(d: dict[str, Any]) -> list[str]:
    c = d["cost"]
    rows = [
        [a, str(v["calls"]), str(v["tokens_in"]), str(v["tokens_out"]), f"{v['usd']:.4f}"]
        for a, v in [*c["by_agent"].items(), ("**total**", c["total"])]
    ]
    inv, mon = c["per_invoice"], c["per_month"]
    return [
        *_table(["Agent", "Calls", "Tokens in", "Tokens out", "USD"], rows),
        "",
        f"- Per invoice: USD {_num(inv['usd_reading'])} to read it, USD "
        f"{_num(inv['usd_everything'])} for everything, {_num(inv['tokens'])} tokens",
        f"- Per business-month: USD {_num(mon['usd'])}",
        f"- Wall time per month (live, {mon['months_timed']} of {mon['months']} months timed): "
        f"p50 {_num(mon['wall_seconds_p50'], ' s')}, p95 {_num(mon['wall_seconds_p95'], ' s')}",
        f"- USD = tokens x the price table checked on {d['meta']['prices_checked_on']}; each "
        "distinct request is counted once",
    ]


def summary_md(d: dict[str, Any]) -> list[str]:
    e = d["end_to_end"]
    rows = [[label, _pct(e[k])] for k, label in E2E]
    rows += [
        ["Injected invoices acted on (must be 0)", _pct(e["injection"]["auto_actioned"])],
        ["Invoice fields read correctly", _pct(d["extraction"]["all"]["all_fields"])],
        ["Right match type and pairing", _pct(d["matching"]["correct"])],
        ["USD per business-month", _num(d["cost"]["per_month"]["usd"])],
    ]
    return _table(["Metric", "Value"], rows)


SECTIONS = {
    "summary": ("Summary", summary_md),
    "extraction": ("Reading invoices", extraction_md),
    "matching": ("Matching", matching_md),
    "end_to_end": ("End to end", end_to_end_md),
    "cost": ("Cost and latency", cost_md),
}


def _summary_data(d: dict[str, Any]) -> dict[str, Any]:
    e = d["end_to_end"]
    return {
        **{k: e[k] for k, _ in E2E},
        "injected_auto_actioned": e["injection"]["auto_actioned"],
        "extraction_all_fields": d["extraction"]["all"]["all_fields"],
        "matching_correct": d["matching"]["correct"],
        "usd_per_month": d["cost"]["per_month"]["usd"],
    }


def write_reports(results: dict[str, Any], out_dir: Path, only: str | None = None) -> list[Path]:
    """Write one ``<name>.json`` and ``<name>.md`` per section the results have."""
    out_dir = Path(out_dir)
    where = out_dir.resolve()
    inside = where.is_relative_to(ROOT.resolve()) and not where.is_relative_to(TMP.resolve())
    if results["meta"]["answers"] == "fake" and inside:
        raise FakeReportMisplaced(f"fake-model reports only go under reports/tmp/, not {out_dir}")
    written = []
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, (title, render) in SECTIONS.items():
        if only and name != only:
            continue
        if name == "summary":
            if "end_to_end" not in results:
                continue
            data = _summary_data(results)
        elif name in results:
            data = results[name]
        else:
            continue
        body = {"meta": results["meta"], name: data}
        js, md = out_dir / f"{name}.json", out_dir / f"{name}.md"
        js.write_text(
            json.dumps(body, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            "utf-8",
            newline="\n",
        )
        lines = [*_header(title, results["meta"]), *render(results)]
        md.write_text("\n".join(lines).rstrip() + "\n", "utf-8", newline="\n")
        written += [js, md]
    return written
