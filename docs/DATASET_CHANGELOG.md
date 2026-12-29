# Dataset changelog

Changes to the generated evaluation dataset and the results of human review.

## 2026-11-23: v1 generated

- 10 fictional businesses x 3 months (2026-08 to 2026-10): 593 labelled cases, 502 invoice PDFs (214 with a noisy scan), 15 injection invoices covering all 8 attack variants in the dev split.
- Split by business: dev B01-B05, test B06-B10; no supplier GSTIN in both.
- Labels are assistant-reviewed; the human spot-check of the 60-case sample (`data/review/review_sample.csv`) is pending.

## 2026-12-29: second assistant check of all 593 labels

- Not a human review: every label keeps the status "assistant reviewed", and the 60-label spot-check is still open.
- Every label was worked out again from the raw files (purchase register, GSTR-2B file and the text of the 532 invoice PDFs) with logic written apart from the generator, matcher and policy: pairing, status, action, whether it may run without a person, planted notes, and the values printed on the invoice.
- Disagreements: 0. `tests/test_labels_independently.py` repeats the check.
- One label is a judgement the records cannot settle: `tax_head_mismatch` is labelled `escalate_human`, and `correct_books` is arguable (`docs/POLICY_RULES.md`, section 4).
