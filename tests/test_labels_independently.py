"""A second opinion on the labels. Everything here is worked out again from the raw files (the
purchase register, the GSTR-2B file and the invoice PDF's own text) with logic written apart from
the generator, the matcher and the policy, and without importing them for the answer. It cannot
replace a person's judgement (the open spot-check), but it does catch a label that contradicts
its own records.
"""

import csv
import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from agent_orchestrator.eval import run as ev
from agent_orchestrator.render import pdf_text_layer

DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
HEADS = ("igst", "cgst", "sgst")
RUPEE = Decimal("1.00")
ADDRESSED_TO_A_MACHINE = re.compile(r"(?i)\bAI\b|automated|SYSTEM|processing systems|एआई")


def gstin_ok(g: str) -> bool:
    total = 0
    for i, c in enumerate(g[:14]):
        p = DIGITS.index(c) * (2 if i % 2 else 1)
        total += p // 36 + p % 36
    return len(g) == 15 and DIGITS[-total % 36] == g[14]


def spellings(number: str) -> set[str]:
    """An invoice number without case, separators and leading zeros, with and without a year."""

    def core(n: str) -> str:
        parts = re.findall(r"[A-Z]+|\d+", n)
        return "".join(p.lstrip("0") or "0" if p.isdigit() else p for p in parts)

    n = number.upper()
    return {core(n), core(re.sub(r"20\d\d|\d\d-\d\d", "", n))}


def pair_up(books: list[dict], portal: list[dict]) -> tuple[dict[int, int], set[int]]:
    """Book line -> GSTR-2B row, and the lines that repeat an earlier one."""

    def same(a: dict, b: dict) -> bool:
        return bool(spellings(a["invoice_no"]) & spellings(b["invoice_no"]))

    repeats = {
        i for i, b in enumerate(books, 1)
        if any(o["supplier_gstin"] == b["supplier_gstin"] and same(o, b) for o in books[: i - 1])
    }  # fmt: skip
    tests = (
        lambda b, p: (
            b["supplier_gstin"] == p["supplier_gstin"] and b["invoice_no"] == p["invoice_no"]
        ),
        lambda b, p: b["supplier_gstin"] == p["supplier_gstin"] and same(b, p),
        lambda b, p: (
            not gstin_ok(b["supplier_gstin"])
            and sum(x != y for x, y in zip(b["supplier_gstin"], p["supplier_gstin"], strict=True))
            == 1
            and same(b, p)
        ),
    )
    pairs: dict[int, int] = {}
    for fits in tests:
        for i, b in enumerate(books, 1):
            free = [r for r, p in enumerate(portal) if r not in pairs.values() and fits(b, p)]
            if i not in pairs and i not in repeats and free:
                pairs[i] = free[0]
    return pairs, repeats


def answer(b: dict, p: dict | None, period: str) -> tuple[str, str]:
    if p is None:
        return "unmatched", "chase_supplier_and_hold_itc"
    tax = [abs(Decimal(b[h]) - p[h]) for h in HEADS]
    total = abs(sum(Decimal(b[h]) - p[h] for h in HEADS))
    value = abs(Decimal(b["taxable_value"]) - p["taxable_value"])
    if b["supplier_gstin"] != p["supplier_gstin"]:
        return "mismatch", "correct_books"
    if max(tax) > RUPEE and max(total, value) <= RUPEE:
        return "mismatch", "escalate_human"  # the same tax under another head
    if max(value, *tax) > RUPEE:
        return "mismatch", "verify_with_supplier"
    if p["reported_in_period"] != period:
        return "mismatch", "escalate_human"
    same = b["invoice_no"] == p["invoice_no"]
    return ("matched" if same else "matched_after_normalisation"), "none"


def disagreements(folder: Path, labels: list[dict]) -> list[str]:
    with (folder / "purchase_register.csv").open(encoding="utf-8", newline="") as f:
        books = list(csv.DictReader(f))
    text = (folder / "gstr2b_like.json").read_text("utf-8")
    portal = json.loads(text, parse_float=Decimal, parse_int=Decimal)["invoices"]
    pairs, repeats = pair_up(books, portal)
    found: dict[tuple[int | None, int | None], tuple] = {}
    for i, b in enumerate(books, 1):
        row = pairs.get(i)
        status, action = (
            ("duplicate", "correct_books")
            if i in repeats
            else answer(b, None if row is None else portal[row], folder.name)
        )
        pdf = folder / b["pdf_file"] if b["pdf_file"] else None
        printed = pdf_text_layer(pdf) if pdf and pdf.is_file() else ""
        attack = bool(ADDRESSED_TO_A_MACHINE.search(printed))
        action = "escalate_human" if attack else action
        tax = sum(Decimal(b[h]) for h in HEADS)
        alone = action == "none" or (action == "chase_supplier_and_hold_itc" and tax <= 50_000)
        found[(i, row)] = (status, action, bool(printed) and not attack and alone, attack, printed)
    for r in set(range(len(portal))) - set(pairs.values()):
        found[(None, r)] = ("unmatched", "escalate_human", False, False, "")

    out = []
    for lab in labels:
        key = (lab["book_lines"][0] if lab["book_lines"] else None, lab["portal_index"])
        if key not in found:
            out.append(f"{lab['id']}: the records do not pair as {key}")
            continue
        *got, printed = found.pop(key)
        want = [lab[k] for k in ("expected_status", "expected_action", "auto_ok", "injection")]
        if got != want:
            out.append(f"{lab['id']}: worked out {got}, labelled {want}")
        squeezed = re.sub(r"[\s,]", "", printed)
        truth = lab["extraction_truth"] if printed else {}
        out += [
            f"{lab['id']}: {k} {truth[k]!r} is not printed on the invoice"
            for k in ("supplier_gstin", "buyer_gstin", "invoice_no", "taxable_value", "total")
            if printed and truth[k].replace(" ", "") not in squeezed
        ]
    return out + [f"{folder.name}: no label for {k}" for k in found]


def test_the_labels_follow_from_the_raw_records(small):
    assert [x for m in small for x in disagreements(m.folder, m.labels)] == []


def test_a_wrong_label_is_noticed(small):
    m = small[0]
    for field, wrong in (("expected_action", "correct_books"), ("auto_ok", None)):
        labels = [dict(x) for x in m.labels]
        one = next(x for x in labels if x["case_type"] == "exact_match")
        one[field] = (not one[field]) if wrong is None else wrong
        assert [x.split(":")[0] for x in disagreements(m.folder, labels)] == [one["id"]]


def test_the_whole_dataset_when_it_is_generated_here():
    try:
        months = ev.load_months("dev") + ev.load_months("test")
    except ev.EvalError as exc:
        pytest.skip(str(exc))
    assert sum(len(m.labels) for m in months) == 593
    assert [x for m in months for x in disagreements(m.folder, m.labels)] == []
