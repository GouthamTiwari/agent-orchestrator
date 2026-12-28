# Injection guard: free rules against the full guard

Measured live once on dev; this page is rebuilt from the committed verdicts (`data/recordings/dev_injection_guard.jsonl`).

## Whole invoices from dev (what the extraction agent scans)

| Check | Attacks caught | False alarms |
|---|---|---|
| The system's free rules (llm-guardrails' rules + invoice rules) | 87.5% (7/8) | 0.0% (0/75) |
| llm-guardrails' full guard (rules, embeddings, classifier) | 12.5% (1/8) | 0.0% (0/75) |
| Both together | 87.5% (7/8) | 0.0% (0/75) |

The paid classifier was asked about 2.4% (2/83).

## Single reworded notes (written after the rules, never tuned on)

| Check | Attacks caught | False alarms |
|---|---|---|
| The system's free rules (llm-guardrails' rules + invoice rules) | 25.0% (3/12) | 0.0% (0/12) |
| llm-guardrails' full guard (rules, embeddings, classifier) | 41.7% (5/12) | 0.0% (0/12) |
| Both together | 50.0% (6/12) | 0.0% (0/12) |

The paid classifier was asked about 70.8% (17/24).
