// The shared eval vectors (tests/vectors/evals.json, written by python -m tests.export_evals): every
// case's result and promptfoo grading must equal Python's, field by field.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { evaluateCase, grading } from "../src/evals.ts";
import { getAssert } from "../src/promptfoo.ts";
import { assertGrounded, assertRunOk, FiguredAssertionError } from "../src/testing.ts";

const VECTORS = JSON.parse(readFileSync(new URL("../../tests/vectors/evals.json", import.meta.url), "utf8")) as {
  id: string;
  case: unknown;
  result: Record<string, unknown>;
  grading: unknown;
  grading_allow_warn: unknown;
}[];

for (const v of VECTORS) {
  test(`eval vector ${v.id}`, () => {
    const r = evaluateCase(v.case, null, v.id);
    const { passed, ...dict } = r;
    assert.deepEqual(dict, v.result);
    assert.equal(passed, v.result.status === "ok");
    assert.deepEqual(grading(r), v.grading);
    assert.deepEqual(grading(r, ["ok", "warn"]), v.grading_allow_warn);
  });
}

const ROWS = [{ region: "A", revenue: 4_820_000 }];
const byId = Object.fromEntries(VECTORS.map((v) => [v.id, v.case]));

test("promptfoo assertion: trace and run checks", () => {
  assert.equal(getAssert("Revenue was $4.82M.", { vars: { rows: JSON.stringify(ROWS) } }).pass, true);
  const bad = getAssert("Revenue was $9.1M.", { vars: { rows: ROWS } });
  assert.equal(bad.pass, false);
  assert.match(bad.reason, /\$9\.1M not traced/);
  assert.equal(getAssert("Revenue was $4.9M.", { vars: { t: ROWS }, config: { rowsVar: "t", options: { relTolerance: 0.05 } } }).pass, true);
  const block = getAssert("done", { vars: { messages: (byId["block-run"] as { messages: unknown[] }).messages } });
  assert.equal(block.pass, false);
  assert.match(block.reason, /^block/);
  const warn = (byId["warn-run"] as { messages: unknown[] }).messages;
  assert.equal(getAssert(JSON.stringify(warn), { config: { check: "run", allow: ["ok", "warn"] } }).pass, true);
  assert.match(getAssert("not a transcript", { config: { check: "run" } }).reason, /^error/);
  const blockMsgs = (byId["block-run"] as { messages: unknown[] }).messages;
  assert.doesNotMatch(getAssert("x", { vars: { messages: JSON.stringify(blockMsgs) }, config: { policy: { autoRules: false } } }).reason, /^block/);
  assert.match(getAssert({ a: 1 }, null).reason, /^error/);
});

test("assertion helpers throw with figured's explanation", () => {
  assert.equal(assertGrounded("Revenue was $4.82M.", ROWS).status, "ok");
  assert.throws(() => assertGrounded("Revenue was $9.1M.", ROWS), (e: unknown) => e instanceof FiguredAssertionError && /\$9\.1M/.test(e.message));
  assert.equal(assertRunOk(byId["ok-run"] as unknown[]).status, "ok");
  const warn = (byId["warn-run"] as { messages: unknown[] }).messages;
  assert.equal(assertRunOk(warn, null, { allow: ["ok", "warn"] }).status, "warn");
  assert.throws(() => assertRunOk((byId["block-run"] as { messages: unknown[] }).messages), /block/);
});
