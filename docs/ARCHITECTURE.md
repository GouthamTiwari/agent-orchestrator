# Architecture

How the parts fit together and why. The complete contract is [SPEC.md](SPEC.md); the numbers are in the [README](../README.md#results) and `reports/`.

## The idea in one picture

```mermaid
flowchart LR
    subgraph untrusted["Not trusted"]
        INV["Invoice images and text"]
        LLM["Model answers"]
    end
    subgraph code["Ordinary code, tested"]
        FACTS["Checked facts<br/>numbers, checksums, matches"]
        POL["Policy engine<br/>19 rules in one file"]
        TOOLS["Write tools<br/>refuse without a decision"]
    end
    HUMAN["A person"]
    INV --> LLM --> FACTS --> POL
    LLM -- "a proposal, nothing more" --> POL
    POL -- "automatic" --> TOOLS
    POL -- "needs approval" --> HUMAN --> TOOLS
```

Everything on the left may be wrong or hostile. It can only reach a write through the middle column.

## One month, step by step

| Step | Kind | What it does | If it fails |
|---|---|---|---|
| **Intake** | code | Reads the books and the GSTR-2B rows, normalises dates, amounts and invoice numbers, checks every GSTIN's checksum | A bad row becomes a data-quality issue; the run goes on |
| **Extraction** | model | Reads each invoice as an image into fixed fields with a confidence each. Code then checks the checksums and the tax arithmetic and lowers the confidence where they fail | Asks again up to twice if the JSON is wrong; a doubtful read gets one second opinion from a stronger model (on Bedrock) |
| **Matcher** | code | Pairs books, GSTR-2B and invoices one to one in five passes, from exact to similar, and names each difference | An ambiguous pair goes to a person |
| **Rule research** | model + search | Fetches the passages of law for the type of difference and summarises them, citations checked | Without a valid summary the planner gets the passages alone |
| **Planner** | model | Picks one step from the allowed list for this type of difference, with a reason and references | After three unusable answers: "a person decides" |
| **Policy engine** | code | Applies the rules to facts, never to prose. Strictest rule wins | No rule fires: a person decides |
| **Approval gate** | person | The run saves itself and stops. The page shows the evidence side by side; approve, change or reject | It waits. Nothing expires into a yes |
| **Communicator** | model | Drafts supplier e-mails for allowed or approved cases. Every number and id must exist in the case facts | A fixed template is used |
| **Reporter** | code | Credit that is safe, held and at risk; what was decided and by whom; cost and trace | |

Cases whose records agree skip research and planning: a rule proposes "nothing to do", and the policy still decides.

The steps are plain functions in `agents/`. Only `orchestrator/graph.py` knows about LangGraph.

## Why the model cannot get past the policy

1. **It never sees what it could abuse.** The planner gets facts built by code. A test puts a marker into every text field of an invoice and proves that the marker never reaches the planner's prompt.
2. **It cannot invent an action.** An action outside the allowed list for that type of difference is blocked.
3. **The write tools check for themselves.** Each write needs a reference to a decision that allows exactly that action on exactly that case. A refused write is an error and goes to the audit log. The graph, the web page and the MCP server all use the same tool functions, and approving is not among the tools an agent can call.
4. **It is tested against made-up answers.** A property-based test feeds the engine thousands of random facts and proposals and compares it with a second, independently written version of the rules.

**Notes planted in invoices.** The text layer, the leftover text and every field are scanned, and any hit blocks the case. That scan is the weaker half: on 12 reworded notes written after the rules, it caught 3. The four points above are what holds when a note is missed. What a missed note can still do is make the model misreport an invoice. That is caught when it disagrees with the books or GSTR-2B, or fails a checksum; it is not caught on an invoice where the lie agrees with both.

## Crashes, repeats and money

- **Checkpoints.** LangGraph saves the state to SQLite after every step, before the next one starts. `orchestrator resume` goes on from there, also in a new process.
- **The paid-call ledger.** Every model answer is stored under a hash of its request before it is used. A step that runs again finds its answer there. The one gap: a call that was in flight when the process died is asked again.
- **Keys for every write.** An approval or a draft has a key made from the business, month, case and action. Running the same month again creates no second row, and a decision already made is reused while the facts are the same.
- **Budgets.** Each call is priced at its worst case before it is made. At 90% of a run's limit no new model work starts; the open cases go to a person and the report still comes out. A second limit covers the whole project.
- **Rate limits.** Requests are paced per model, and only temporary errors are retried.

## Where things are kept

One SQLite file holds the runs, cases, decisions, approvals, drafts, paid calls, trace and an append-only audit log. Reports go to `runs/<run id>/`.

```
src/agent_orchestrator/
  agents/         the steps above, as plain functions
  policy/         the engine and rules/policy_v1.yaml
  orchestrator/   the LangGraph graph, starting and resuming
  tools/          the tool functions and the MCP server
  web/            the approval page (FastAPI)
  llm/            clients, prices, budgets, retries, recording
  interfaces/     small protocols for my other projects, with built-in stand-ins
  store/          SQLite schema, typed reads and writes, keys
  eval/           dataset generator, metrics, single prompt, robustness, freeze
```

## How it is measured

- **Data:** 10 fictional businesses, 3 months each. Five were used for development; five were locked away for the test.
- **Freeze:** before the test, `orchestrator freeze-test` took a fingerprint of the code, prompts, rules, labels and test data (`data/test_freeze.json`). A live test run refuses to start if anything changed.
- **Record and replay:** every live answer is in `data/recordings/`. Replaying them rebuilds the reports to the same bytes on any computer.
- **Opponent:** one prompt per month with the same model and images. It is scored alone, and again behind this project's policy, to show which part does the work.

## What I would do next

- Try the planner's prompt with an explicit "which step fits which difference" list, on development data. That is the likely reason Claude does better as a single prompt. A new test claim would need new, unseen months.
- Have an accountant check the labels, starting with the sample in `data/review/`.
- Compare the invoice's own values against both records in more cases, so that a reader that lies consistently is caught too.
