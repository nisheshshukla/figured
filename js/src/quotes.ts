/**
 * Quotations in an answer, matched word for word against its sources (`ground(..., { quotes: true })`). The
 * mirror of figured/quotes.py.
 *
 * A quotation is text between straight double quotes ("...") or curly ones (“...”), on one line, at most 600
 * characters, holding a letter or a digit. It stands in a source when the source writes it, case, white space
 * and punctuation aside: both are ASCII-lowercased and every character but ASCII letters and digits is dropped.
 * Across an ellipsis ("...", "…") or an editor's bracket ("[…]", "[the court]"), its parts must stand in one
 * source, in order. The question counts as a source, after the sources; the answer never does.
 *
 * Everything here is ASCII, and positions count code points, so Python and TypeScript read alike.
 */

import { Finding, ValueCheck } from "./agents/monitor.ts";
import { finditer } from "./py.ts";
import { support as supportRows, type SupportSentence } from "./support.ts";

// the u flag counts code points, as Python does, for the 600 characters
const QUOTE = /"([^"\n]{1,600})"|“([^“”\n]{1,600})”/u;
// an ellipsis or an editor's bracket inside a quotation: the parts on either side must stand in order
const ELIDE = /\.\.\.|…|\[[^\]\n]*\]/;
const ALNUM = /[a-z0-9]+/g;
const LONG = 2000; // characters: a longer source is flattened once, for every quotation checked against it

const asciiLower = (s: string): string => s.replace(/[A-Z]/g, (c) => c.toLowerCase());

/**
 * Each quotation in `text`: where it stands (UTF-16 offsets), its marks included, and its flattened parts
 * (one, unless it elides).
 */
export function quotations(text: string): [number, number, string[]][] {
  const out: [number, number, string[]][] = [];
  for (const m of finditer(QUOTE, text)) {
    const inner = m[1] ?? m[2]!;
    const parts = inner
      .split(ELIDE)
      .map(flat)
      .filter((p) => p);
    if (parts.length) out.push([m.index, m.index + m[0].length, parts]);
  }
  return out;
}

/** `s` ASCII-lowercased, with every character but ASCII letters and digits dropped. */
export function flat(s: string): string {
  return (asciiLower(s).match(ALNUM) ?? []).join("");
}

const FLATS = new Map<string, string>(); // the last 64 long sources, flattened

/** `flat(s)`; a long source once. */
export function flatSource(s: string): string {
  if (s.length <= LONG) return flat(s);
  let f = FLATS.get(s);
  if (f === undefined) {
    f = flat(s);
    if (FLATS.size >= 64) FLATS.delete(FLATS.keys().next().value!);
    FLATS.set(s, f);
  }
  return f;
}

/** Where `parts` stand in order in a flattened text: the first part's start and the last part's end. */
export function held(parts: readonly string[], flattened: string): [number, number] | null {
  let at = 0;
  let first = -1;
  for (const p of parts) {
    const k = flattened.indexOf(p, at);
    if (k < 0) return null;
    if (first < 0) first = k;
    at = k + p.length;
  }
  return [first, at];
}

/** Where the quotation `parts` stands in `raw` itself, in code points: from its first letter or digit to its last. */
export function span(raw: string, parts: readonly string[]): [number, number] | null {
  const where = held(parts, flatSource(raw));
  if (where === null) return null;
  const kept: number[] = []; // the code point index of each character `flat` keeps
  let cp = 0;
  for (const ch of raw) {
    const c = ch.charCodeAt(0);
    if (ch.length === 1 && ((c >= 48 && c <= 57) || (c >= 65 && c <= 90) || (c >= 97 && c <= 122))) kept.push(cp);
    cp++;
  }
  return [kept[where[0]]!, kept[where[1] - 1]! + 1];
}

/** The reference of the first of `given` ([reference, text] pairs) that holds the quotation, if any. */
export function holder(parts: readonly string[], given: readonly (readonly [string, string])[]): string | null {
  for (const [ref, raw] of given) if (held(parts, flatSource(raw)) !== null) return ref;
  return null;
}

/** A sourced quotation's place in its source, with up to 40 characters either side, as `citations()` gives a value's. */
export function quote(raw: string, text: string): { start: number; end: number; text: string } | null {
  const found = quotations(text);
  if (!found.length) return null;
  const where = span(raw, found[0]![2]);
  if (where === null) return null;
  const cps = Array.from(raw);
  const a = Math.max(0, where[0] - 40);
  const b = Math.min(cps.length, where[1] + 40);
  const shown = (a ? "…" : "") + cps.slice(a, b).join("").replace(/[ \t\n\r\f\v]+/g, " ").replace(/^ +| +$/g, "") + (b < cps.length ? "…" : "");
  return { start: where[0], end: where[1], text: shown };
}

export const WHY = "no source writes this quotation";

/**
 * A `quote` check for each quotation in `text`, against the sources (`tools`) and then the question (`asks`), as
 * [reference, text] pairs: sourced in the first that holds it, or else unsourced, with a `misquoted` finding
 * naming the closest source sentence.
 */
export function check(text: string, checks: ValueCheck[], findings: Finding[], tools: readonly [string, string][], asks: readonly [string, string][], step: number): void {
  for (const [s, e, parts] of quotations(text)) {
    const value = text.slice(s, e);
    const ref = holder(parts, [...tools, ...asks]);
    if (ref !== null) {
      checks.push(new ValueCheck(step, "text", value, "quote", "sourced", ref, "exact"));
      continue;
    }
    let why = WHY;
    let best: SupportSentence | null = null;
    for (const r of supportRows(value, tools, { minWords: 1 })) if (best === null || r.unsupported_share < best.unsupported_share) best = r;
    if (best !== null && best.quote) why += `; the closest, in ${best.source}: "${best.quote.text}"`;
    checks.push(new ValueCheck(step, "text", value, "quote", "unsourced", null, "verbatim", why));
    findings.push(new Finding("misquoted", "warn", step, `${value}: ${why}`, "text"));
  }
}
