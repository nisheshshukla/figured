// The shape suite's verdicts (tests/vectors/shapes.json, written by benchmarks/shape_suite.py --write):
// TypeScript must reach the same verdict as Python on every case.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { RunMonitor } from "../src/agents/index.ts";
import { addressable } from "../src/agents/values.ts";
import { VECTORS } from "./helpers.ts";

interface Case {
  id: string;
  system: string;
  steps: [string, ...unknown[]][];
  action: string;
}

const CASES = JSON.parse(readFileSync(VECTORS + "shapes.json", "utf8")) as Case[];

test("shape suite: every verdict matches Python", () => {
  const wrong: string[] = [];
  for (const c of CASES) {
    const m = new RunMonitor(null, { system: c.system });
    let action = "allow";
    for (const s of c.steps) {
      if (s[0] === "user") m.user(s[1] as string);
      else if (s[0] === "tool") m.toolResult(s[1] as string, s[2] as string);
      else action = m.beforeCall(s[1] as string, s[2] as Record<string, unknown>).action;
    }
    if (action !== c.action) wrong.push(`${c.id}: ${action}, Python ${c.action}`);
  }
  assert.deepEqual(wrong, []);
});

test("shape suite: addresses recognised by shape as in Python", () => {
  const probes = JSON.parse(readFileSync(VECTORS + "addressable.json", "utf8")) as [string, boolean][];
  assert.deepEqual(probes.map(([v]) => [v, addressable(v)]), probes);
});
