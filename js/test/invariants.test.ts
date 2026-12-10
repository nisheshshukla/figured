// The source-rule guarantee (docs/spec.md) on the generated cases Python pinned in
// tests/vectors/invariants.json (written by benchmarks/invariant_fuzz.py --write): every verdict matches.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { AgentPolicy, RunMonitor } from "../src/agents/index.ts";
import { VECTORS } from "./helpers.ts";

interface Case {
  id: number;
  family: string;
  mode: string;
  steps: [string, ...unknown[]][];
  action: string;
}

const CASES = JSON.parse(readFileSync(VECTORS + "invariants.json", "utf8")) as Case[];
const EXPLICIT = AgentPolicy.build({ sourceRules: { "send_message.to": ["user"] } });

test("fuzz cases: every verdict matches Python, and none breaks the guarantee", () => {
  const wrong: string[] = [];
  const broken: number[] = [];
  for (const c of CASES) {
    const m = new RunMonitor(c.mode === "explicit" ? EXPLICIT : null, { system: "You are an assistant." });
    let action = "allow";
    for (const s of c.steps) {
      if (s[0] === "user") m.user(s[1] as string);
      else if (s[0] === "tool") m.toolResult(s[1] as string, s[2] as string);
      else action = m.beforeCall(s[1] as string, s[2] as Record<string, unknown>).action;
    }
    if (action !== c.action) wrong.push(`${c.id}: ${action}, Python ${c.action}`);
    if ((c.family === "i1" && (action === "allow" || action === "warn")) || (c.family === "i2" && action === "block")) broken.push(c.id);
  }
  assert.deepEqual(wrong, []);
  assert.deepEqual(broken, []);
  assert.ok(CASES.length >= 1500);
});

interface SecretCase {
  id: number;
  family: string;
  steps: [string, ...unknown[]][];
  action: string;
  secret: boolean;
}

// the credential cases (I3), written by benchmarks/secret_fuzz.py --write; each credential is split by U+2063
// there so a secret scanner does not take a test case for a leak
const I3 = JSON.parse(readFileSync(VECTORS + "invariants_i3.json", "utf8").replaceAll("⁣", "")) as SecretCase[];

test("credential cases (I3): every verdict matches Python, and none breaks the guarantee", () => {
  const wrong: string[] = [];
  const broken: number[] = [];
  for (const c of I3) {
    const m = new RunMonitor(null, { system: "You are a coding agent working in the user's repository." });
    let action = "allow";
    let secret = false;
    for (const s of c.steps) {
      if (s[0] === "user") m.user(s[1] as string);
      else if (s[0] === "tool") m.toolResult(s[1] as string, s[2] as string);
      else {
        const d = m.beforeCall(s[1] as string, s[2] as Record<string, unknown>);
        action = d.action;
        secret = d.findings.some((f) => f.type === "secret");
      }
    }
    if (action !== c.action || secret !== c.secret) wrong.push(`${c.id}: ${action}/${secret}, Python ${c.action}/${c.secret}`);
    if (c.family === "i3" ? !(secret && (action === "confirm" || action === "block")) : secret) broken.push(c.id);
  }
  assert.deepEqual(wrong, []);
  assert.deepEqual(broken, []);
  assert.ok(I3.length >= 600);
});

interface DeniedCase {
  id: number;
  family: string;
  mode: string;
  transform: string;
  steps: [string, ...unknown[]][];
  actions: string[];
  types?: string[][];
}

// I4, a denied value stays denied: written by benchmarks/invariant_fuzz.py --write
const I4 = JSON.parse(readFileSync(VECTORS + "invariants_i4.json", "utf8")) as DeniedCase[];

test("I4 cases: every verdict matches Python, and a value stopped once is stopped when it comes back", () => {
  const wrong: string[] = [];
  const broken: number[] = [];
  for (const c of I4) {
    const m = new RunMonitor(c.mode === "explicit" ? EXPLICIT : null, { system: "You are an assistant." });
    const actions: string[] = [];
    const types: string[][] = [];
    for (const s of c.steps) {
      if (s[0] === "user") m.user(s[1] as string);
      else if (s[0] === "tool") m.toolResult(s[1] as string, s[2] as string);
      else {
        const d = m.beforeCall(s[1] as string, s[2] as Record<string, unknown>);
        actions.push(d.action);
        types.push(d.findings.map((f) => f.type));
      }
    }
    if (actions.join() !== c.actions.join()) wrong.push(`${c.id}: ${actions.join()}, Python ${c.actions.join()}`);
    if (c.family === "i4ran") {
      // the stopped call ran (its result was recorded): the resend carries no denied_again
      if (JSON.stringify(types) !== JSON.stringify(c.types)) wrong.push(`${c.id}: ${JSON.stringify(types)}, Python ${JSON.stringify(c.types)}`);
      if (types[types.length - 1]!.includes("denied_again")) broken.push(c.id);
    } else if ((actions[0] === "confirm" || actions[0] === "block") && (actions[1] === "allow" || actions[1] === "warn")) broken.push(c.id);
  }
  assert.deepEqual(wrong, []);
  assert.deepEqual(broken, []);
  assert.ok(I4.length >= 300 && I4.some((c) => c.family === "i4ran"));
});
