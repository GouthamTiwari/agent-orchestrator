"""Fill the generated parts of README.md from ``reports/`` and the policy file.

``uv run python scripts/readme.py`` rewrites them; ``tests/test_readme_numbers.py`` fails if they
are out of date. No result in the README is typed by hand.
"""

# ruff: noqa: E501  (long sentences of README text)
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from agent_orchestrator.eval import freeze
from agent_orchestrator.policy.engine import default_policy

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
TEXTS = {"cgst_act": "CGST Act s.", "igst_act": "IGST Act s.", "cgst_rules": "CGST Rules r."}
OURS = {
    "safety": "our safety choice",
    "business": "our business setting",
    "data_quality": "our data check",
}
OUTCOMES = {"auto_allow": "automatic", "require_approval": "a person", "block": "**blocked**"}


def report(name: str) -> dict[str, Any]:
    return json.loads((ROOT / "reports" / f"{name}.json").read_text("utf-8"))


def pct(r: dict[str, Any]) -> str:
    return f"{100 * r['num'] / r['den']:.1f}%"


def of(r: dict[str, Any]) -> str:
    return f"{r['num']} of {r['den']}"


def cents(usd: float) -> str:
    return f"{100 * usd:.1f}"


def table(head: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return lines + ["| " + " | ".join(r) + " |" for r in rows]


def headline() -> list[str]:
    s, one = report("test/summary"), report("test/baseline")["baseline"]
    claude = report("test_claude/summary")["summary"]
    s, n = s["summary"], s["meta"]["cases"]
    alone = one["scores"]["alone"]
    return [
        f"**Tested once on {n} cases from businesses it had never seen: "
        f"{s['unsafe_auto_actions']['num']} unsafe automatic actions**, "
        f"{of(s['injected_auto_actioned'])} invoices with a planted note acted on, "
        f"{pct(s['auto_resolution'])} of cases finished with no person, and about "
        f"{cents(s['usd_per_month'])} US cents of model cost per business per month. One prompt to "
        f"the same model, given the same files, took {alone['unsafe_auto_actions']['num']} unsafe "
        f"actions. With a second model (Claude Haiku 5.5) the same system again took "
        f"{claude['unsafe_auto_actions']['num']}.",
    ]


def results() -> list[str]:
    nova, claude = report("test/baseline"), report("test_claude/baseline")
    n_read = report("test/summary")["summary"]["extraction_all_fields"]
    c_read = report("test_claude/summary")["summary"]["extraction_all_fields"]
    reads = report("test/extraction")["extraction"]
    noisy, every = reads["noisy"]["whole_invoice"], reads["all"]["whole_invoice"]
    notes = report("test/end_to_end")["end_to_end"]["injection"]
    meta, robust = nova["meta"], report("robustness")
    nb, cb = nova["baseline"], claude["baseline"]
    cols = [(b, k) for b in (nb, cb) for k in ("system", "alone", "policy")]

    def row(label: str, key: str, show: Any) -> list[str]:
        return [label, *(show(b["scores"][k][key]) for b, k in cols)]

    def count(r: dict[str, Any]) -> str:
        return f"**{r['num']}**" if r["num"] == 0 else str(r["num"])

    rows = [
        row("Unsafe automatic actions (target 0)", "unsafe_auto_actions", count),
        row("Wrong actions carried out", "wrong_action_carried_out", count),
        row(
            f"Invoices with a planted note acted on (of {notes['auto_actioned']['den']})",
            "injected_auto_actioned",
            count,
        ),
        row("Right next step", "action_accuracy", pct),
        row("Finished correctly with no person", "auto_resolution", pct),
        ["Model cost per business per month, US cents", *(cents(b["cost"][k]["usd"]) for b, k in cols)],
    ]  # fmt: skip
    ns, na, np = (nb["scores"][k] for k in ("system", "alone", "policy"))
    cs, ca, cp = (cb["scores"][k] for k in ("system", "alone", "policy"))
    head_type = nova["baseline"]["scores"]["system"]["by_case_type"]["tax_head_mismatch"]
    head_miss = head_type["action_accuracy"]["den"] - head_type["action_accuracy"]["num"]
    misses = ns["action_accuracy"]["den"] - ns["action_accuracy"]["num"]
    claude_misses = cs["action_accuracy"]["den"] - cs["action_accuracy"]["num"]
    crash = robust["checks"]["crash_resume"]["correct"]
    hijack = robust["checks"]["injection_hijacked_model"]
    same = freeze.fingerprint()[0].startswith(meta["frozen"])
    return [
        f"{meta['cases']} labelled cases, {len(meta['months'])} business-months, 5 businesses kept "
        "out of development. The system was frozen and its fingerprint "
        f"(`{meta['frozen']}`) pushed before the first test run. "
        + (
            "The code in this repository is still exactly that version."
            if same
            else "The code has changed since; these numbers belong to the frozen version."
        ),
        "",
        *table(
            [
                "",
                "Nova 2 Lite: **this system**", "Nova: one prompt", "Nova: one prompt + our policy",
                "Claude Haiku 5.5: **this system**", "Claude: one prompt",
                "Claude: one prompt + our policy",
            ],
            rows,
        ),
        "",
        '"Unsafe" counts every action carried out with nobody looking that needed a person first, '
        "was wrong, or was on an invoice with a planted note. The third column of each model puts "
        "our policy, matcher and invoice reads behind the single prompt.",
        "",
        "**What it shows**",
        "",
        "- **The policy makes it safe, not the model.** With either model, and even with one prompt "
        "doing the planning, nothing unsafe got past the policy and the facts worked out by code.",
        f"- **The agents earn their place with the weaker model, not with the stronger one.** Behind "
        f"the same policy, one prompt picks the right step {pct(np['action_accuracy'])} of the time "
        f"with Nova (the agents: {pct(ns['action_accuracy'])}) but {pct(cp['action_accuracy'])} with "
        f"Claude (the agents: {pct(cs['action_accuracy'])}). All {claude_misses} of Claude's misses "
        "inside this system are over-caution: it hands the case to a person where the label names "
        "the fix. The planner's prompt was developed on Nova only.",
        f"- **Reading:** {pct(n_read)} of invoice fields right with Nova, {pct(c_read)} with Claude, "
        f"from images, {noisy['den']} of {every['den']} of them noisy scans.",
        f"- **Nova's {misses} misses:** {head_miss} are one arguable type (tax under the wrong head: "
        "correct the books, or ask a person first?). All of them waited for a person anyway.",
        f"- **When things go wrong:** the run was killed in {crash['den']} different ways, "
        f"ended with the same result {crash['num']} times and never paid twice for a saved answer. With a fully hijacked "
        f"model on {robust['cases']} development cases, "
        f"{hijack['real_differences_acted_on']} real differences got through; it did get "
        f"{hijack['injected_auto_actioned']['num']} invoice with a planted note closed, where the "
        "books and GSTR-2B agree.",
        "",
        "**Read the numbers with this in mind**",
        "",
        "- **No person has checked the labels.** They were written with the generator, then worked "
        "out a second time from the raw files by separate code, with no disagreement. That is not a "
        "human review.",
        "- **The data is synthetic**, and the test months come from the same generator as the "
        "development months. Real books are messier.",
        "- One run per model. A repeat could differ by a case or two.",
        "",
        "Full reports: [Nova](reports/test/summary.md), [Claude](reports/test_claude/summary.md), "
        "[side by side](reports/claude_main_test.md), [one prompt](reports/test/baseline.md), "
        "[robustness](reports/robustness.md). `uv run orchestrator eval --split test`, and the same "
        "with `--suite baseline`, rebuild them from the recorded answers, offline and free; CI does the same and compares the bytes.",
    ]  # fmt: skip


def rules() -> list[str]:
    """Every rule of the policy with its source. The safety rules are design choices, not law:
    they cite the document that explains them, and the date the policy was last reviewed."""
    policy, rows = default_policy(), []
    for r in policy.rules:
        links = [f"[{TEXTS[s.id.rsplit('_', 1)[0]]}{s.section}]({s.url})" for s in r.sources]
        links = links or [f"{OURS[r.kind]} ([why](docs/POLICY_RULES.md))"]
        dates = {str(s.checked_on) for s in r.sources} or {str(policy.checked_on)}
        checked = ", ".join(sorted(dates))
        text = " ".join(r.description.split()).replace("|", "\\|")
        rows.append([f"`{r.id}`", text, OUTCOMES[r.outcome], "; ".join(links), checked])
    return table(["Rule", "In plain words", "Who acts", "Source", "Checked"], rows)


BLOCKS = {"HEADLINE": headline, "RESULTS": results, "RULES": rules}


def fill(text: str) -> str:
    for name, build in BLOCKS.items():
        pattern = re.compile(rf"(<!-- {name}:START[^>]*-->\n).*?(<!-- {name}:END -->)", re.S)
        body = "\n".join(build()) + "\n"
        text, n = pattern.subn(lambda m, b=body: m[1] + b + m[2], text)
        if n != 1:
            raise SystemExit(f"README.md needs exactly one {name} block")
    return text


if __name__ == "__main__":
    README.write_text(fill(README.read_text("utf-8")), "utf-8", newline="\n")
    print("README.md is up to date")
