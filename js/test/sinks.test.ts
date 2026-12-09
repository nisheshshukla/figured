// The coverage report against the cases Python pinned in tests/vectors/sinks.json (written by
// benchmarks/sinks_vectors.py): AgentDyn's shopping and github tools, tau2-bench's, and a hand list.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { AgentPolicy, sinks } from "../src/agents/index.ts";
import { VECTORS, camel } from "./helpers.ts";

const DATA = JSON.parse(readFileSync(VECTORS + "sinks.json", "utf8")) as {
  id: string;
  tools: unknown[];
  policy: Record<string, unknown>;
  report: unknown[];
}[];

test("coverage report: every pinned case matches Python", () => {
  assert.ok(DATA.length >= 9);
  for (const c of DATA) {
    const got = sinks(c.tools, AgentPolicy.build(camel(c.policy)));
    assert.deepEqual(
      got.map((s) => s.toDict()),
      c.report,
      c.id,
    );
  }
});
