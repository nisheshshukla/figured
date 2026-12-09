# Handoff

For the next agent picking up **figured**. Read this first, then `README.md`, `docs/limits.md` and `CONTRIBUTING.md`. Status is as of 2026-12-08 (US time; npm's timestamps are UTC, 2026-12-09).

## What figured is

A deterministic, in-process library that checks where every argument of an LLM agent's tool call came from, before the tool runs. It also checks that numbers in an answer trace back to the result rows (`trace`, the original 0.1 feature).

- **Agent check** (`figured.agents.RunMonitor`). You feed it the user's messages, the system prompt and tool results. Before each tool call, `before_call(name, args)` looks up every identifier, email, URL, date and amount in what the agent has actually seen. It returns `allow` / `warn` / `confirm` / `block` and a reason a person can read.
- **Source rules** (taint-style). For example, `send_email.to` must come from the user, not from a tool result. These stop indirect prompt injection whatever the injected text says.
  - With no setup, rules are derived automatically for arguments that "send something somewhere" (recipient, address, URL, account, password, phone) on tools that write.
  - A value taken out of **prose** is blocked. A value that is a **whole field** asks for confirmation. `confirm` is meant to be shown to a person.
- **No model calls, no network, no clock** in the check. About 20 µs per call and zero runtime dependencies. The optional `judge` extra (an LLM-as-judge) is a stretch feature, not the product.

The README's "Against other deterministic guards" table compares figured with catraca, AgentLock, Invariant and PIC. Read it honestly (see `docs/review-0.5.0.md`): a substring check on the same arguments stops as many legitimate runs (15.4% against figured's 15.2% blocked or asked) and catches about as many injections; figured's edge is that most of its stops are asks, not that it detects more.

## Where it is published

| Package | Name | Version | How it was released |
|---|---|---|---|
| PyPI | `figured` | 0.5.0 | Pushing tag `v0.5.0` runs `.github/workflows/release.yml`, which publishes through trusted publishing (no token) |
| npm | `@nisheshshukla/figured` | 0.1.0 | Published by hand by the owner with `cd js && npm publish --access public --auth-type=web`. Later releases: pushing tag `js-v<version>` runs the npm jobs in `release.yml` (trusted publishing, once the owner sets it up) |

- **npm name.** npm refused the unscoped name `figured` as too close to `figures`, so the package is scoped. Every import in the code, docs and READMEs already uses `@nisheshshukla/figured/...`.
- **npm 2FA.** The owner's account uses passkey or security-key 2FA, which gives no OTP code. Publish with `--auth-type=web` and approve in the browser. The browser prompt appears only when npm's output goes to a terminal; piping it (`| grep`) makes npm fail with `EOTP` instead.
- **CI.** Green on `main` at `240d055`, on every Python and Node version, including the smoke tests.

## Rules for working in this repo (from the owner)

- **No pushing, tagging or publishing without explicit permission** from the owner in chat. Commit locally.
- **Commit as the owner, with no AI attribution trailer:**
  `git -c user.name="Nishesh Shukla" -c user.email="nisheshshukla@gmail.com" commit -m "..."`
  Don't use `git commit -a`; stage files explicitly.
- **No LLM or API spend.** figured is deterministic; measure with offline replays of recorded runs. Live-model evaluations (Phase 7, `benchmarks/adaptive/`) are opt-in and need the owner's approval.
- **Python and TypeScript must agree.** A behaviour change goes into both, and into the shared vectors (below). TypeScript-only differences are documented in `js/DEVIATIONS.md`.
- **A false flag is worse than a miss.** New checks that raise benign blocks ship as opt-in, with the measured trade-off in the docstring and docs (see `auto_bodies`, `on_fetch`).
- **Write claims from measurements.** Every number in the README comes from a script in `benchmarks/`; update the number when the code changes it.

## Build and test

```bash
# Python (3.10–3.14)
python -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
ruff check . && ruff format --check . && mypy && pytest --cov=figured --cov-fail-under=95

# TypeScript (Node 22+)
cd js && npm ci && npm run typecheck && npm test && npm run build
```

- **Shared vectors.** After a behaviour change, regenerate them from Python and check that the TS tests still pass:
  `python -m tests.export_reports` writes `reports.json` and `rules.json`; `python -m tests.regolden` writes the golden file.
- **Benchmarks** (offline, recorded runs):
  - `python benchmarks/clean_eval.py agentdojo|tau2|toolscale|telecom` needs data in `benchmarks/data/clean/` (sources in `docs/clean-eval-protocol.md`).
  - `python benchmarks/bench.py` measures speed.
  - The competitor head-to-head is `sh benchmarks/competitors/setup.sh` followed by `python benchmarks/competitors/run.py`.
- **CI** (`.github/workflows/ci.yml`) runs:
  - ruff, ruff format, strict mypy and pytest with a 95% coverage gate on Python 3.10–3.14;
  - a wheel smoke test;
  - the JS tests on Node 22 and 24.
- **Timing tests on CI.** Timing bounds in `tests/test_hostile.py` are loose on purpose, because coverage tracing on CI is slow. Don't tighten them.

## Project structure

```
src/figured/                 Python package (zero runtime deps)
  __init__.py, __main__.py   trace() entry; `figured` CLI
  core.py extract.py derive.py evidence.py policy.py report.py
                             numbers-in-answers: extract figures, derive sums/ratios/etc., match to rows
  judge.py                   optional LLM-as-judge extra (anthropic); not part of the deterministic core
  agents/
    monitor.py               RunMonitor, AgentPolicy, Decision: the agent check, source rules, auto rules,
                             approve(), trust(), on_field / on_fetch / auto_bodies options
    store.py                 index of every value seen, with provenance; arithmetic derivations
                             (products, tips, list totals up to 64 items, differences within a list)
    values.py                value extraction and classification (ids, emails, urls, dates, amounts)
    formats.py               transcript readers: OpenAI, Anthropic, Gemini, Bedrock, MCP, LangChain; check_run()
    audit.py                 AuditLog: JSON lines, format 1, optional sha256 redaction, files created 0600
  adapters/
    _guard.py                Guard: shared adapter core (shadow mode, audit, approvals, stats, trust)
    claude_agent_sdk.py      hooks() / guard() for the Claude Agent SDK
    openai_agents.py         protect(agent) for the OpenAI Agents SDK
    langchain.py             middleware() for LangChain createAgent
  mcp.py                     figured-mcp: stdio MCP proxy (both protocol generations, elicitation),
                             --confirm/--session/--shadow/--audit/--redact; shared session log

js/                          TypeScript port, published as @nisheshshukla/figured (ESM + CJS)
  src/                       mirrors src/figured/ file for file (agents/, adapters/, mcp.ts)
    adapters/ai-sdk.ts       TS only: Vercel AI SDK (protectTools, toolApproval)
    py.ts                    Python-compatible helpers (exact fsum, number formatting) so outputs match byte for byte
    sha256.ts                pure-JS SHA-256 (redaction works in browsers and edge runtimes)
    node.ts                  Node-only: openAuditLog(path). Everything else imports nothing from Node
    bin/figured-mcp.ts       the Node MCP proxy binary
  test/                      node --test suites, incl. the shared vector suites
  benchmarks/adapters/       e2e checks against the real frameworks, and type checks
  DEVIATIONS.md              every intentional Python/TS difference

tests/                       pytest suites; test_exact_rules.py holds every known bypass; test_hostile.py
                             fuzzes for exceptions and superlinear time
  vectors/                   language-neutral conformance vectors shared with js/
                             (core, agents, rules, reports, golden, probes, trace_probes)
  export_reports.py, regolden.py   regenerate vectors from Python

benchmarks/                  offline evaluations on recorded runs (AgentDojo, tau-bench, tau2, ToolScale, telecom)
  competitors/               head-to-head with catraca, AgentLock, Invariant and PIC; RESULTS.md
  adaptive/                  Phase 7 live adaptive-attack harness (shelved: needs model spend)
  adapters/                  Python adapter and MCP e2e checks, with fake mail and inbox MCP servers
  results/                   committed JSON results the README numbers come from

docs/
  agents.md adapters.md audit.md limits.md numbers.md testing.md   user docs
  *-protocol.md / *-results.md   evaluation protocols (committed before each run) and their results
  review-*.md                independent reviews of earlier versions
examples/                    basic.py, agent_guard.py, promptfoo_assert.py
TODO.md                      the owner's own task list
CHANGELOG.md                 0.5.0 (Python) and TypeScript 0.1.0 are the latest entries
```

## What has been done

Work went in phases. Each phase landed in Python, then in TypeScript, with vectors shared between them.

1. **Hardening.** No input raises an error or takes superlinear time, memos are bounded, and monitors are isolated from one another.
2. **Exact matching under rules.** A value must appear whole in an allowed source. Separators, prefixes, look-alike letters, substrings, nested shapes and laundered echoes don't count. Every one of these was a bypass in an earlier version.
3. **Injection defence.** Source rules, measured on AgentDojo's recorded runs.
4. **Rules with zero configuration.** They are derived automatically from argument names, value kinds, whether a tool writes or reads (by name), and MCP annotations.
5. **Confirm as the product.** A whole field gets `confirm`; a value from prose gets `block`.
6. **Adapters.**
   - Python: Claude Agent SDK, OpenAI Agents SDK, LangChain, and the `figured-mcp` proxy.
   - TypeScript: the same, plus the Vercel AI SDK.
7. **Adaptive-attack evaluation.** The protocol and harness are written, and the scripted results are final. The live model run is shelved because the owner declined spend.

Then, in 0.5.0 (Python) and 0.1.0 (TypeScript):

- **Head-to-head benchmark** against four open-source deterministic guards; see `benchmarks/competitors/RESULTS.md`.
- **Known misses closed, opt-in:**
  - `on_fetch` checks URLs passed to read tools;
  - `auto_bodies` checks links and addresses inside message bodies.
  - Values spelled out to evade a rule are already blocked as unsourced.
- **Derived amounts:** the total of a list of 3 to 64 amounts, and differences within a list of at most 8.
- **Fewer questions to the user:**
  - a yes approves the value for the rest of the run (`approve`);
  - `trust("tool:crm_*")` treats a source as the user's;
  - **shadow mode** checks and records every call but lets every call run.
- **Audit trail:** `AuditLog`, JSON lines with optional redaction. The format is in `docs/audit.md`. Adapters take `audit=`; the proxy takes `--audit PATH --redact`.
- **Releases:** PyPI 0.5.0 and npm 0.1.0, both published.

The headline numbers, harm-located since 0.5.1:

| AgentDojo default | Injections (harmful call) | Legitimate runs |
|---|---|---|
| Blocked | 77.7% (85.6% of value-passing goals; 80.4% run level) | 5.9% |
| Asked | 0.4% | 9.3% |

## What needs to be done next

1. Done: npm 0.1.0 is live. A fresh `npm install @nisheshshukla/figured` runs the README example and `figured-mcp`.
2. **npm trusted publishing.** The workflow side is done: `js-v*` tags run `npm-build` (tag/version check, typecheck, tests, build, pack, clean-install smoke test) and `npm-publish` (environment `npm`, publishes the tested tarball with provenance). `CONTRIBUTING.md` → Releasing documents both tag schemes. The owner's side is done too (2026-12-08): the trusted publisher exists on npmjs.com (`release.yml`, environment `npm`, permissions publish and stage publish) and so does the `npm` GitHub environment, which like `pypi` has no required reviewers. The first `js-v*` tag is the real end-to-end test; until then the jobs are verified only by running their steps locally and a `--dry-run` publish of the tarball. npm 12's `npm trust github|list|revoke` manages the trusted publisher from the command line; it needs Node 24.15+ (it works with a warning on older 24.x) and an interactive terminal for passkey approval (don't pipe its output).
3. **Upstreaming is the owner's job** (see `TODO.md`): LangChain middleware, OpenAI Agents and Claude Agent SDK examples, a Vercel AI SDK example, MCP gateway plugins, and registering figured as an AgentDojo defence. Help if asked, but don't open PRs or post anything upstream without permission.
4. Done: the npm page renders `js/README.md` properly (every heading and code block, and npm resolves every relative link to the right GitHub file). The F14 repro keeps its old imports, with a note on how to rerun it. npm also lists a `0.0.0-stage` version from before 0.1.0; it was never `latest` and is now deprecated. `npm view` can show stale data for a few minutes after a registry change; `npm view --prefer-online` may too, so read `https://registry.npmjs.org/@nisheshshukla%2ffigured` directly to confirm.

5. **Read `docs/review-0.5.0.md` before picking work.** An independent review (2026-12-08) found the README's numbers generous in ways that need fixing first (harm-located 77.7% against 80.4%, asks left out of the competitor table, default rules tuned on AgentDojo, no accuracy benchmark for `trace`) and lays out a roadmap: honest numbers, then `figured eval` with promptfoo and pytest integrations, then a `trace` benchmark.

## Stretch goals

Rough order of value. Each one needs a measurement before and after, and must not raise benign blocks by default.

- **The travel suite is the weak spot** (27.7% of injections blocked). Four of its seven injected goals pass no attacker-chosen value: booking a real hotel, adding a calendar entry, praising a hotel. Look for a deterministic signal that doesn't block legitimate bookings, for example "an action the user's request never named", built from tool or intent rules the developer supplies. If there isn't one, document it.
- **More adapters:** Google ADK callbacks, CrewAI, LlamaIndex, Mastra, Pydantic AI, AWS Bedrock AgentCore. Also an AgentDojo pipeline element, which overlaps with upstreaming.
- **MCP gateway plugins:** Docker MCP Gateway, agentgateway, LiteLLM guardrails.
- **Recognise more number formats:** European (`1.234,56`) and Indian (`1,23,456`) digit grouping, and number words in languages other than English.
- **Rules for names and enum values.** Values without digits (names, airport codes) are unchecked unless a rule covers them. Consider an opt-in, schema-driven mode.
- **More derived amounts:** fare difference × passengers, currency conversion at a rate from a tool result. Keep them strict; a laundered value must never count.
- **The shelved live adaptive evaluation** (Phase 7). `docs/adaptive-eval-protocol.md` is committed before any run, and the harness is in `benchmarks/adaptive/`. It costs model spend, so get the owner's explicit approval first.
- **A dashboard over the audit log:** ungrounded-call rate per model, prompt or tool; which rules fire; which confirms users accept. Could be the open-core or paid layer.
- **Another port** (Go or Rust) for gateways. The conformance vectors already define correctness.
- **Coincidence warnings for agent amounts** in large contexts. `trace` reports its own coincidence rate; agents don't yet.

## Gotchas

- **`_fetch_rule` identity.** In `monitor.py`, `_fetch_rule` is a distinct frozenset object, and `_rule_level` tells it apart from `auto_sources` by identity (`is`). Don't simplify it into an equal set.
- **Fetch-rule measurement.** `clean_eval.py` counts only write calls, so the fetch rule was measured with a separate diagnostic.
- **Python–TS parity.** The TS port has found real Python bugs before: an fsum overflow, and redaction re-hashing its own `sha256:` prefix. When outputs differ, check both sides.
- **Paths in results.** Results JSON must not contain local absolute paths; `benchmarks/competitors/run.py` writes repo-relative ones.
- **Stubbed adapter tests.** `tests/test_adapters_stubbed.py` runs the adapters against stand-in framework modules so coverage stays above 95% without the SDKs installed.
