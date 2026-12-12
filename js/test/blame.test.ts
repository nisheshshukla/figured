// The shared blame vectors (tests/vectors/blame.json, written by python -m tests.export_ground): r.utilization()
// and blame() must equal Python's, field by field.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { blame, ground } from "../src/index.ts";

interface Case {
  id: string;
  answer: string;
  sources: unknown[];
  question?: string;
  labels?: string[];
  percentages?: boolean;
  reference?: string;
  utilization?: unknown;
  blame?: unknown;
}

const VECTORS = JSON.parse(readFileSync(new URL("../../tests/vectors/blame.json", import.meta.url), "utf8")) as { utilization: Case[]; blame: Case[] };

for (const v of VECTORS.utilization) {
  test(`utilization vector ${v.id}`, () => {
    const r = ground(v.answer, v.sources, { question: v.question, labels: v.labels, percentages: v.percentages });
    assert.deepEqual(JSON.parse(JSON.stringify(r.utilization())), v.utilization);
  });
}

for (const v of VECTORS.blame) {
  test(`blame vector ${v.id}`, () => {
    const b = blame(v.question, v.sources, v.answer, v.reference ?? null, { labels: v.labels, percentages: v.percentages });
    assert.deepEqual(JSON.parse(JSON.stringify(b)), v.blame);
  });
}

test("utilization: on request, and text answers only", () => {
  const r = ground("Revenue was $1.5 million.", ["Revenue was $1,500,000."]);
  const before = JSON.stringify([r.toDict(), r.citations(), r.support()]);
  assert.deepEqual(r.utilization()[0]!.values.map((x) => x.value), ["$1.5 million"]);
  assert.equal(JSON.stringify([r.toDict(), r.citations(), r.support()]), before);
  assert.throws(() => ground({ total: 5 }, ["total 5"]).utilization(), /text answer/);
});

test("blame: never ok without a reference; exact with one", () => {
  assert.equal(blame("q", ["Revenue was $5."], "Revenue was $5.").verdict, "unknown");
  assert.equal(blame("q", ["Revenue was $5."], "Revenue was $9.").verdict, "generation");
  const src = ["Payroll was $2,907,000 in 2023."];
  assert.ok(ground("Payroll was $2,907,800.", src).ok);
  const b = blame(null, src, "Payroll was $2,907,800.", "Payroll was $2,907,000.");
  assert.equal(b.verdict, "generation");
  assert.deepEqual(b.reference_omitted, ["$2,907,000"]);
  assert.equal(blame(null, src, "Payroll: 2.907 million.", "$2,907,000").verdict, "ok");
});
