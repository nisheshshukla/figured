// Numbers as CLDR writes them (rendered by ICU from FeTaQA dev cells) against the verdicts Python pinned in
// tests/vectors/numfmt.json (written by benchmarks/numfmt_suite.py --write).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { trace } from "../src/index.ts";
import { loads } from "../src/py.ts";
import { VECTORS } from "./helpers.ts";

interface Case {
  id: number;
  rows: unknown;
  correct: string;
  pct7: string | null;
  swap: string | null;
  expect: { grounded: boolean; pct7_caught: boolean | null; swap_caught: boolean | null };
}

const SENTENCE = ["The value was ", "."] as const;
const AT = SENTENCE[0].length;
// loads keeps integral floats as floats, as Python reads them
const DATA = loads(readFileSync(VECTORS + "numfmt.json", "utf8")) as { cases: Case[] };

function grounded(r: string, rows: unknown): boolean {
  const digits = [...r].flatMap((ch, k) => (/\p{Nd}/u.test(ch) ? [k] : []));
  const ds = AT + digits[0]!, de = AT + digits[digits.length - 1]! + 1;
  const rep = trace(SENTENCE[0] + r + SENTENCE[1], rows);
  return rep.results.some((x) => x.status === "grounded" && x.figure.start <= ds && x.figure.end >= de);
}

function caught(r: string, rows: unknown): boolean {
  const e = AT + r.length;
  const rep = trace(SENTENCE[0] + r + SENTENCE[1], rows);
  return rep.results.some((x) => x.status === "ungrounded" && x.figure.start < e && x.figure.end > AT);
}

test("CLDR number formats: every verdict matches Python", () => {
  assert.ok(DATA.cases.length > 1000);
  const wrong: string[] = [];
  for (const c of DATA.cases) {
    const got = {
      grounded: grounded(c.correct, c.rows),
      pct7_caught: c.pct7 ? caught(c.pct7, c.rows) : null,
      swap_caught: c.swap ? caught(c.swap, c.rows) : null,
    };
    for (const k of ["grounded", "pct7_caught", "swap_caught"] as const)
      if (got[k] !== c.expect[k]) wrong.push(`${c.id} ${k}: ${got[k]}, Python ${c.expect[k]} (${c.correct})`);
  }
  assert.deepEqual(wrong.slice(0, 20), []);
});
