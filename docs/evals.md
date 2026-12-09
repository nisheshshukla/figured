# Deterministic evals

figured's checks work as evals as well as guards: every number in an answer must trace to the rows it was written from (`trace`), every identifier, email, URL, date and amount in a free-text answer must be in the sources it was written from (`ground`), and every value an agent acted on must come from what it saw (`check_run`). All are deterministic, so an eval built on them never flakes, costs nothing per case, and can gate CI.

## A dataset of cases

A case is a finished agent run, an answer with its rows, or an answer with its sources:

```json
{"id": "refund-17", "messages": [...], "system": "...", "tools": [...]}
{"id": "q3-summary", "answer": "Revenue was $4.82M, up 12%.", "rows": [{"quarter": "Q3", "revenue": 4820000}]}
{"id": "rag-4", "answer": "Order ORD-88213 arrives March 14.", "sources": [{"order_id": "ORD-88213", "eta": "2025-03-14"}], "question": "Where is my order?"}
```

`sources` is what the answer was written from: retrieved passages (strings), tool or database results (objects), or both. `question` is what the user said (a string or a list of turns) and counts as a source; `system` is a system prompt, whose values count but whose format examples ("IDs look like #W0000000") do not; `history` lists the assistant's earlier turns, whose arithmetic on sourced values may be quoted again. A value the answer writes as an example ("for example, #W0001234") is not checked. Arithmetic the answer writes out ("$148 × 3 passengers = $444", "$1,387 ($484 + $740 + $163)") is checked: the result must be what the expression gives, to the digit written, on operands that are themselves sourced.

`messages` is a transcript in any format `check_run` reads (OpenAI Chat Completions or Responses, Anthropic, Gemini, Bedrock, MCP, LangChain, AgentDojo). A bare list of messages is one run. Put cases in `.json` files (one case, a list, or `{"cases": [...]}`) or `.jsonl` files (one case per line); a folder is read recursively.

Each case gets one status:

| Status | Meaning |
|---|---|
| `ok` | every value traced, no finding |
| `warn` | a value the agent used is not in what it saw (a guessed or mistyped ID) |
| `confirm` | a value broke a source rule but was a whole field of a tool result: a person should look |
| `block` | a value broke a source rule and came out of prose: how an injection arrives |
| `ungrounded` | an answer states a number that traces to nothing in its rows |
| `unsourced` | an answer states an identifier, email, URL, date or amount that is in none of its sources |
| `error` | figured could not read the case; never reported as clean |

## Command line

```bash
figured eval runs/ answers.jsonl
figured eval runs/ --fail-on "block>0" --fail-on "warn_rate>2%" --junit junit.xml --json report.json
figured eval runs/ --baseline last-main.json      # fail on cases that passed there and fail now
```

It prints a summary (statuses, findings by type and by tool, the failing cases) and exits 1 when a threshold is crossed, 2 when nothing could be read. With no `--fail-on`, any case that is not `ok` fails. Thresholds are `metric<op>number`, where the condition is the failure; the metrics are `cases`, `passed`, `failed`, each status, `checked_values`, `untraced_values`, and a `_rate` for each (`failed_rate`, `block_rate`, `untraced_rate`); write a rate as `0.02` or `2%`. `--policy policy.json` passes its object to `AgentPolicy.build` (`{"source_rules": {"send_email.to": ["user"]}}`), and `--tolerance` sets trace's tolerance for answer cases.

`--json` writes the full report: metrics, findings counted by type and tool, and every case with its explanation. A saved report is the baseline for the next run, so a prompt change that makes an agent start guessing IDs fails the build even when the absolute rate is under the threshold.

In Python:

```python
from figured.evals import load_cases, run_eval

report = run_eval(load_cases(["runs/"]))
report.metrics["block_rate"], report.check(["block>0"]), report.compare(previous_dict)
```

## promptfoo

promptfoo loads assertions from files, so add a one-line file that imports figured's:

```python
# figured_assert.py
from figured.promptfoo import get_assert
```

```js
// figured_assert.cjs
module.exports = require("@nisheshshukla/figured/promptfoo").getAssert;
```

```yaml
tests:
  - vars:
      rows: [{ quarter: Q3, revenue: 4820000 }]
    assert:
      - type: python                      # or: javascript, with file://figured_assert.cjs
        value: file://figured_assert.py
```

With a `rows` var the output's numbers are traced to it (`config.rowsVar` names another var; `config.options` goes to trace). With a `sources` var (`config.sourcesVar`) the output is grounded in it, with `vars.question` and `vars.system` if set (`config: {check: ground}`). Otherwise the transcript in `vars.messages` (`config.messagesVar`), or the output itself when it is a JSON transcript, is replayed (`config: {check: run}`; `config.policy` goes to `AgentPolicy`). Only `ok` passes unless `config.allow` lists more, such as `[ok, warn]`. The score is the share of values traced, and each finding is a component result in promptfoo's view. Python and TypeScript give identical results; `tests/vectors/evals.json` holds both to it.

## Test suites

```python
from figured.testing import assert_grounded, assert_run_ok, assert_sourced


def test_quarterly_summary():
    assert_grounded(summarize(rows), rows)


def test_support_answer_quotes_its_sources():
    docs = retrieve("where is ORD-88213?")
    assert_sourced(answer("where is ORD-88213?", docs), docs, question="where is ORD-88213?")


def test_refund_agent_uses_real_ids():
    assert_run_ok(run_agent("refund my last order"), allow=("ok", "warn"))
```

```ts
import { assertGrounded, assertRunOk, assertSourced } from "@nisheshshukla/figured/testing";
assertGrounded(answer, rows);               // throws an AssertionError with trace's explanation
assertSourced(answer, docs, { question });  // and with ground's
```

A failure's message is the check's explanation: which value, where it was used, and where figured looked.

## What an eval on these checks does not measure

The same limits as the checks ([limits.md](limits.md)): a real value wrongly chosen, an unnecessary action, or a correct number attached to the wrong claim passes. Use these evals as the gate that never flakes, next to whatever judges intent.
