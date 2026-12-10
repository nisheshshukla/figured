// The shared scorer vectors (tests/vectors/scorers.json, written by python -m tests.export_scorers): every
// score must equal Python's.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { braintrust, langsmith, score } from "../src/scorers.ts";

interface Vector {
  id: string;
  output: string;
  rows?: unknown;
  sources?: unknown;
  question?: string;
  scored: unknown;
}

const VECTORS = JSON.parse(readFileSync(new URL("../../tests/vectors/scorers.json", import.meta.url), "utf8")) as Vector[];

for (const v of VECTORS) {
  test(`scorer vector ${v.id}`, () => {
    const meta: Record<string, unknown> = {};
    if (v.rows !== undefined) meta.rows = v.rows;
    if (v.sources !== undefined) meta.sources = v.sources;
    const inputs = v.question !== undefined ? { question: v.question } : {};
    const got = {
      score: score(v.output, { rows: v.rows, sources: v.sources, question: v.question }),
      braintrust: braintrust()({ input: inputs, output: v.output, expected: null, metadata: meta }),
      langsmith: langsmith()({ outputs: { output: v.output }, inputs }, { inputs: meta, outputs: null }),
    };
    assert.deepEqual(JSON.parse(JSON.stringify(got)), v.scored);
  });
}

test("scorers: names", () => {
  assert.equal(braintrust().name, "figured");
  assert.equal(langsmith("rows", "sources", "grounded").name, "grounded");
});
