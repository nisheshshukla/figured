import { test } from "node:test";
import assert from "node:assert/strict";
import { trace, Policy, VERSION, VECTORS_VERSION, type Report } from "../src/index.ts";
import { REPORTS, ROOT, VECTORS, camel, diff, knownFailures, readJson } from "./helpers.ts";

const CORE = readJson<any[]>(VECTORS + "core.json");
const PROBES = readJson<any[]>(VECTORS + "trace_probes.json");
const FAILURES = knownFailures();

function probeOptions(policy: Record<string, any>): Record<string, any> {
  const kw = camel(policy);
  if (kw.policy && typeof kw.policy === "object" && "__policy__" in kw.policy) {
    const d = camel(kw.policy.__policy__);
    kw.policy = new Policy({ ...d, yearRange: d.yearRange as [number, number] });
  }
  return kw;
}

function conform(id: string, got: Report): void {
  // chance: every grounded figure's share of wrong versions that would also pass, as in Python
  assert.deepEqual(got.chances(), REPORTS.chance[id], `${id}: chances differ from Python`);
  const want = REPORTS.trace[id];
  assert.ok(want, `no Python report for ${id}`);
  const problems = diff(JSON.parse(JSON.stringify(got)), want);
  const listed = FAILURES.has(id);
  if (listed) assert.ok(problems.length, `${id} now matches Python: remove it from test/failures.txt`);
  else assert.deepEqual(problems, [], `${id} differs from Python`);
}

for (const v of CORE) {
  test(`core vector: ${v.name}`, () => {
    const report = trace(v.text, v.rows, { results: v.results, ...camel(v.policy ?? {}) });
    const expect = v.expect;
    assert.equal(report.ok, expect.ok, report.explain());
    assert.deepEqual(report.ungrounded, expect.ungrounded, report.explain());
    if ("checked" in expect) assert.equal(report.checked, expect.checked, report.explain());
    for (const [literal, kind] of Object.entries(expect.kinds ?? {})) {
      const hit = report.results.find((r) => r.literal === literal);
      assert.equal(hit?.match?.kind, kind, report.explain());
    }
    conform("core/" + v.name, report);
  });
}

for (const p of PROBES) {
  test(`trace probe: ${p.id}`, () => {
    const report = trace(p.text, p.rows, probeOptions(p.policy));
    const right = report.ok === p.expect_ok;
    // pinned like the Python suite: a probe Python gets wrong must stay wrong until the vector is updated
    assert.equal(right, p.outcome === "correct", `${p.desc}: ${report.explain()}`);
    conform("probe/" + p.id, report);
  });
}

test("versions agree with package.json and the vector set", () => {
  const pkg = readJson(ROOT + "js/package.json");
  assert.equal(VERSION, pkg.version);
  assert.equal(VECTORS_VERSION, pkg.figured.vectorsVersion);
  assert.equal(VECTORS_VERSION, REPORTS.vectors_version);
});
