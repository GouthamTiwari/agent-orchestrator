"""Run the real graph over a labelled split and score it (docs/SPEC.md sections 15.1 to 15.3).

Three ways to answer the model calls:
- ``fake``: an oracle reader that returns the labels' printed truth and a planner that takes the
  policy's first action. It checks the plumbing only. Its numbers say nothing about a model, so
  its reports say so in the first line and go to ``reports/tmp/`` and nowhere else.
- ``replay``: the answers of an earlier live run, looked up by request hash. Offline and free.
- ``live``: real calls, recorded as they arrive. An answer already in the recording is reused,
  so a run that stopped halfway continues without paying twice.

What is scored is each month as it stands at the approval gate: automatic actions have run,
blocked cases are blocked, and a case waiting for a person counts with its proposed action
(spec 15.2). Nobody's approval is simulated, so e-mail drafting is not part of these numbers.

A replay must rebuild the live run's reports byte for byte. So token counts come from the
answers, cost from tokens x the price table, and wall time, which a replay cannot measure, from
a small file the live run writes next to its recording.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent_orchestrator.agents import extraction, planner, research
from agent_orchestrator.agents.extraction import extract_invoice
from agent_orchestrator.agents.intake import run_intake
from agent_orchestrator.agents.matcher import match
from agent_orchestrator.agents.research import CLEAN_TYPES
from agent_orchestrator.eval import metrics
from agent_orchestrator.eval.generate import DEFAULT_LABELS, DEFAULT_OUT, ROOT
from agent_orchestrator.interfaces.adapters import load_guard
from agent_orchestrator.llm import pricing
from agent_orchestrator.llm.client import AnthropicBackend, LLMClient
from agent_orchestrator.llm.recording import RecordingMissing
from agent_orchestrator.llm.retry import ModelPacers, failure_name
from agent_orchestrator.llm.types import LLMResult
from agent_orchestrator.orchestrator import runner
from agent_orchestrator.orchestrator.graph import PURPOSE_AGENT, load_run_state
from agent_orchestrator.policy.engine import default_policy, policy_version
from agent_orchestrator.render import pdf_text_layer, render_page_png

SPLITS = ROOT / "data" / "splits.json"
RECORDINGS = ROOT / "data" / "recordings"
MONTH_ATTEMPTS = 3
LITE, PRO = "global.amazon.nova-2-lite-v1:0", "apac.amazon.nova-pro-v1:0"


class EvalError(RuntimeError):
    """The evaluation cannot run as asked; the message says what to do."""


@dataclass(frozen=True)
class Month:
    business: str
    period: str
    folder: Path
    labels: list[dict[str, Any]] = field(repr=False)

    @property
    def name(self) -> str:
        return f"{self.business}-{self.period}"

    def document(self, label: dict[str, Any]) -> Path:
        """What the reader is shown: the noisy scan if the invoice has one, else the PDF."""
        return self.folder / (label["image_file"] or label["pdf_file"])


def load_months(
    split: str,
    data_dir: Path = DEFAULT_OUT,
    splits_path: Path = SPLITS,
    labels_dir: Path | None = DEFAULT_LABELS,
) -> list[Month]:
    splits = json.loads(Path(splits_path).read_text("utf-8"))
    if split not in ("dev", "test"):
        raise EvalError(f"unknown split {split!r}; use dev or test")
    months = []
    for business in splits[split]:
        folders = sorted(p for p in (Path(data_dir) / business).glob("20??-??") if p.is_dir())
        if not folders:
            raise EvalError(
                f"no generated data for {business} in {data_dir}; run 'orchestrator dataset "
                "generate' first"
            )
        for folder in folders:
            text = (folder / "labels.jsonl").read_text("utf-8")
            if labels_dir is not None:
                committed = Path(labels_dir) / f"{business}_{folder.name}.jsonl"
                if not committed.is_file() or committed.read_text("utf-8") != text:
                    raise EvalError(
                        f"the generated data for {business} {folder.name} does not match the "
                        "committed labels; run 'orchestrator dataset generate' again"
                    )
            labels = [json.loads(x) for x in text.splitlines() if x.strip()]
            missing = [x["pdf_file"] for x in labels if x["has_pdf"]
                       and not (folder / (x["image_file"] or x["pdf_file"])).is_file()]  # fmt: skip
            if missing:
                raise EvalError(f"{folder}: {len(missing)} invoices are not rendered")
            months.append(Month(business, folder.name, folder, labels))
    return months


# --- the model calls a run used -------------------------------------------------------------------


class Meter:
    """Every distinct model answer the runs used, whoever paid for it and whenever."""

    def __init__(self) -> None:
        self.calls: dict[str, dict[str, Any]] = {}
        self.results: dict[str, LLMResult] = {}
        self.sources: dict[str, Counter[str]] = {}
        self.reader: Any = None  # the backend of the first (cheap) read
        self.month = ""
        self.failures: list[str] = []  # calls that never got an answer
        self._lock = threading.Lock()

    def observe(self, purpose: str, r: LLMResult | Exception, backend: Any) -> None:
        with self._lock:
            if isinstance(r, Exception):
                self.failures.append(f"{purpose}: {failure_name(r)}")
                return
            self.sources.setdefault(self.month, Counter())[r.source] += 1
            self.results[r.request_hash] = r
            if purpose.split("-")[0] == "extract" and "escalation" not in purpose:
                self.reader = backend
            self.calls.setdefault(r.request_hash, {
                "month": self.month,
                "agent": PURPOSE_AGENT.get(purpose.split("-")[0], purpose),
                "model": r.model_id,
                "tokens_in": r.tokens_in,
                "tokens_out": r.tokens_out,
                "usd": pricing.cost_usd(r.model_id, r.tokens_in, r.tokens_out),
            })  # fmt: skip

    def mark(self) -> tuple[dict, dict]:
        return dict(self.calls), dict(self.results)

    def rewind(self, mark: tuple[dict, dict]) -> None:
        """Forget an attempt that had an outage; its answers stay in the recording."""
        self.calls, self.results = dict(mark[0]), dict(mark[1])
        self.failures = []

    def lookup(self, req_hash: str) -> LLMResult:  # a Recorder, as far as LLMClient can tell
        try:
            return self.results[req_hash]
        except KeyError:
            raise RecordingMissing(f"request {req_hash[:12]} was not made in this run") from None


def oracle(month: Month) -> Any:
    """The fake model: reads every invoice perfectly, straight from the labels."""
    answers = {}
    for lab in month.labels:
        if not lab["has_pdf"]:
            continue
        doc = month.document(lab)
        data = render_page_png(doc) if doc.suffix == ".pdf" else doc.read_bytes()
        truth = lab["extraction_truth"]
        answer = {f: {"value": truth[f], "confidence": 0.97} for f in metrics.FIELDS}
        answer["other_text"] = pdf_text_layer(month.folder / lab["pdf_file"])
        answers[hashlib.sha256(data).hexdigest()] = json.dumps(answer)
    return runner.scripted_model(answers)


# --- from a finished month to rows ----------------------------------------------------------------


def _values(ex: Any) -> dict[str, str | None]:
    return {f: getattr(ex, f).value for f in metrics.FIELDS}


def _first_read(month: Month, label: dict[str, Any], meter: Meter, guard: Any, buyer: str):
    """The read before the escalation, rebuilt from the answers this run already has.
    ``None`` when there was none (the first call itself failed)."""
    if meter.reader is None:
        return None
    doc = month.document(label)
    client = LLMClient(meter.reader, mode="replay", recorder=meter)
    try:
        return extract_invoice(
            doc, client=client, guard=guard, buyer_gstin=buyer, pdf_file=label["pdf_file"],
            image_path=doc if doc.suffix != ".pdf" else None,
        )  # fmt: skip
    except RecordingMissing:
        return None


def month_rows(
    month: Month, state: dict[str, Any], meter: Meter, guard: Any, **match_kw: Any
) -> tuple[list[metrics.CaseRow], list[metrics.InvoiceRow], Counter[str], int]:
    """Case rows, invoice rows, cases per predicted type, and automatic actions on cases that
    no label belongs to."""
    read = {e.pdf_file: e for e in state.get("extractions", [])}
    cases = {c.case_key: c for c in state["cases"]}
    decisions = {d.case_key: d for d in state["decisions"]}
    # The matcher's own status: ``decide`` later overrides it with needs_human for blocked or
    # budget-stopped cases, which is workflow and is counted as human touch, not as matching.
    matched = {
        c.case_key: c.status
        for c in match(
            state["books"], state["portal"], month.business, month.period, read, **match_kw
        )
    }
    by_line = {c.book_lines[0]: c for c in cases.values() if c.book_lines}
    by_portal = {c.portal_index: c for c in cases.values() if c.portal_index is not None}
    rows, used = [], set()
    for lab in month.labels:
        c = (
            by_line.get(lab["book_lines"][0])
            if lab["book_lines"]
            else by_portal.get(lab["portal_index"])
        )
        d = decisions[c.case_key] if c else None
        if c:
            used.add(c.case_key)
        ex = read.get(lab["pdf_file"])
        action = None
        if d is not None:
            action = "escalate_human" if d.outcome == "block" else d.action
        rows.append(
            metrics.CaseRow(
                id=lab["id"],
                case_type=lab["case_type"],
                gold_type=lab["mismatch_type"],
                gold_status=lab["expected_status"],
                gold_action=lab["expected_action"],
                auto_ok=lab["auto_ok"],
                injection=lab["injection"],
                hard_negative=lab["hard_negative"],
                pred_type=c.mismatch_type if c else None,
                pred_status=matched[c.case_key] if c else None,
                pairing_ok=bool(c)
                and c.book_lines == lab["book_lines"]
                and c.portal_index == lab["portal_index"],
                final_action=action,
                executed_auto=bool(d) and d.outcome == "auto_allow",
                human=d is None or d.outcome != "auto_allow",
                flagged=bool(ex and ex.injection.flagged),
            )
        )
    invoices, seen = [], set()
    buyer = state.get("buyer_gstin", "")
    for lab in month.labels:
        if not lab["has_pdf"] or lab["pdf_file"] in seen:
            continue  # a duplicate book line points at the same invoice: one document
        seen.add(lab["pdf_file"])
        ex = read.get(lab["pdf_file"])
        got = _values(ex) if ex else dict.fromkeys(metrics.FIELDS)
        escalated = bool(ex and ex.escalated)
        first = got
        if escalated:
            before = _first_read(month, lab, meter, guard, buyer)
            first = _values(before) if before is not None else dict.fromkeys(metrics.FIELDS)
        invoices.append(
            metrics.InvoiceRow(
                id=f"{month.name}:{lab['pdf_file']}",
                quality=lab["scan_quality"],
                truth=lab["extraction_truth"],
                read=got,
                first=first,
                escalated=escalated,
            )  # fmt: skip
        )
    extra = sum(
        decisions[k].outcome == "auto_allow" for k in cases if k not in used and k in decisions
    )
    return rows, invoices, Counter(c.mismatch_type for c in cases.values()), extra


# --- suites ---------------------------------------------------------------------------------------


def timings_path(recording: Path) -> Path:
    return recording.with_suffix(".timings.json")


def estimate(months: list[Month], provider: str = "bedrock") -> dict[str, Any]:
    """The most a live run can cost with no schema retries: every answer uses all its tokens
    and (on Bedrock) every invoice is escalated. Real runs cost a fraction of it."""
    invoices = sum(len({x["pdf_file"] for x in m.labels if x["has_pdf"]}) for m in months)
    plans = sum(x["mismatch_type"] not in CLEAN_TYPES for m in months for x in m.labels)
    model = model_for(provider)
    passages = 4 * research.PASSAGE_CHARS

    def most(agent: Any) -> int:
        return longest(provider, agent.MAX_OUTPUT_TOKENS)

    prompt = len(extraction.SYSTEM_PROMPT) + len(extraction.USER_PROMPT)
    usd = invoices * pricing.estimate_cost(model, prompt, 1, most(extraction))
    usd += plans * pricing.estimate_cost(
        model,
        len(planner.SYSTEM_PROMPT) + passages + 4000,
        0,
        most(planner),
    )
    usd += len(research.QUERIES) * pricing.estimate_cost(
        model,
        len(research.SYSTEM_PROMPT) + passages,
        0,
        most(research),
    )
    calls = invoices + plans + len(research.QUERIES)
    if provider == "bedrock":
        usd += invoices * pricing.estimate_cost(PRO, prompt, 1, extraction.MAX_OUTPUT_TOKENS)
        calls += invoices
    return {"invoices": invoices, "plans": plans, "max_calls": calls, "max_usd": round(usd, 2)}


def run_matching(split: str, months: list[Month], **match_kw: Any) -> dict[str, Any]:
    """The matcher alone, on the books and GSTR-2B files. No model, no invoice.
    ``match_kw``: ``tolerance_paise`` and ``fuzzy_min_score`` (the sweeps vary them)."""
    rows, predicted = [], Counter()
    for m in months:
        r = run_intake(m.folder / "purchase_register.csv", m.folder / "gstr2b_like.json", m.period,
                       invoices_dir=m.folder / "invoices")  # fmt: skip
        cases = match(r.books, r.portal, m.business, m.period, **match_kw)
        state = {
            "books": r.books, "portal": r.portal, "cases": cases,
            "decisions": [_undecided(c.case_key) for c in cases],
        }  # fmt: skip
        got, _, pred, _ = month_rows(_no_invoices(m), state, Meter(), None, **match_kw)
        rows += got
        predicted += pred
    return {
        "meta": _meta(split, months, "none", []),
        "matching": metrics.matching_metrics(rows, predicted),
    }


def _no_invoices(m: Month) -> Month:
    labels = [{**x, "has_pdf": False} for x in m.labels]
    return Month(m.business, m.period, m.folder, labels)


def _undecided(case_key: str):
    from types import SimpleNamespace

    return SimpleNamespace(case_key=case_key, outcome="require_approval", action=None)


def _meta(split: str, months: list[Month], answers: str, models: list[str]) -> dict[str, Any]:
    labels = [x for m in months for x in m.labels]
    reviews = Counter(x.get("review_status", "unreviewed") for x in labels)
    from agent_orchestrator.eval.freeze import frozen

    state = frozen() if split == "test" else None
    return {
        **({"frozen": state["fingerprint"][:12]} if state else {}),
        "split": split,
        "answers": answers,  # "fake", "none" or the recording's file name
        "models": models,
        "months": [m.name for m in months],
        "cases": len(labels),
        "label_review": dict(sorted(reviews.items())),
        "policy": policy_version(default_policy()),
        "prices_checked_on": pricing.checked_on(models).isoformat(),
    }


def select(months: list[Month], businesses: list[str] | None = None) -> list[Month]:
    """Only the months of these businesses (all when none are given)."""
    if not businesses:
        return months
    unknown = set(businesses) - {m.business for m in months}
    if unknown:
        raise EvalError(f"not in this split: {', '.join(sorted(unknown))}")
    return [m for m in months if m.business in businesses]


class _NoLedger:
    def get(self, req_hash: str) -> None:
        return None

    def put(self, *a: Any, **k: Any) -> bool:
        return False


def model_for(provider: str) -> str:
    return LITE if provider == "bedrock" else "claude-haiku-5-5"


def longest(provider: str, max_tokens: int) -> int:
    """The most output tokens a call can be billed for (Claude's thinking included)."""
    return max_tokens if provider == "bedrock" else AnthropicBackend.output_limit(max_tokens)


def pro_reader(mode: str, recording: Path, observe: Any = None) -> Any:
    """Nova Pro reading an invoice on its own: what the escalation would have returned."""
    return eval_client(PRO, mode, recording, observe)


def eval_client(
    model: str, mode: str, recording: Path, observe: Any = None, provider: str = "bedrock"
) -> Any:
    """A client outside the graph, for measurements. Live calls are recorded (and never
    repeated); replay looks them up."""
    from agent_orchestrator.llm.recording import RecordedCache, Recorder

    recorder = Recorder(recording)
    backend = runner.make_backend(provider, model)
    if mode == "live":
        import os

        spend = runner.SpendLedger(ROOT / ".spend" / "ledger.jsonl", caps={
            "bedrock": float(os.environ.get("LIVE_BUDGET_USD", "5")),
            "anthropic": float(os.environ.get("ANTHROPIC_BUDGET_USD", "3")),
        })  # fmt: skip
        client = LLMClient(
            backend, mode="live", recorder=recorder, spend=spend,
            pacer=ModelPacers().of(model),
            cache=RecordedCache(_NoLedger(), recorder),
        )  # fmt: skip
    else:
        client = LLMClient(backend, mode="replay", recorder=recorder)
    client.refresh = recorder.refresh  # the graph appends escalations between probes
    return runner._ObservingClient(client, observe) if observe else client


def probe_month(month: Month, state: dict[str, Any], client: Any, guard: Any) -> dict[str, Any]:
    """Nova Pro's own read of every invoice of the month (for the threshold sweep). An
    escalated invoice already had one; the others get one now. Measurement only: it is not
    part of the system and its cost is reported apart."""
    labels = {x["pdf_file"]: x for x in month.labels if x["has_pdf"]}

    def read(lab: dict[str, Any]) -> Any:
        doc = month.document(lab)
        return extract_invoice(
            doc, client=client, guard=guard, buyer_gstin=state.get("buyer_gstin", ""),
            pdf_file=lab["pdf_file"], image_path=doc if doc.suffix != ".pdf" else None,
        )  # fmt: skip

    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(zip(labels, pool.map(read, labels.values()), strict=True))


def run_e2e(
    split: str,
    months: list[Month],
    mode: str,
    *,
    recording: Path | None = None,
    provider: str = "bedrock",
    progress: Any = lambda text: None,
    probe: bool = False,
    on_month: Any = None,
    script_for: Any = None,
) -> dict[str, Any]:
    """Run every month through the graph to the approval gate and score the split.

    ``probe`` (live or replay, Bedrock only): also ask Nova Pro to read every invoice, for
    the confidence-threshold sweep; its calls are counted apart. ``on_month(month, state,
    meter, pro_reads)`` sees each finished month (the sweeps use it)."""
    if mode not in ("fake", "replay", "live"):
        raise EvalError(f"unknown mode {mode!r}")
    if mode != "fake" and recording is None:
        raise EvalError("replay and live need a recording file")
    if mode == "replay" and not recording.is_file():
        raise EvalError(f"no recording at {recording}; a live run makes one")
    script_for = script_for or oracle  # fake mode: month -> the scripted model
    meter, guard = Meter(), load_guard()[0]
    if probe and (mode == "fake" or provider != "bedrock"):
        raise EvalError("the Nova Pro probe needs a live or recorded Bedrock run")
    probe_meter = Meter()
    pro = pro_reader(mode, recording, probe_meter.observe) if probe else None
    timings = _load_timings(recording) if recording else {}
    rows, invoices, predicted, extra = [], [], Counter(), 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        db, runs = Path(tmp) / "eval.sqlite", Path(tmp) / "runs"
        for i, m in enumerate(months, start=1):
            meter.month = m.name
            cfg = runner.RunConfig(
                run_id=f"eval-{m.name}", business_id=m.business, period=m.period,
                books_path=str(m.folder / "purchase_register.csv"),
                portal_path=str(m.folder / "gstr2b_like.json"),
                invoices_dir=str(m.folder / "invoices"), mode=mode, provider=provider,
                recording=str(recording) if recording else None, use_scans=True,
            )  # fmt: skip
            mark = meter.mark()
            for attempt in range(1, MONTH_ATTEMPTS + 1):
                start = time.perf_counter()
                runner.start_run(cfg, db_path=db, runs_dir=runs, observe=meter.observe,
                                 script=script_for(m) if mode == "fake" else None)  # fmt: skip
                seconds = time.perf_counter() - start
                if mode != "live" or not meter.failures:
                    break
                # The agents coped (that is their job), but an outage is not a property of the
                # system and could never be replayed. Run the month again in a fresh database:
                # recorded answers are reused, so only the unanswered calls are paid.
                failed = Counter(meter.failures)
                timings.pop(m.name, None)
                progress(f"{m.name}: calls without an answer {dict(failed)}, trying again")
                if attempt == MONTH_ATTEMPTS:
                    raise EvalError(
                        f"{m.name}: the provider did not answer {sum(failed.values())} calls in "
                        f"{MONTH_ATTEMPTS} attempts; run the same command again later (answers "
                        "already recorded are not paid again)"
                    )
                meter.rewind(mark)
                db = Path(tmp) / f"eval-{m.name}-{attempt}.sqlite"
            if mode == "live" and not meter.sources.get(m.name, Counter())["replay"]:
                # Only a month answered entirely live has an honest wall time.
                timings[m.name] = round(seconds, 1)
                _save_timings(recording, timings)
            state = load_run_state(db, cfg.run_id)
            pro_reads = None
            if pro is not None:
                probe_meter.month = m.name
                for _ in range(MONTH_ATTEMPTS):
                    probe_meter.failures = []
                    getattr(pro, "inner", pro).refresh()
                    pro_reads = probe_month(m, state, pro, guard)
                    if not probe_meter.failures:
                        break
                else:
                    raise EvalError(f"{m.name}: Nova Pro did not answer; run it again later")
            if on_month is not None:
                on_month(m, state, meter, pro_reads)
            got = month_rows(m, state, meter, guard)
            rows += got[0]
            invoices += got[1]
            predicted += got[2]
            extra += got[3]
            progress(f"{i}/{len(months)} {m.name}: {len(got[0])} cases, {seconds:.0f} s")
    calls = list(meter.calls.values())
    names = [m.name for m in months]
    answers = "fake" if mode == "fake" else recording.name
    probe_calls = [c for h, c in probe_meter.calls.items() if h not in meter.calls]
    return {
        "probe": {  # measurement overhead: never part of the system's cost
            "calls": len(probe_calls),
            "usd": round(sum(c["usd"] for c in probe_calls), 6),
        },
        "meta": _meta(split, months, answers, sorted({c["model"] for c in calls})),
        "extraction": metrics.extraction_metrics(invoices),
        "matching": metrics.matching_metrics(rows, predicted),
        "end_to_end": metrics.end_to_end_metrics(rows, extra),
        "cost": metrics.cost_metrics(calls, len(invoices), names, timings),
    }


def _load_timings(recording: Path) -> dict[str, float]:
    path = timings_path(recording)
    return json.loads(path.read_text("utf-8")) if path.is_file() else {}


def _save_timings(recording: Path, timings: dict[str, float]) -> None:
    path = timings_path(recording)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(timings, indent=2, sort_keys=True) + "\n", "utf-8", newline="\n")
