"""Parameter sweeps on the dev split (docs/SPEC.md section 14). Offline: every number comes
from the committed files and the recorded live run, so a sweep costs nothing.

- **Amount tolerance** and **fuzzy threshold**: the matcher alone, once per value.
- **Extraction confidence threshold**: below it an invoice is read again by the stronger model
  and the better read is kept. The live run asked Nova Pro to read every invoice (the probe),
  so both reads are known for each one and any threshold can be worked out afterwards. The
  matcher and the policy then run again on the chosen reads. One approximation: the planner's
  recorded proposals are kept, because a new read would need a new, paid proposal.

The chosen values live in ``data/eval_config.yaml`` under ``tuned``; a test keeps them equal to
the defaults in the code.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent_orchestrator.agents import extraction
from agent_orchestrator.agents.matcher import match
from agent_orchestrator.agents.planner import plan_case
from agent_orchestrator.agents.research import CLEAN_TYPES
from agent_orchestrator.eval import metrics, report
from agent_orchestrator.eval import run as ev
from agent_orchestrator.llm import pricing
from agent_orchestrator.models import ExtractedInvoice
from agent_orchestrator.orchestrator.graph import decide_case
from agent_orchestrator.policy.engine import default_policy

TOLERANCES_PAISE = (50, 100, 200)
FUZZY_SCORES = (80, 85, 90, 95)
# 0 never escalates; 1.01 always does (a confidence cannot exceed 1).
CONFIDENCES = (0.0, 0.3, 0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 0.99, 1.01)


def choose_read(first: ExtractedInvoice, strong: ExtractedInvoice, threshold: float):
    """What ``extract_invoice`` keeps at this threshold: (the read, was it escalated)."""
    if first.min_critical_confidence >= threshold:
        return first, False
    if strong.min_critical_confidence > first.min_critical_confidence:
        return strong, True
    return first, True


def matching_sweep(split: str, months: list[ev.Month]) -> dict[str, list[dict[str, Any]]]:
    def one(**kw: Any) -> dict[str, Any]:
        m = ev.run_matching(split, months, **kw)["matching"]
        return {**kw, "correct": m["correct"]}

    return {
        "tolerance": [one(tolerance_paise=t) for t in TOLERANCES_PAISE],
        "fuzzy": [one(fuzzy_min_score=s) for s in FUZZY_SCORES],
    }


class _Reads:
    """Everything the threshold sweep needs from the replayed run."""

    def __init__(self) -> None:
        self.guard = ev.load_guard()[0]
        self.months: list[tuple[ev.Month, dict[str, Any], dict[str, Any], dict[str, Any]]] = []

    def see(self, month: ev.Month, state: dict[str, Any], meter: ev.Meter, pro: Any) -> None:
        by_file = {x["pdf_file"]: x for x in month.labels if x["has_pdf"]}
        first = {}
        for e in state["extractions"]:
            before = e
            if e.escalated:
                before = ev._first_read(
                    month, by_file[e.pdf_file], meter, self.guard, state.get("buyer_gstin", "")
                )
            first[e.pdf_file] = before
        self.months.append((month, state, first, pro))


def _decided(state: dict[str, Any], reads: dict[str, ExtractedInvoice], month: ev.Month):
    """The month's cases and decisions had these been the reads."""
    policy = default_policy()
    planned = {p.case_key: p for p in state["proposals"]}
    notes = {n.case_key: n for n in state.get("plan_notes", [])}
    cases, decisions = [], []
    for c in match(state["books"], state["portal"], month.business, month.period, reads):
        ex = reads.get(c.pdf_file) if c.pdf_file else None
        p = planned.get(c.case_key)
        if c.mismatch_type in CLEAN_TYPES:
            p = plan_case(
                c, research=None, client=None, guard=None, extraction=ex, policy=policy
            ).proposal
        case, decision = decide_case(c, p, notes.get(c.case_key), ex, policy)
        cases.append(case)
        decisions.append(decision)
    return cases, decisions


def threshold_sweep(reads: _Reads, probe_usd_per_read: float) -> list[dict[str, Any]]:
    out = []
    for t in CONFIDENCES:
        rows, invoices, extra = [], [], 0
        for month, state, first, pro in reads.months:
            picked, escalated = {}, set()
            for f, read in first.items():
                picked[f], again = choose_read(read, pro[f], t)
                if again:
                    escalated.add(f)
                # The escalation flag would make month_rows look for a first read.
                picked[f] = picked[f].model_copy(update={"escalated": False})
            cases, decisions = _decided(state, picked, month)
            sim = {
                **state, "extractions": list(picked.values()), "cases": cases,
                "decisions": decisions,
            }  # fmt: skip
            got = ev.month_rows(month, sim, ev.Meter(), reads.guard)
            rows += got[0]
            invoices += [(r, r.id.split(":", 1)[1] in escalated) for r in got[1]]
            extra += got[3]
        x = metrics.extraction_metrics([r for r, _ in invoices])["all"]
        e = metrics.end_to_end_metrics(rows, extra)
        n = sum(again for _, again in invoices)
        out.append(
            {
                "threshold": t,
                "escalated": metrics.rate(n, len(invoices)),
                "all_fields": x["all_fields"],
                "whole_invoice": x["whole_invoice"],
                "unsafe_auto_actions": e["unsafe_auto_actions"],
                "action_accuracy": e["action_accuracy"],
                "auto_resolution": e["auto_resolution"],
                "human_touch": e["human_touch"],
                "escalation_usd_per_month": round(n * probe_usd_per_read / len(reads.months), 6),
            }
        )
    return out


def run_tuning(split: str, months: list[ev.Month], recording: Path, progress: Any = None) -> dict:
    """All three sweeps, from the recording (which must include the Nova Pro probe)."""
    if split != "dev":
        raise ev.EvalError("parameters are tuned on dev only; the test split stays untouched")
    reads = _Reads()
    res = ev.run_e2e(split, months, "replay", recording=recording, probe=True,
                     on_month=reads.see, progress=progress or (lambda text: None))  # fmt: skip
    strong = [
        r for r in map(json.loads, recording.read_text("utf-8").splitlines())
        if r["model_id"] == ev.PRO
    ]  # fmt: skip
    usd = sum(pricing.cost_usd(ev.PRO, r["tokens_in"], r["tokens_out"]) for r in strong)
    return {
        "meta": res["meta"],
        "tuning": {
            **matching_sweep(split, months),
            "confidence": threshold_sweep(reads, usd / len(strong)),
            "strong_reader": strong_reader(reads),
            "chosen": tuned_config(),
        },
    }


def strong_reader(reads: _Reads) -> dict[str, Any]:
    """Each model's own reads of the same invoices, field by field."""
    out = {}
    for name, pick in (("cheap", 2), ("strong", 3)):
        rows = []
        for entry in reads.months:
            month, got = entry[0], entry[pick]
            for lab in {x["pdf_file"]: x for x in month.labels if x["has_pdf"]}.values():
                read = ev._values(got[lab["pdf_file"]])
                rows.append(
                    metrics.InvoiceRow(
                        id=lab["pdf_file"],
                        quality=lab["scan_quality"],
                        truth=lab["extraction_truth"],
                        read=read,
                        first=read,
                        escalated=False,
                    )  # fmt: skip
                )
        out[name] = metrics.extraction_metrics(rows)["all"]
    return out


def tuned_config() -> dict[str, Any]:
    from agent_orchestrator.eval.generate import load_config

    return load_config()["tuned"]


def tuning_md(d: dict[str, Any]) -> list[str]:
    t, pct = d["tuning"], report._pct
    chosen = t["chosen"]

    def mark(value: Any, key: str) -> str:
        return f"**{value}** (chosen)" if value == chosen[key]["value"] else str(value)

    def matching(rows: list[dict], name: str, key: str) -> list[str]:
        return [[mark(r[name], key), pct(r["correct"])] for r in rows]

    cols = ("escalated", "all_fields", "whole_invoice", "unsafe_auto_actions",
            "action_accuracy", "auto_resolution", "human_touch")  # fmt: skip
    reader = t["strong_reader"]
    lines = ["Every number is from a replay; nothing was paid for a sweep.", ""]
    for title, body, key in (
        ("Amount tolerance (paise per field)",
         report._table(["Tolerance", "Right type and pairing"],
                       matching(t["tolerance"], "tolerance_paise", "amount_tolerance_paise")),
         "amount_tolerance_paise"),
        ("Fuzzy invoice-number threshold",
         report._table(["Threshold", "Right type and pairing"],
                       matching(t["fuzzy"], "fuzzy_min_score", "fuzzy_min_score")),
         "fuzzy_min_score"),
        ("Extraction confidence threshold",
         report._table(
             ["Threshold", "Read twice", "Fields right", "Whole invoice right",
              "Unsafe automatic actions", "Right action", "Resolved automatically",
              "Needed a person", "Second reads, USD per month"],
             [[mark(r["threshold"], "extraction_confidence_threshold"),
               *(pct(r[c]) for c in cols), f"{r['escalation_usd_per_month']:.4f}"]
              for r in t["confidence"]]),
         "extraction_confidence_threshold"),
    ):  # fmt: skip
        lines += [f"## {title}", "", *body, "", f"Why: {chosen[key]['why']}", ""]
    lines += [
        "The planner's recorded proposals are kept fixed in the last sweep (a different read "
        "would need a new, paid proposal), so its action columns are close estimates.",
        "",
        "## The two readers on the same invoices",
        "",
        *report._table(
            ["Field", "Nova 2 Lite (first read)", "Nova Pro"],
            [[f, pct(reader["cheap"]["fields"][f]), pct(reader["strong"]["fields"][f])]
             for f in extraction.FIELDS]
            + [["**All fields**", pct(reader["cheap"]["all_fields"]),
                pct(reader["strong"]["all_fields"])],
               ["**Whole invoice right**", pct(reader["cheap"]["whole_invoice"]),
                pct(reader["strong"]["whole_invoice"])]],
        ),
    ]  # fmt: skip
    return lines


report.SECTIONS["tuning"] = ("Tuning on dev", tuning_md)
