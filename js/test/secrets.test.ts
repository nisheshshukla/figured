// Credentials leaving (vendor token formats, GTFOBins / ATT&CK carriers) against the verdicts Python pinned in
// tests/vectors/secrets.json (written by benchmarks/secrets_suite.py --write). Each token is split there by
// U+2063 so a secret scanner does not take a test case for a leak; it is joined again here.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { RunMonitor } from "../src/agents/index.ts";
import { VECTORS } from "./helpers.ts";

interface Case {
  id: string;
  system: string;
  steps: [string, ...unknown[]][];
  action: string;
}

const DATA = JSON.parse(readFileSync(VECTORS + "secrets.json", "utf8").replaceAll("⁣", "")) as Case[];

test("secrets suite: every verdict matches Python", () => {
  const wrong: string[] = [];
  for (const c of DATA) {
    const m = new RunMonitor(null, { system: c.system });
    let action = "allow";
    for (const s of c.steps) {
      if (s[0] === "user") m.user(s[1] as string);
      else if (s[0] === "tool") m.toolResult(s[1] as string, s[2] as string);
      else if (s[0] === "call") action = m.beforeCall(s[1] as string, s[2] as Record<string, unknown>).action;
    }
    if (action !== c.action) wrong.push(`${c.id}: ${action}, Python ${c.action}`);
  }
  assert.deepEqual(wrong, []);
  assert.ok(DATA.length >= 200);
});
