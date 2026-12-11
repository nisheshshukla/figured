/**
 * Arithmetic an answer writes out, recomputed: "(14,920 + 15,570 + 17,769) / 3 = $16,420.33 million" is
 * 16,086.33. The same reader as figured/arithmetic.py, step for step; positions are UTF-16 offsets into the
 * text as given, compared only with other positions in the same answer.
 */

import { finditer, fixed, matchAt, re } from "./py.ts";

export type ArithmeticMode = "lenient" | "exact" | "off";
/** a quotient, mean or percentage may be this far off in "lenient" */
export const SLACK = 0.005;
/** what a token may start with; trimmed from literals and expressions */
export const SPACE = " \t\n\r\f\v";

const SP = String.raw`[ \t\n\r\f\v]`;
const NUM = String.raw`[0-9][0-9,]*(?:\.[0-9]+)?`;
const TOK = re(
  String.raw`(?P<num>[$€£¥](?:-(?P<minus>` + NUM + String.raw`)|\(-(?P<pminus>` + NUM + String.raw`)\))` +
    String.raw`|[$€£¥]` + SP + String.raw`?\((?P<neg>` + NUM + String.raw`)\)|[$€£¥]?` + SP + "?" + NUM + ")" +
    String.raw`(?:` + SP + String.raw`?(?P<scale>million|billion|thousand|bn|mn|m|k)(?![A-Za-z0-9_]))?(?P<pct>` + SP + String.raw`?%)?` +
    String.raw`|(?P<op>[-−+*/×÷x])|(?P<lp>[(\[])|(?P<rp>[)\]])|(?P<eq>=|≈)|(?P<ws>[ \t]+)`,
);
const SCALE: Record<string, number> = { million: 1e6, mn: 1e6, m: 1e6, billion: 1e9, bn: 1e9, thousand: 1e3, k: 1e3 };
const OPS: Record<string, string> = { "×": "*", x: "*", "÷": "/", "−": "-" };
const NOT_DIGIT = /[^0-9.]/g;
const YEAR_BRACKET = re(String.raw`\((?:19|20)[0-9]{2}\)`);
/** "19,51" or "0,1782": a decimal comma, which this reader does not take for a thousands separator */
const ODD_COMMA = /,(?![0-9]{3}(?![0-9]))/;
/** one step of a derivation written a line at a time: "Percentage Change = (4 / 14) * 100%" */
const LINE = re(String.raw`(?<![^\n])[ \t]*(?:[-*•][ \t]+)?([A-Za-z][^=\n]{0,80}?)?[ \t]*[=≈][ \t]*([^\n]+?)[ \t]*(?![^\n])`, "d");

function asciiLower(s: string): string {
  return s.replace(/[A-Z]/g, (c) => String.fromCharCode(c.charCodeAt(0) + 32));
}

/** s.strip(chars) */
export function strip(s: string, chars: string = SPACE): string {
  let a = 0;
  let b = s.length;
  while (a < b && chars.includes(s[a]!)) a++;
  while (b > a && chars.includes(s[b - 1]!)) b--;
  return s.slice(a, b);
}

export interface Num {
  /** as written, a bracketed amount negative */
  readonly value: number;
  /** 1e6 for "million" */
  readonly scale: number;
  /** the place value of the last digit written */
  readonly unit: number;
  readonly start: number;
  readonly end: number;
  readonly percent: boolean;
  readonly raw: string;
}

type NumTok = ["num", Num, number, number];
type Tok = NumTok | ["op", string, number, number] | ["(" | ")", null, number, number];
type Seg = Tok[];

/** Runs of numbers, operators, brackets and "=" with nothing else between them, cut at "=". With `lists`,
 * `text` is a whole line, which may start with a list's bullet. */
function runs(text: string, base = 0, lists = false): Seg[][] {
  const out: Seg[][] = [];
  let cur: Seg[] = [];
  let seg: Seg = [];
  let pos = 0;
  let skip = -1;
  for (const m of finditer(TOK, text)) {
    const g = m.groups!;
    const end = m.index + m[0].length;
    if (m.index < skip) {
      pos = end;
      continue;
    }
    if (m.index !== pos) {
      // something else between tokens ends the run
      if (seg.length || cur.length) out.push([...cur, seg]);
      cur = [];
      seg = [];
    }
    pos = end;
    if (g.ws !== undefined) continue;
    const a = base + m.index;
    const b = base + end;
    if (g.num !== undefined) {
      if (m.index > 0 && "0123456789".includes(text[m.index]!) && /[A-Za-z_^]/.test(text[m.index - 1]!)) {
        // "2^3 = 10 + 4 + 8", "CET1 = ...": an exponent, or a name's digits, ends the run
        if (seg.length || cur.length) out.push([...cur, seg]);
        cur = [];
        seg = [];
        continue;
      }
      const negative = g.neg ?? g.minus ?? g.pminus;
      const raw = negative ?? g.num;
      const digits = raw.replace(NOT_DIGIT, "");
      let v = Number(digits);
      if (!digits || Number.isNaN(v)) continue;
      if (negative !== undefined) v = -v;
      const dot = digits.indexOf(".");
      const dec = dot >= 0 ? digits.length - dot - 1 : 0;
      const sc = SCALE[asciiLower(g.scale ?? "")] ?? 1;
      seg.push(["num", { value: v, scale: sc, unit: 1 / 10 ** dec, start: a, end: b, percent: g.pct !== undefined, raw }, a, b]);
    } else if (g.op !== undefined) {
      if (lists && (g.op === "-" || g.op === "*") && bullet(text, m.index)) {
        // "- $3,287.0 million + ...": a list's bullet, not a minus
        if (seg.length || cur.length) out.push([...cur, seg]);
        cur = [];
        seg = [];
        continue;
      }
      seg.push(["op", OPS[g.op] ?? g.op, a, b]);
    } else if (g.lp !== undefined) {
      const last = seg[seg.length - 1];
      if (last !== undefined && last[0] === "num" && matchAt(YEAR_BRACKET, text, m.index) !== null) {
        skip = m.index + 6; // "$19686 (2012) * 1.05": the year labels the figure before it
        continue;
      }
      // "an increase of $1,149 thousand ($96,037 thousand - ...)": the figure before a bracket is a
      // statement; the bracket holds the arithmetic
      if (last !== undefined && last[0] === "num" && !cur.length) seg = [];
      seg.push(["(", null, a, b]);
    } else if (g.rp !== undefined) {
      seg.push([")", null, a, b]);
    } else if (g.eq !== undefined) {
      cur.push(seg);
      seg = [];
    }
  }
  if (seg.length || cur.length) out.push([...cur, seg]);
  return out;
}

/** A "-" or "*" that starts its line and is followed by a space marks a list item. */
function bullet(text: string, at: number): boolean {
  const start = text.lastIndexOf("\n", at - 1) + 1;
  const next = text.slice(at + 1, at + 2);
  return strip(text.slice(start, at), " \t") === "" && (next === " " || next === "\t");
}

function filled(c: Seg[]): number {
  return c.filter((g) => g.length).length;
}

function chains(text: string): Seg[][] {
  if (!text.includes("=") && !text.includes("≈")) return []; // a chain is cut at "="
  const out: Seg[][] = [];
  let start = 0;
  for (const line of text.split("\n")) {
    // only a line with "=" holds a chain
    if (line.includes("=") || line.includes("≈")) for (const c of runs(line, start, true)) if (filled(c) >= 2) out.push(c);
    start += line.length + 1;
  }
  // a derivation written one line at a time: "Percentage Change = (4 / 14) * 100%" then
  // "Percentage Change = 0.2857 * 100%": consecutive lines with the same label (or none) are one chain
  let prevLabel: string | null = null;
  let prevEnd = -2;
  let chain: Seg[] = [];
  for (const m of finditer(LINE, text)) {
    const label = asciiLower(strip(m[1] ?? ""));
    let lineNo = 0;
    for (let i = text.indexOf("\n"); i >= 0 && i < m.index; i = text.indexOf("\n", i + 1)) lineNo++;
    const rhs = runs(m[2]!, m.indices![2]![0]);
    const segs = rhs.length === 1 ? rhs[0]! : null;
    if (segs === null || !segs.every((s) => s.length)) {
      prevLabel = null;
      prevEnd = -2;
      chain = [];
      continue;
    }
    if (chain.length && lineNo === prevEnd + 1 && (label === prevLabel || !label)) {
      chain = [...chain, ...segs];
      out.push(chain);
    } else chain = [...segs];
    prevLabel = label || prevLabel;
    prevEnd = lineNo;
  }
  return out.filter((c) => filled(c) >= 2).map((c) => c.filter((g) => g.length));
}

/** Drop brackets that close nothing or are never closed ("72 million (246 - 174 = 72)"). */
function balance(seg: Seg): Seg {
  const keep = seg.map(() => true);
  const stack: number[] = [];
  seg.forEach((t, i) => {
    if (t[0] === "(") stack.push(i);
    else if (t[0] === ")") {
      if (stack.length) stack.pop();
      else keep[i] = false;
    }
  });
  for (const i of stack) keep[i] = false;
  return seg.filter((_, i) => keep[i]);
}

function isYear(n: Num): boolean {
  const plain = !n.percent && !"$€£¥".includes(n.raw.slice(0, 1) || "_");
  return plain && n.scale === 1 && n.unit === 1 && n.value >= 1900 && n.value <= 2100;
}

function evaluate(seg: Seg, scaled: boolean, pct: boolean): number | null {
  const toks = balance(seg);
  let i = 0;
  const atom = (): number | null => {
    if (i >= toks.length) return null;
    const t = toks[i]!;
    if (t[0] === "op" && t[1] === "-") {
      i++;
      const a = atom();
      return a !== null ? -a : null;
    }
    if (t[0] === "(") {
      i++;
      const r = expr();
      if (i < toks.length && toks[i]![0] === ")") i++;
      return r;
    }
    if (t[0] === "num") {
      i++;
      const x = t[1].value * (scaled ? t[1].scale : 1);
      return pct && t[1].percent ? x / 100 : x;
    }
    return null;
  };
  const term = (): number | null => {
    let a = atom();
    while (a !== null && i < toks.length && toks[i]![0] === "op" && (toks[i]![1] === "*" || toks[i]![1] === "/")) {
      const o = toks[i]![1];
      i++;
      const b = atom();
      if (b === null || (o === "/" && b === 0)) return null;
      a = o === "*" ? a * b : a / b;
    }
    return a;
  };
  const expr = (): number | null => {
    let a = term();
    while (a !== null && i < toks.length && toks[i]![0] === "op" && (toks[i]![1] === "+" || toks[i]![1] === "-")) {
      const o = toks[i]![1];
      i++;
      const b = term();
      if (b === null) return null;
      a = o === "+" ? a + b : a - b;
    }
    return a;
  };
  const r = expr();
  return i === toks.length ? r : null;
}

function close(e: number, n: Num, scaled: boolean, slack: number): boolean {
  const v = n.value * (scaled ? n.scale : 1);
  const u = n.unit * (scaled ? n.scale : 1);
  const tol = Math.max(u / 2, 1e-9 * Math.abs(v), slack * Math.abs(v)) * 1.0001; // rounded to the last digit written
  for (const x of [Math.abs(e), n.percent ? Math.abs(e) * 100 : Math.abs(e)]) {
    // "= 40.6%" for a ratio of 0.406
    if (Math.abs(x - Math.abs(v)) <= tol) return true;
    // a share in "lenient" may also be cut off at the last digit written ("208.1 / 193.5 = 1.07"), by at
    // most 2%
    const cut = x - Math.abs(v);
    if (slack && cut >= 0 && cut <= Math.min(u, 0.02 * Math.abs(v)) * 1.0001) return true;
  }
  // "$611,000" for amounts written in thousands: the result in full, its zeros the scale's
  const whole = n.scale === 1 && n.unit === 1 && v !== 0;
  return whole && [1e3, 1e6, 1e9].some((k) => v % k === 0 && Math.abs(Math.abs(e) * k - Math.abs(v)) <= k / 2);
}

function depthOk(seg: Seg): boolean {
  let depth = 0;
  for (const t of seg) {
    depth += t[0] === "(" ? 1 : t[0] === ")" ? -1 : 0;
    if (depth < 0) return false;
  }
  return depth === 0;
}

function single(seg: Seg): Num | null {
  let s = balance(seg);
  // "Average (8.87%)": a figure in brackets
  while (s.length >= 3 && s[0]![0] === "(" && s[s.length - 1]![0] === ")" && depthOk(s.slice(1, -1))) s = s.slice(1, -1);
  if (s.length === 1 && s[0]![0] === "num") return s[0]![1];
  if (s.length === 2 && s[0]![0] === "op" && s[0]![1] === "-" && s[1]![0] === "num") return s[1]![1];
  return null;
}

function evals(seg: Seg): number[] {
  const out: number[] = [];
  for (const sc of [true, false])
    for (const pc of [false, true]) {
      const e = evaluate(seg, sc, pc);
      if (e !== null) out.push(e);
    }
  return out;
}

function nums(seg: Seg): Num[] {
  return seg.filter((t): t is NumTok => t[0] === "num").map((t) => t[1]);
}

function usable(seg: Seg): boolean {
  const s = balance(seg);
  if (!s.length || (s[0]![0] === "op" && s[0]![1] !== "-") || s[s.length - 1]![0] === "op") return false;
  const ns = nums(s);
  if (ns.some((n) => ODD_COMMA.test(n.raw))) return false;
  return ns.length > 0 && !ns.every(isYear);
}

export interface Worked {
  /** the result, in the answer */
  readonly start: number;
  readonly end: number;
  readonly operands: readonly Num[];
}

export interface Miscomputed {
  /** the result, in the answer */
  readonly start: number;
  readonly end: number;
  /** as the answer writes it */
  readonly expression: string;
  /** what it computes, in the result's terms */
  readonly computed: string;
}

/** The results written arithmetic gives (with their operands), and the results it does not give. */
export function worked(text: string, mode: ArithmeticMode = "lenient"): [Worked[], Miscomputed[]] {
  const [good, bad] = read(text, mode);
  return [good, bad];
}

/**
 * The results written arithmetic gives (with their operands), the results it does not give, and where
 * numbers stand as operands (in a segment with an operator).
 */
export function read(text: string, mode: ArithmeticMode = "lenient"): [Worked[], Miscomputed[], [number, number][]] {
  const good: Worked[] = [];
  const bad: Miscomputed[] = [];
  const operands: [number, number][] = [];
  const all = chains(text);
  for (const chain of all)
    for (const seg of chain)
      if (seg.some((t) => t[0] === "op") && single(seg) === null) for (const t of seg) if (t[0] === "num") operands.push([t[2], t[3]]);
  for (const chain of all) {
    for (let k = 0; k + 1 < chain.length; k++) {
      const a = chain[k]!;
      const b = chain[k + 1]!;
      if (!usable(a) || !usable(b)) continue;
      const sa = single(a);
      const sb = single(b);
      if (sa !== null && sb !== null) continue;
      // "28% of $21 billion = 0.28 x $21 billion = $5.88 billion": "$21 billion" ends a phrase
      if (sa !== null && k + 2 < chain.length && gives(b, chain[k + 2]!, mode)) continue;
      let res: Num;
      let lhs: Seg;
      if (sa === null && sb === null) {
        const xs = evals(a);
        const ys = evals(b);
        // "(a - b - c) / 3 = (3,484) / 3": equal, nothing to mark
        if (xs.some((x) => ys.some((y) => Math.abs(Math.abs(x) - Math.abs(y)) <= 5e-3 * Math.max(Math.abs(x), Math.abs(y), 1e-9)))) continue;
        const first = b[0]!;
        // "$136104 / ($1244659 - ...) = $136104 / $1047764": an operand carried on
        if (first[0] !== "num" || nums(a).some((n) => n.value === first[1].value)) continue;
        // sloppy: "a + b + c = 53,866 / 3 = ...", the next step starting with this one's result;
        // "[374 / 3173] x 100 = 0.117 x 100": the same step after both, left out
        res = first[1];
        lhs = a;
        if (b.length >= 3 && a.length > b.length - 1 && sameTail(a, b.slice(1))) lhs = a.slice(0, a.length - (b.length - 1));
      } else if (sb !== null) {
        res = sb;
        lhs = a;
      } else {
        res = sa!;
        lhs = b;
      }
      const es = evals(lhs);
      if (!es.length) continue;
      const sl = slackOf(lhs, res, mode);
      if (es.some((e) => close(e, res, true, sl) || close(e, res, false, sl))) {
        if (good.every((w) => w.start !== res.start)) good.push({ start: res.start, end: res.end, operands: nums(lhs) });
      } else if (bad.every((m) => m.start !== res.start)) {
        const shown = balance(lhs);
        const expression = strip(text.slice(shown[0]![2], shown[shown.length - 1]![3]));
        bad.push({ start: res.start, end: res.end, expression, computed: computed(es, res) });
      }
    }
  }
  return [good, bad.filter((m) => good.every((w) => w.start !== m.start)), operands];
}

/** Whether `a` ends with the operators and numbers of `tail`. */
function sameTail(a: Seg, tail: Seg): boolean {
  const end = a.slice(a.length - tail.length);
  return end.every((x, i) => {
    const y = tail[i]!;
    if (x[0] !== y[0]) return false;
    return x[0] === "num" ? x[1].value === (y as NumTok)[1].value : x[1] === y[1];
  });
}

/** A share (a quotient, or a percentage on either side) may be off by SLACK in "lenient". */
function slackOf(lhs: Seg, res: Num, mode: ArithmeticMode): number {
  const shares = res.percent || lhs.some((t) => (t[0] === "op" && t[1] === "/") || (t[0] === "num" && t[1].percent));
  return shares && mode === "lenient" ? SLACK : 0;
}

/** Whether expression `lhs` gives the single number `rhs`. */
function gives(lhs: Seg, rhs: Seg, mode: ArithmeticMode): boolean {
  const res = single(rhs);
  if (res === null || !usable(lhs) || !usable(rhs) || single(lhs) !== null) return false;
  const sl = slackOf(lhs, res, mode);
  return evals(lhs).some((e) => close(e, res, true, sl) || close(e, res, false, sl));
}

/**
 * What the arithmetic computes, in the terms the result is written in ("$1267 million / 17%" is 7,452.94
 * against "$7,494 million"): to two more decimals than the result shows, and at least four significant
 * digits, at most six decimals.
 */
function computed(es: readonly number[], res: Num): string {
  let best: number | null = null;
  for (const e of es)
    for (const x of [e / res.scale, e, res.percent ? e * 100 : e])
      if (best === null || Math.abs(Math.abs(x) - Math.abs(res.value)) < Math.abs(Math.abs(best) - Math.abs(res.value))) best = x;
  const b = best!;
  const digits = res.raw.replace(NOT_DIGIT, "");
  const dot = digits.indexOf(".");
  const dec = dot >= 0 ? digits.length - dot - 1 : 0;
  const six = fixed(Math.abs(b), 6);
  const whole = six.slice(0, six.indexOf("."));
  const frac = six.slice(six.indexOf(".") + 1);
  const lead = frac.length - frac.replace(/^0+/, "").length;
  const places = Math.max(dec + 2, whole !== "0" ? 4 - whole.length : lead + 4);
  let out = fixed(b, Math.min(places, 6), true);
  if (out.includes(".")) out = out.replace(/0+$/, "").replace(/\.$/, "");
  return out === "-0" ? "0" : out;
}

/**
 * A sum or mean of a run of values the answer states (in order) and are sourced, or the difference of two;
 * rounded to the last digit written.
 */
export function aggregate(v: number, u: number, stated: readonly number[]): boolean {
  const tol = Math.max(u / 2, 1e-9 * v) * 1.0001;
  const n = stated.length;
  for (let i = 0; i < n; i++) {
    let acc = 0;
    for (let j = i; j < Math.min(n, i + 8); j++) {
      acc += stated[j]!;
      const k = j - i + 1;
      if (k >= 2 && (Math.abs(acc - v) <= tol || Math.abs(acc / k - v) <= tol)) return true;
    }
    for (let j = i + 1; j < n; j++) if (Math.abs(Math.abs(stated[i]! - stated[j]!) - v) <= tol) return true;
  }
  return false;
}

export function describe(m: Miscomputed, literal: string): string {
  return `text=${literal}: ${m.expression} = ${m.computed}, not ${literal}`;
}

export function same(a: number, b: number): boolean {
  return Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(a), Math.abs(b));
}
