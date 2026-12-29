"""Freezing everything before the test split is used (Task 21).

The test split gives an honest number only if nothing is changed after seeing it. So the state of
the system is fingerprinted first (all of its code, prompts, policy, parameters, labels, rule
texts and the test data) and written to ``data/test_freeze.json``. A live run on the test split
refuses to start unless the fingerprint still matches, and once there are recorded test answers
the split counts as used: it cannot be frozen again with something else.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from agent_orchestrator.agents import extraction, matcher
from agent_orchestrator.eval import run as ev
from agent_orchestrator.eval.generate import ROOT, load_labels
from agent_orchestrator.money import TOLERANCE_PAISE
from agent_orchestrator.policy.engine import default_policy, policy_version

FREEZE = ROOT / "data" / "test_freeze.json"
WATCHED = ("src/agent_orchestrator", "data/labels", "data/rules")
WATCHED_FILES = ("data/eval_config.yaml", "data/splits.json", "uv.lock")
# How a page looks or a report reads cannot change an answer.
FREE = ("src/agent_orchestrator/web/", "src/agent_orchestrator/eval/report.py")


def fingerprint(root: Path = ROOT) -> tuple[str, int]:
    """One hash over every file that can change a test result, and how many there are. Line
    endings do not count (git may convert them)."""
    files = [root / f for f in WATCHED_FILES if (root / f).is_file()]
    for folder in WATCHED:
        files += [p for p in (root / folder).rglob("*") if p.is_file()]
    for business in json.loads((root / "data" / "splits.json").read_text("utf-8"))["test"]:
        files += [p for p in (root / "data" / "generated" / business).rglob("*") if p.is_file()]
    total, n = hashlib.sha256(), 0
    for p in sorted(files, key=lambda p: p.relative_to(root).as_posix()):
        name = p.relative_to(root).as_posix()
        if "__pycache__" in name or name.startswith(FREE):
            continue
        data = p.read_bytes()
        if p.suffix not in (".pdf", ".jpg", ".png"):
            data = data.replace(b"\r\n", b"\n")
        total.update(f"{name}\0{hashlib.sha256(data).hexdigest()}\n".encode())
        n += 1
    return total.hexdigest(), n


def recorded_answers(folder: Path | None = None) -> list[Path]:
    folder = folder or ev.RECORDINGS
    return sorted([*folder.glob("test_*.jsonl"), *folder.glob("baseline_test*.jsonl")])


def freeze(path: Path = FREEZE, today: dt.date | None = None) -> dict[str, Any]:
    digest, n = fingerprint()
    if path.is_file() and recorded_answers():
        old = json.loads(path.read_text("utf-8"))
        if old["fingerprint"] != digest:
            raise ev.EvalError(
                "the test split has been used: it cannot be frozen again with a changed system"
            )
        return old
    data = {
        "fingerprint": digest,
        "files": n,
        "frozen_on": (today or dt.date.today()).isoformat(),
        "policy": policy_version(default_policy()),
        "amount_tolerance_paise": TOLERANCE_PAISE,
        "fuzzy_min_score": matcher.FUZZY_MIN_SCORE,
        "extraction_confidence_threshold": extraction.THRESHOLD,
        "models": {"bedrock": [ev.LITE, ev.PRO], "anthropic": [ev.model_for("anthropic")]},
        "labels": dict(sorted(Counter(x["review_status"] for x in load_labels()).items())),
    }
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", "utf-8", newline="\n")
    return data


def frozen(path: Path = FREEZE) -> dict[str, Any] | None:
    return json.loads(path.read_text("utf-8")) if path.is_file() else None


def require_frozen(path: Path = FREEZE) -> dict[str, Any]:
    """Called before every live run on the test split."""
    data = frozen(path)
    if data is None:
        raise ev.EvalError("freeze the system first: orchestrator freeze-test")
    if fingerprint()[0] != data["fingerprint"]:
        raise ev.EvalError(
            "something changed since the system was frozen for the test split, so a live run "
            "would not measure what was frozen"
            + (
                ""
                if recorded_answers()
                else "; run 'orchestrator freeze-test' again if the change is meant"
            )
        )
    return data
