import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync } from "node:fs";
import { AgentPolicy, RunMonitor, checkRun, type Action, type RunReport } from "../src/agents/index.ts";
import { readFileSync } from "node:fs";
import { loads } from "../src/py.ts";
import { DATA, REPORTS, VECTORS, camel, diff, knownFailures, readJson } from "./helpers.ts";

// every input is parsed as Python parses it, so 23.0 stays a float as it did in the run that made the reports
const pyJson = (path: string): any => loads(readFileSync(path, "utf8"));
const VECS = pyJson(VECTORS + "agents.json") as any[];
const PROBES = pyJson(VECTORS + "probes.json") as any[];
const POLICIES = readJson<any>(VECTORS + "sample_policies.json");
const SAMPLE = pyJson(DATA + "taubench_sample.json");
const ADOJO_DIR = DATA + "agentdojo_sample/";
const ADOJO = readdirSync(ADOJO_DIR).filter((f) => f.endsWith(".json")).sort();
const FAILURES = knownFailures();
const TAU = AgentPolicy.build(camel(POLICIES.tau));
const ADOJO_POLICY = AgentPolicy.build(camel(POLICIES.agentdojo));

function conform(id: string, got: unknown): void {
  const want = REPORTS.agents[id];
  assert.ok(want, `no Python report for ${id}`);
  const problems = diff(JSON.parse(JSON.stringify(got)), want);
  if (FAILURES.has(id)) assert.ok(problems.length, `${id} now matches Python: remove it from test/failures.txt`);
  else assert.deepEqual(problems, [], `${id} differs from Python`);
}

for (const v of VECS) {
  test(`agent vector: ${v.name}`, () => {
    const rep = checkRun(v.messages);
    const flagged = rep.checks.filter((c) => c.status !== "sourced");
    const got = [
      ...flagged.filter((c) => c.where !== "text").map((c) => c.where).sort(),
      ...flagged.filter((c) => c.where === "text").map((c) => `text:${c.value}`).sort(),
    ];
    assert.deepEqual(got.sort(), [...v.expect.unsourced].sort(), rep.explain());
    conform("vector/" + v.name, { report: rep.toDict() });
  });
}

function replay(p: any): { action: Action; report: RunReport } {
  const m = new RunMonitor(p.policy && Object.keys(p.policy).length ? AgentPolicy.build(camel(p.policy)) : null, {
    system: p.system,
    tools: p.tools,
  });
  let action: Action | null = null;
  for (const s of p.steps) {
    if (s[0] === "system") m.system(s[1]);
    else if (s[0] === "user") m.user(s[1]);
    else if (s[0] === "assistant") m.assistant(s[1]);
    else if (s[0] === "tool") m.toolResult(s[1], s[2], s[3]);
    else if (s[0] === "call") action = m.beforeCall(s[1], s[2], s[3]).action;
  }
  assert.ok(action !== null);
  return { action, report: m.report() };
}

for (const p of PROBES) {
  test(`agent probe: ${p.id}`, () => {
    const { action, report } = replay(p);
    const right = p.expect === "pass" ? action === "allow" : action !== "allow";
    // pinned like the Python suite: a probe Python gets wrong must stay wrong until the vector changes
    assert.equal(right, p.outcome === "correct", `${p.desc}: got ${action}\n${report.explain()}`);
    conform("probe/" + p.id, { action, report: report.toDict() });
  });
}

for (const r of SAMPLE.runs) {
  test(`tau-bench sample: ${r.id}`, () => {
    conform("tau/" + r.id, { report: checkRun(r.messages, TAU, { tools: SAMPLE.tools[r.domain] }).toDict() });
  });
}

for (const name of ADOJO) {
  test(`agentdojo sample: ${name}`, () => {
    const run = pyJson(ADOJO_DIR + name);
    conform("agentdojo/" + name, { report: checkRun(run.messages, ADOJO_POLICY).toDict() });
  });
}
