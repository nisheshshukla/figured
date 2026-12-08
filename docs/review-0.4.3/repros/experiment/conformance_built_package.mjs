// Runtime-agnostic conformance run: every shared vector through the BUILT package (dist/esm), compared
// field by field with Python's reports. `read(path)` returns a file's text.
import { trace, Policy } from "./dist/esm/index.js";
import { AgentPolicy, RunMonitor, checkRun } from "./dist/esm/agents/index.js";
import { loads } from "./dist/esm/py.js";

const camel = (obj) => { const out = {}; for (const [k, v] of Object.entries(obj ?? {})) out[k.replace(/_([a-z])/g, (_, c) => c.toUpperCase())] = v; return out; };
function diff(got, want, path = "", out = []) {
  if (out.length > 5) return out;
  if (typeof want === "number" && typeof got === "number") { if (!(got === want || (Number.isNaN(got) && Number.isNaN(want)))) out.push(`${path}: got ${got}, want ${want}`); }
  else if (Array.isArray(want)) {
    if (!Array.isArray(got)) out.push(`${path}: not an array`);
    else { if (got.length !== want.length) out.push(`${path}: got ${got.length} items, want ${want.length}`); for (let i = 0; i < Math.min(got.length, want.length); i++) diff(got[i], want[i], `${path}[${i}]`, out); }
  } else if (want !== null && typeof want === "object") {
    if (got === null || typeof got !== "object" || Array.isArray(got)) out.push(`${path}: not an object`);
    else for (const k of new Set([...Object.keys(want), ...Object.keys(got)])) {
      if (!(k in got)) out.push(`${path}.${k}: missing`); else if (!(k in want)) out.push(`${path}.${k}: unexpected`); else diff(got[k], want[k], `${path}.${k}`, out);
    }
  } else if (got !== want) out.push(`${path}: got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`);
  return out;
}

export function run(read) {
  const V = "tests/vectors/", D = "tests/data/";
  const REPORTS = JSON.parse(read(V + "reports.json"));
  const py = (p) => loads(read(p));
  const POL = JSON.parse(read(V + "sample_policies.json"));
  const TAU = AgentPolicy.build(camel(POL.tau)), ADOJO = AgentPolicy.build(camel(POL.agentdojo));
  const fails = []; let n = 0;
  const conform = (kind, id, got) => { n++; const want = REPORTS[kind][id]; const p = want ? diff(JSON.parse(JSON.stringify(got)), want) : ["no Python report"]; if (p.length) fails.push(`${kind}/${id}: ${p[0]}`); };
  const guard = (kind, id, f) => { try { conform(kind, id, f()); } catch (e) { n++; fails.push(`${kind}/${id}: THREW ${e && e.message}`); } };

  for (const v of JSON.parse(read(V + "core.json"))) guard("trace", "core/" + v.name, () => trace(v.text, v.rows, { results: v.results, ...camel(v.policy ?? {}) }));
  for (const p of JSON.parse(read(V + "trace_probes.json"))) guard("trace", "probe/" + p.id, () => {
    const kw = camel(p.policy);
    if (kw.policy && typeof kw.policy === "object" && "__policy__" in kw.policy) { const d = camel(kw.policy.__policy__); kw.policy = new Policy({ ...d }); }
    return trace(p.text, p.rows, kw);
  });
  for (const v of py(V + "agents.json")) guard("agents", "vector/" + v.name, () => ({ report: checkRun(v.messages).toDict() }));
  for (const p of py(V + "probes.json")) guard("agents", "probe/" + p.id, () => {
    const m = new RunMonitor(p.policy && Object.keys(p.policy).length ? AgentPolicy.build(camel(p.policy)) : null, { system: p.system, tools: p.tools });
    let action = null;
    for (const s of p.steps) {
      if (s[0] === "system") m.system(s[1]); else if (s[0] === "user") m.user(s[1]); else if (s[0] === "assistant") m.assistant(s[1]);
      else if (s[0] === "tool") m.toolResult(s[1], s[2], s[3]); else if (s[0] === "call") action = m.beforeCall(s[1], s[2], s[3]).action;
    }
    return { action, report: m.report().toDict() };
  });
  const SAMPLE = py(D + "taubench_sample.json");
  for (const r of SAMPLE.runs) guard("agents", "tau/" + r.id, () => ({ report: checkRun(r.messages, TAU, { tools: SAMPLE.tools[r.domain] }).toDict() }));
  for (const name of JSON.parse(read("adojo_manifest.json"))) guard("agents", "agentdojo/" + name, () => ({ report: checkRun(py(D + "agentdojo_sample/" + name).messages, ADOJO).toDict() }));
  const expected = Object.keys(REPORTS.trace).length + Object.keys(REPORTS.agents).length;
  return { ran: n, expected, failed: fails.length, fails: fails.slice(0, 8) };
}
