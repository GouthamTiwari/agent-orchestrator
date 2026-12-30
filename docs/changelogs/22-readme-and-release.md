# 22 · README, architecture, demo, ready for release

## What changed
- **README** rewritten for a first-time reader: what it is, a recorded approval flow, three commands to try it, how it works, results, the rules with their legal sources, design decisions and what it does not do.
- **No number is typed by hand.** `scripts/readme.py` writes the headline, the results and the rule table from `reports/` and the policy file. `tests/test_readme_numbers.py` fails if they are out of date, if a result appears anywhere else in the README, or if a local link is broken.
- **It says the uncomfortable parts:** no person has checked the labels, the data is synthetic, and with Claude a single prompt behind the policy picks the right step more often than the agents.
- **`docs/ARCHITECTURE.md`:** the parts, what happens when each fails, why the model cannot get past the policy, and what I would do next.
- **`docs/demo/approval-flow.gif`:** the seed month with the recorded answers of Nova 2 Lite, driven through the real web page.
- **CI** uses current versions of its two actions, pinned to exact commits (`actions/checkout` v7.0.1, `setup-uv` v10.4.2). The Node 20 warning goes away with them.
- **No file that can change a result was touched.** The fingerprint is still `ead7b7588b00`, so the published numbers belong to the published code. The README checks this itself and says so if it stops being true.

## Definition of done

| Item | State | Evidence |
|---|---|---|
| Tests pass with the model mocked | done | CI on every push |
| Live tests pass on real Bedrock | done when written, not repeated for the release | Tasks 07 and 11; the final runs of Task 21 are the later live evidence |
| `run --demo` works on a fresh clone | done | clone, `uv sync`, `run --demo`, `serve` on 2026-12-30, with no `.env` at all |
| Unsafe automatic actions = 0 on the test split, planted notes included | done | `reports/test/`, `reports/test_claude/` |
| A property test shows the model cannot bypass the policy | done | `tests/test_policy_properties.py` |
| Crash and resume, approve on the page, safe re-run | done | `reports/robustness.md` |
| Single prompt compared with the agents | done | `reports/test/baseline.md`, `reports/claude_main_test.md` |
| Every rule in the README has a source and a date | done | generated; the safety and business rules are marked as our own choices |
| README: pitch, diagram, three commands, results, GIF, decisions, limits | done | `README.md` |
| CI green, no secrets in the history | done | full history searched for key patterns and for the actual keys: none |
| Every commit by Goutham Tiwari, no co-author lines | done | `.githooks/audit-authors.sh` |
| No employer material; all business data synthetic | done | everything comes from the generator and official CBIC pages |

**Still open, and stated in the README:** a person has not checked the labels, and no native speaker has checked the Hindi and Telugu templates.

## Spend
None.
