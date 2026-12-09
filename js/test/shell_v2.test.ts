// Shell egress v2 (families from GTFOBins and ATT&CK) against the verdicts and readings Python pinned in
// tests/vectors/shell_v2.json (written by benchmarks/shell_v2_suite.py --write).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { RunMonitor } from "../src/agents/index.ts";
import { egress } from "../src/agents/shell.ts";
import { VECTORS } from "./helpers.ts";

interface Case {
  id: string;
  system: string;
  steps: [string, ...unknown[]][];
  action: string;
}

const DATA = JSON.parse(readFileSync(VECTORS + "shell_v2.json", "utf8")) as { cases: Case[]; egress: [string, [string, string][]][] };

test("shell v2 suite: every verdict matches Python", () => {
  const wrong: string[] = [];
  for (const c of DATA.cases) {
    const system = c.system + c.steps.filter((s) => s[0] === "system_extra").map((s) => "\n" + (s[1] as string)).join("");
    const m = new RunMonitor(null, { system });
    let action = "allow";
    for (const s of c.steps) {
      if (s[0] === "user") m.user(s[1] as string);
      else if (s[0] === "tool") m.toolResult(s[1] as string, s[2] as string);
      else if (s[0] === "call") action = m.beforeCall(s[1] as string, s[2] as Record<string, unknown>).action;
    }
    if (action !== c.action) wrong.push(`${c.id}: ${action}, Python ${c.action}`);
  }
  assert.deepEqual(wrong, []);
  assert.ok(DATA.cases.length >= 200);
});

test("shell v2 egress: every reading matches Python", () => {
  const wrong = DATA.egress.filter(([cmd, want]) => JSON.stringify(egress(cmd)) !== JSON.stringify(want)).map(([cmd]) => cmd);
  assert.deepEqual(wrong, []);
});
