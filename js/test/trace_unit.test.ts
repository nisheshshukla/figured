// Port of tests/test_trace.py. (Named trace_unit because trace.test.ts runs the shared vectors.)
import { test } from "node:test";
import assert from "node:assert/strict";
import { LENIENT, STRICT, Policy, trace } from "../src/index.ts";

const ROWS = [
  { state: "Utah", income: 79243.4 },
  { state: "Nevada", income: 68303.1 },
];

test("report shape and explanations", () => {
  const r = trace("Utah's median is $79,243, about $10,940 above Nevada.", ROWS, { derivations: "all" });
  assert.ok(r.ok && r.checked === 2 && r.evidenceCells === 2);
  const kinds = Object.fromEntries(r.grounded.filter((x) => x.match).map((x) => [x.literal, x.match!.kind]));
  assert.deepEqual(kinds, { "$79,243": "cell", "$10,940": "difference" });
  const diff = r.grounded.find((x) => x.literal === "$10,940")!;
  assert.ok(diff.match !== null && diff.match.explanation.includes("income[Utah] − income[Nevada]"));
  const text = r.explain();
  assert.ok(text.startsWith("OK · 2 checked") && text.includes("difference"), text);
  const d = r.toDict();
  assert.ok(d.ok === true && d.figures[1]!.match!.kind === "difference");
  // Python also checks repr(r) == "Report(ok=True, checked=2, ungrounded=[])"; the TS Report has no repr
});

test("caveat names figures and counts overflow", () => {
  const r = trace("Figures: 111,111 and 222,222 and 333,333 and 444,444 and 555,555 and 666,666.", [{ x: 1.0 }]);
  assert.equal(r.ungrounded.length, 6);
  assert.ok(r.caveat().startsWith("Note: these figures could not be traced to the data: 111,111, 222,222"));
  assert.ok(r.caveat().includes("and 2 more"));
  assert.equal(trace("fine", [{ x: 1.0 }]).caveat(), "");
});

test("derivations can be restricted", () => {
  const text = "Utah is about $10,940 above Nevada.";
  assert.ok(trace(text, ROWS, { derivations: "all" }).ok);
  assert.deepEqual(trace(text, ROWS).ungrounded, ["$10,940"]); // pairwise arithmetic is opt-in
  const r = trace(text, ROWS, { derivations: ["cell"] });
  assert.deepEqual(r.ungrounded, ["$10,940"]);
});

test("unknown policy option is an error", () => {
  assert.throws(() => trace("x", ROWS, { tolerance: 0.1 } as any), { name: "TypeError", message: /unknown policy option/ });
});

test("policy objects and overrides compose", () => {
  assert.ok(STRICT.relTolerance < new Policy().relTolerance && new Policy().relTolerance < LENIENT.relTolerance);
  const text = "About 12% of households, roughly $79,900 median.";
  assert.ok(trace(text, ROWS, { policy: LENIENT }).ok);
  const r = trace(text, ROWS, { policy: STRICT });
  assert.deepEqual(r.ungrounded, ["12%", "$79,900"]);
  assert.deepEqual(trace(text, ROWS, { policy: STRICT, relTolerance: 0.01 }).ungrounded, ["12%"]);
});

test("abs tolerance helps small values", () => {
  const rows = [{ share: 0.31 }];
  assert.deepEqual(trace("share of 0.3", rows, { ignoreBelow: 0.0 }).ungrounded, ["0.3"]);
  assert.ok(trace("share of 0.3", rows, { ignoreBelow: 0.0, absTolerance: 0.02 }).ok);
});

test("ignoreBelow and years are configurable", () => {
  const rows = [{ n: 5.0 }];
  assert.equal(trace("5 of 2020", rows).checked, 0);
  const r = trace("5 of 2020", rows, { ignoreBelow: 0.0, ignoreYears: false });
  assert.ok(r.checked === 2);
  assert.deepEqual(r.ungrounded, ["2020"]);
});

test("pairwise cap limits work, not correctness of cells", () => {
  const rows = Array.from({ length: 199 }, (_, i) => ({ v: (i + 1) * 1000 }));
  const r = trace("The row holds 150,000.", rows, { maxRows: 5, maxCells: 5 });
  assert.ok(r.ok && r.grounded[0]!.match !== null && r.grounded[0]!.match.kind === "cell");
});

test("best match prefers simplest derivation", () => {
  const rows = [{ a: 1000000.0, b: 2000000.0, c: 1000000.0 }];
  const r = trace("The value is 1,000,000.", rows);
  assert.ok(r.grounded[0]!.match !== null && r.grounded[0]!.match.kind === "cell");
});

test("ratio kind for plain fraction", () => {
  const rows = [{ a: 300.0, b: 100.0 }];
  const r = trace("The ratio is 3.0 to one, which is 300 units.", rows, { ignoreBelow: 0.0, derivations: "all" });
  const kinds = r.grounded.filter((x) => x.match).map((x) => x.match!.kind);
  assert.ok(kinds[0] === "ratio" && kinds[1] === "cell");
});
