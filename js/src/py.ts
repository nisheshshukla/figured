/**
 * Python semantics the port depends on, in one place: Unicode regex classes, whitespace, string
 * predicates, float formatting and repr, json.dumps, a JSON reader that keeps 120.0 apart from 120,
 * the Mersenne Twister behind random.Random, fnmatch, and calendar dates. The rest of the package is a
 * line-for-line port of the Python modules on top of these helpers.
 */

// ---------------------------------------------------------------- whitespace and characters

/** The characters Python's str.isspace() and the re module's \s accept. */
export const WS = "\\t\\n\\v\\f\\r\\x1c-\\x1f \\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
const WORD = "\\p{L}\\p{N}_";
const WS_RUN = new RegExp(`[${WS}]+`, "u");
const WS_CHAR = new RegExp(`^[${WS}]$`, "u");
const LSTRIP_WS = new RegExp(`^[${WS}]+`, "u");
const RSTRIP_WS = new RegExp(`[${WS}]+$`, "u");
const ALNUM = /[\p{L}\p{N}]/u;
const DIGIT = /\p{Nd}/u;
const DIGITS = /^\p{Nd}+$/u;
const ALPHAS = /^\p{L}+$/u;
const UPPER = /^\p{Lu}$/u;
const NON_ASCII_DIGIT = /[^\x00-\x7f]/;

/** str.split() with no arguments. */
export function split(s: string): string[] {
  const out = s.split(WS_RUN);
  if (out.length && out[0] === "") out.shift();
  if (out.length && out[out.length - 1] === "") out.pop();
  return out;
}

const LINE_BREAK = /\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/;
/** str.splitlines(): the line boundaries Python's str type knows, with no trailing empty line. */
export function splitlines(s: string): string[] {
  if (!s) return [];
  const out = s.split(LINE_BREAK);
  if (out[out.length - 1] === "") out.pop();
  return out;
}

/** str.strip(chars) / lstrip / rstrip. Without chars, Python whitespace. */
export function strip(s: string, chars?: string): string {
  return rstrip(lstrip(s, chars), chars);
}
export function lstrip(s: string, chars?: string): string {
  if (chars === undefined) return s.replace(LSTRIP_WS, "");
  let i = 0;
  while (i < s.length && chars.includes(s[i]!)) i++;
  return i ? s.slice(i) : s;
}
export function rstrip(s: string, chars?: string): string {
  if (chars === undefined) return s.replace(RSTRIP_WS, "");
  let j = s.length;
  while (j > 0 && chars.includes(s[j - 1]!)) j--;
  return j < s.length ? s.slice(0, j) : s;
}

export function isSpaceChar(c: string): boolean {
  return WS_CHAR.test(c);
}
export function hasSpace(s: string): boolean {
  return WS_RUN.test(s);
}
/** One character: str.isalnum(). */
export function isAlnumChar(c: string): boolean {
  const code = c.charCodeAt(0);
  if (code < 128) return (code >= 48 && code <= 57) || (code >= 65 && code <= 90) || (code >= 97 && code <= 122);
  return ALNUM.test(c);
}
export function isDigitChar(c: string): boolean {
  const code = c.charCodeAt(0);
  if (code < 128) return code >= 48 && code <= 57;
  return DIGIT.test(c);
}
/** str.isdigit() for decimal digits: non-empty and every character a digit. */
export function isDigits(s: string): boolean {
  if (!s) return false;
  for (let i = 0; i < s.length; i++) {
    const code = s.charCodeAt(i);
    if (code < 48 || code > 57) return DIGITS.test(s);
  }
  return true;
}
export function hasDigit(s: string): boolean {
  for (let i = 0; i < s.length; i++) {
    const code = s.charCodeAt(i);
    if (code >= 48 && code <= 57) return true;
  }
  return NON_ASCII_DIGIT.test(s) && DIGIT.test(s);
}
// str.isdigit() also accepts the 128 characters whose Numeric_Type is Digit but which are not decimal
// digits (superscripts, subscripts, circled digits: "²", "₃", "①"); int() and the re module's \d do not
const DIGIT_LIKE =
  /[\p{Nd}²³¹፩-፱᧚⁰⁴-⁹₀-₉①-⑨⑴-⑼⒈-⒐⓪⓵-⓽⓿❶-❾➀-➈➊-➒\u{10a40}-\u{10a43}\u{10e60}-\u{10e68}\u{11052}-\u{1105a}\u{1f100}-\u{1f10a}]/u;
const DIGITS_LIKE = new RegExp(`^(?:${DIGIT_LIKE.source})+$`, "u");

/** One character (code point): Python's str.isdigit(). */
export function isDigitLikeChar(c: string): boolean {
  const code = c.charCodeAt(0);
  if (code < 128) return code >= 48 && code <= 57;
  return DIGIT_LIKE.test(c);
}
/** Python's str.isdigit(): non-empty and every character a digit in its wider sense. */
export function isDigitsLike(s: string): boolean {
  if (!s) return false;
  for (let i = 0; i < s.length; i++) {
    const code = s.charCodeAt(i);
    if (code < 48 || code > 57) return DIGITS_LIKE.test(s);
  }
  return true;
}
/** any(map(str.isdigit, s)) */
export function hasDigitLike(s: string): boolean {
  for (let i = 0; i < s.length; i++) {
    const code = s.charCodeAt(i);
    if (code >= 48 && code <= 57) return true;
  }
  return NON_ASCII_DIGIT.test(s) && DIGIT_LIKE.test(s);
}

export function isAlpha(s: string): boolean {
  return ALPHAS.test(s);
}
export function isAlphaChar(c: string): boolean {
  const code = c.charCodeAt(0);
  if (code < 128) return (code >= 65 && code <= 90) || (code >= 97 && code <= 122);
  return ALPHAS.test(c);
}
export function isUpperChar(c: string): boolean {
  const code = c.charCodeAt(0);
  if (code < 128) return code >= 65 && code <= 90;
  return UPPER.test(c);
}

/** Decimal digits from any script as ASCII, so Number() reads what Python's float() reads. */
export function asciiDigits(s: string): string {
  if (!NON_ASCII_DIGIT.test(s)) return s;
  let out = "";
  for (const ch of s) {
    if (ch.charCodeAt(0) < 128 || !DIGIT.test(ch)) {
      out += ch;
      continue;
    }
    let cp = ch.codePointAt(0)!;
    let zero = cp;
    while (zero > 0 && DIGIT.test(String.fromCodePoint(zero - 1)) && cp - zero < 9) zero--;
    out += String((cp - zero) % 10);
  }
  return out;
}

/** float(s) for the numeric literals the patterns accept, or NaN. */
export function toFloat(s: string): number {
  const t = asciiDigits(s).trim();
  if (!t) return NaN;
  return Number(t);
}

// ---------------------------------------------------------------- regular expressions

const SYNTAX = "^$\\.*+?()[]{}|/";
const BOUNDARY = `(?:(?<=[${WORD}])(?![${WORD}])|(?<![${WORD}])(?=[${WORD}]))`;

/**
 * Compile a Python `re` pattern as a JavaScript RegExp with the same meaning: \d, \w, \s and \b over
 * Unicode, `$` also before a final newline, (?P<name>...) groups, and literal braces. Patterns are
 * kept in Python syntax in the source so the two implementations can be compared line by line.
 */
export function re(source: string, flags = ""): RegExp {
  return new RegExp(translate(source, flags.includes("s"), flags.includes("i")), "u" + flags.replace(/u/g, ""));
}

// Python's case-insensitive patterns match U+0130 (İ) and U+0131 (ı) as "i"; JavaScript's /iu folds
// case without them (it does match U+017F as "s" and U+212A as "k", as Python does), so a translated
// case-insensitive pattern adds the two wherever an "i" would match.
const DOTTED_I = "\\u0130\\u0131";

export function translate(src: string, dotall = false, ignorecase = false): string {
  let out = "";
  let inClass = false;
  let classStart = false;
  let classBody = 0; // where the current class's members start in `out`
  for (let i = 0; i < src.length; i++) {
    const c = src[i]!;
    if (c === "\\") {
      const n = src[i + 1];
      i++;
      if (n === undefined) {
        out += "\\\\";
        break;
      }
      if (n === "d") out += "\\p{Nd}";
      else if (n === "D") out += "\\P{Nd}";
      else if (n === "w") out += inClass ? WORD : `[${WORD}]`;
      else if (n === "W") {
        if (inClass) throw new Error(`\\W inside a class is not supported: ${src}`);
        out += `[^${WORD}]`;
      } else if (n === "s") out += inClass ? WS : `[${WS}]`;
      else if (n === "S") {
        if (inClass) throw new Error(`\\S inside a class is not supported: ${src}`);
        out += `[^${WS}]`;
      } else if (n === "b") out += inClass ? "\\x08" : BOUNDARY;
      else if (n === "A") out += "^";
      else if (n === "Z") out += "(?![\\s\\S])";
      else if (/[0-9a-zA-Z]/.test(n)) out += "\\" + n;
      else if (SYNTAX.includes(n) || (n === "-" && inClass)) out += "\\" + n;
      else out += n;
      classStart = false;
      continue;
    }
    if (inClass) {
      if (c === "]") {
        if (classStart) out += "\\]";
        else {
          if (ignorecase && new RegExp(`[${out.slice(classBody)}]`, "iu").test("i")) {
            // a final "-" is literal; escape it so the added letters do not make it a range
            if (out.endsWith("-") && !/(?:^|[^\\])(?:\\\\)*\\-$/.test(out)) out = out.slice(0, -1) + "\\-";
            out += DOTTED_I;
          }
          out += "]";
          inClass = false;
        }
      } else out += c;
      classStart = false;
      continue;
    }
    if (c === "[") {
      inClass = true;
      classStart = true;
      out += "[";
      if (src[i + 1] === "^") {
        out += "^";
        i++;
      }
      classBody = out.length;
      continue;
    }
    if (c === "(" && src.startsWith("(?P<", i)) {
      const end = src.indexOf(">", i);
      out += "(?<" + src.slice(i + 4, end + 1);
      i = end;
      continue;
    }
    if (ignorecase && (c === "i" || c === "I")) {
      out += `[iI${DOTTED_I}]`;
      continue;
    }
    if (c === "(" && src.startsWith("(?P=", i)) {
      const end = src.indexOf(")", i);
      out += `\\k<${src.slice(i + 4, end)}>`;
      i = end;
      continue;
    }
    if (c === "$") {
      out += "(?=\\n?(?![\\s\\S]))";
      continue;
    }
    if (c === "{") {
      const m = /^\{\d*(?:,\d*)?\}/.exec(src.slice(i));
      if (m && m[0] !== "{}" && m[0] !== "{,}") {
        out += m[0];
        i += m[0].length - 1;
      } else out += "\\{";
      continue;
    }
    if (c === "}") {
      out += "\\}";
      continue;
    }
    if (c === "." && !dotall) {
      out += "[^\\n]";
      continue;
    }
    out += c;
  }
  return out;
}

/** re.escape for a literal spliced into a pattern compiled with `re`. */
export function escape(s: string): string {
  return s.replace(/[\\^$.*+?()[\]{}|/]/g, "\\$&");
}

const FOLD = /[İıſK]/g;
const FOLDED: Readonly<Record<string, string>> = { "İ": "i", "ı": "i", "ſ": "s", "K": "k" };

/**
 * A word a case-insensitive pattern matched, lowercased as a table key: the four letters such a pattern
 * reads as ASCII (U+0130 and U+0131 as i, U+017F as s, U+212A as k) are mapped first, because
 * toLowerCase() leaves them alone or turns them into two characters.
 */
export function fold(word: string): string {
  return word.replace(FOLD, (ch) => FOLDED[ch]!).toLowerCase();
}

/** s[:n] counted in code points, as Python slices. */
export function head(s: string, n: number): string {
  if (s.length <= n) return s;
  let units = 0;
  let points = 0;
  while (units < s.length && points < n) {
    const c = s.charCodeAt(units);
    units += c >= 0xd800 && c <= 0xdbff && units + 1 < s.length && (s.charCodeAt(units + 1) & 0xfc00) === 0xdc00 ? 2 : 1;
    points++;
  }
  return s.slice(0, units);
}

/** s.ljust(n): padded with spaces to n code points. */
export function ljust(s: string, n: number): string {
  let points = 0;
  for (const _ of s) if (++points >= n) return s;
  return s + " ".repeat(n - points);
}

/**
 * instanceof for a class whose instances may come from the other build: the ESM and CJS files are
 * separate copies of each class, so an instance carries `key` (a Symbol.for, shared by both) instead.
 */
export function branded(self: Function, cls: Function, v: unknown, key: symbol): boolean {
  if (self !== cls) return Function.prototype[Symbol.hasInstance].call(self, v);
  return typeof v === "object" && v !== null && key in v;
}

/** pattern.match(text, pos): anchored at pos, lookbehind sees the text before it. */
export function matchAt(rx: RegExp, text: string, pos = 0): RegExpExecArray | null {
  const sticky = sticky_(rx);
  sticky.lastIndex = pos;
  return sticky.exec(text);
}
const stickies = new WeakMap<RegExp, RegExp>();
function sticky_(rx: RegExp): RegExp {
  let s = stickies.get(rx);
  if (!s) {
    s = new RegExp(rx.source, rx.flags.replace(/[gy]/g, "") + "y");
    stickies.set(rx, s);
  }
  return s;
}
const globals = new WeakMap<RegExp, RegExp>();
function global_(rx: RegExp): RegExp {
  let g = globals.get(rx);
  if (!g) {
    g = new RegExp(rx.source, rx.flags.replace(/[gy]/g, "") + "g");
    globals.set(rx, g);
  }
  return g;
}
/** pattern.fullmatch(text). */
export function fullmatch(rx: RegExp, text: string): RegExpExecArray | null {
  let f = fulls.get(rx);
  if (!f) {
    f = new RegExp(`^(?:${rx.source})(?![\\s\\S])`, rx.flags.replace(/[gy]/g, ""));
    fulls.set(rx, f);
  }
  return f.exec(text);
}
const fulls = new WeakMap<RegExp, RegExp>();
/** pattern.search(text, pos). */
export function search(rx: RegExp, text: string, pos = 0): RegExpExecArray | null {
  if (pos === 0 && !rx.global && !rx.sticky) return rx.exec(text);
  const g = global_(rx);
  g.lastIndex = pos;
  return g.exec(text);
}
/** pattern.finditer(text, pos): non-overlapping matches in order. */
export function finditer(rx: RegExp, text: string, pos = 0): IterableIterator<RegExpExecArray> {
  const g = global_(rx);
  g.lastIndex = pos;
  const it = text.matchAll(g);
  g.lastIndex = 0;
  return it;
}
/** pattern.findall(text) for a pattern with at most one group. */
export function findall(rx: RegExp, text: string): string[] {
  const out: string[] = [];
  for (const m of finditer(rx, text)) out.push(m.length > 1 ? (m[1] ?? "") : m[0]);
  return out;
}
/** re.sub with a literal replacement. */
export function sub(rx: RegExp, repl: string, text: string): string {
  return text.replace(global_(rx), () => repl);
}

// ---------------------------------------------------------------- numbers and formatting

/** A float that reads as an integer (120.0 in JSON): JavaScript has one number type, Python two. */
export class PyFloat {
  readonly value: number;
  constructor(value: number) {
    this.value = value;
  }
  valueOf(): number {
    return this.value;
  }
  toString(): string {
    return repr(this.value);
  }
  toJSON(): number {
    return this.value;
  }
}

export function isNumber(v: unknown): v is number | PyFloat {
  return typeof v === "number" || v instanceof PyFloat;
}
export function num(v: number | PyFloat): number {
  return typeof v === "number" ? v : v.value;
}
/** isinstance(v, int) for a JSON value. */
export function isInt(v: unknown): v is number {
  return typeof v === "number" && Number.isInteger(v);
}

/** Python's float repr: shortest round-trip digits, positional between 1e-4 and 1e16. */
export function repr(x: number): string {
  if (Number.isNaN(x)) return "nan";
  if (x === Infinity) return "inf";
  if (x === -Infinity) return "-inf";
  if (x === 0) return Object.is(x, -0) ? "-0.0" : "0.0";
  const [mant, expStr] = x.toExponential().split("e") as [string, string];
  const exp = Number(expStr);
  const neg = mant.startsWith("-");
  const digits = mant.replace("-", "").replace(".", "");
  const sign = neg ? "-" : "";
  if (exp >= -4 && exp < 16) {
    let s: string;
    if (exp >= digits.length - 1) s = digits + "0".repeat(exp - digits.length + 1) + ".0";
    else if (exp >= 0) s = digits.slice(0, exp + 1) + "." + digits.slice(exp + 1);
    else s = "0." + "0".repeat(-exp - 1) + digits;
    return sign + s;
  }
  const m = digits.length > 1 ? digits[0] + "." + digits.slice(1) : digits;
  return `${sign}${m}e${exp < 0 ? "-" : "+"}${String(Math.abs(exp)).padStart(2, "0")}`;
}

/** str(v) for a number: an int prints as digits, a float with Python's repr. */
export function str(v: unknown, floaty = false): string {
  if (v instanceof PyFloat) return repr(v.value);
  if (typeof v === "number") {
    if (!floaty && Number.isInteger(v)) return Number.isSafeInteger(v) ? String(v) : BigInt(v).toString();
    return repr(v);
  }
  if (typeof v === "string") return v;
  if (v === null || v === undefined) return "None";
  if (typeof v === "boolean") return v ? "True" : "False";
  if (typeof v === "bigint") return v.toString();
  if (Array.isArray(v) || isPlainObject(v)) return pyRepr(v);
  return String(v);
}

/** repr() for JSON-like values, as Python prints them. */
export function pyRepr(v: unknown): string {
  if (typeof v === "string") {
    const q = v.includes("'") && !v.includes('"') ? '"' : "'";
    let s = "";
    for (const ch of v) {
      if (ch === "\\") s += "\\\\";
      else if (ch === q) s += "\\" + q;
      else if (ch === "\n") s += "\\n";
      else if (ch === "\r") s += "\\r";
      else if (ch === "\t") s += "\\t";
      else if (ch.charCodeAt(0) < 32 || ch.charCodeAt(0) === 127)
        s += "\\x" + ch.charCodeAt(0).toString(16).padStart(2, "0");
      else s += ch;
    }
    return q + s + q;
  }
  if (Array.isArray(v)) return "[" + v.map(pyRepr).join(", ") + "]";
  if (isPlainObject(v))
    return "{" + Object.entries(v).map(([k, x]) => `${pyRepr(k)}: ${pyRepr(x)}`).join(", ") + "}";
  return str(v);
}

export function isPlainObject(v: unknown): v is Record<string, unknown> {
  if (v === null || typeof v !== "object" || Array.isArray(v) || v instanceof PyFloat) return false;
  const proto = Object.getPrototypeOf(v);
  return proto === Object.prototype || proto === null;
}

/** The exact decimal value of a finite double: value = sign * digits * 10^-scale. */
function exact(x: number): { neg: boolean; digits: bigint; scale: number } {
  const buf = new DataView(new ArrayBuffer(8));
  buf.setFloat64(0, x);
  const hi = buf.getUint32(0);
  const lo = buf.getUint32(4);
  const neg = hi >>> 31 === 1;
  const e = (hi >>> 20) & 0x7ff;
  let m = (BigInt(hi & 0xfffff) << 32n) | BigInt(lo);
  let exp2: number;
  if (e === 0) exp2 = -1074;
  else {
    m |= 1n << 52n;
    exp2 = e - 1075;
  }
  if (m === 0n) return { neg, digits: 0n, scale: 0 };
  if (exp2 >= 0) return { neg, digits: m << BigInt(exp2), scale: 0 };
  return { neg, digits: m * 5n ** BigInt(-exp2), scale: -exp2 };
}

/** digits * 10^-scale rounded half-to-even to `keep` decimal places, as a scaled integer. */
function roundScaled(digits: bigint, scale: number, keep: number): bigint {
  if (scale <= keep) return digits * 10n ** BigInt(keep - scale);
  const div = 10n ** BigInt(scale - keep);
  const q = digits / div;
  const r = digits % div;
  const twice = r * 2n;
  if (twice > div || (twice === div && q % 2n === 1n)) return q + 1n;
  return q;
}

function placeDecimal(q: bigint, decimals: number): string {
  let s = q.toString();
  if (decimals <= 0) return s;
  s = s.padStart(decimals + 1, "0");
  return s.slice(0, s.length - decimals) + "." + s.slice(s.length - decimals);
}

function groupThousands(s: string): string {
  const dot = s.indexOf(".");
  const int = dot < 0 ? s : s.slice(0, dot);
  const frac = dot < 0 ? "" : s.slice(dot);
  return int.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + frac;
}

/** format(x, f".{decimals}f") or f",.{decimals}f". */
export function fixed(x: number, decimals: number, commas = false): string {
  if (!Number.isFinite(x)) return Number.isNaN(x) ? "nan" : x > 0 ? "inf" : "-inf";
  const { neg, digits, scale } = exact(x);
  const body = placeDecimal(roundScaled(digits, scale, decimals), decimals);
  return (neg ? "-" : "") + (commas ? groupThousands(body) : body);
}

/** format(x, f".{precision}g") or f",.{precision}g": Python's general format. */
export function general(x: number, precision = 6, commas = false): string {
  if (!Number.isFinite(x)) return Number.isNaN(x) ? "nan" : x > 0 ? "inf" : "-inf";
  const p = precision === 0 ? 1 : precision;
  const { neg, digits, scale } = exact(x);
  const sign = neg ? "-" : "";
  if (digits === 0n) return sign + "0";
  const n = digits.toString().length;
  let exp10 = n - 1 - scale;
  // round to p significant digits
  const keep = p - 1 - exp10; // decimal places that leave p significant digits
  let q = roundScaled(digits, scale, keep);
  if (q.toString().length > p) {
    exp10 += 1;
    q = roundScaled(digits, scale, keep - 1);
  }
  let body: string;
  if (exp10 >= -4 && exp10 < p) {
    body = placeDecimal(q, p - 1 - exp10);
    if (body.includes(".")) body = body.replace(/0+$/, "").replace(/\.$/, "");
    if (commas) body = groupThousands(body);
  } else {
    let ds = q.toString();
    ds = ds.length > 1 ? (ds[0] + "." + ds.slice(1)).replace(/0+$/, "").replace(/\.$/, "") : ds;
    body = `${ds}e${exp10 < 0 ? "-" : "+"}${String(Math.abs(exp10)).padStart(2, "0")}`;
  }
  return sign + body;
}

/**
 * math.fsum: the correctly rounded sum of finite floats (Shewchuk's partials with CPython's half-even
 * fix-up across partials), so a total equals Python's to the last bit. Where Python raises OverflowError
 * (an intermediate sum overflows), this returns NaN.
 */
export function fsum(xs: readonly number[]): number {
  const p: number[] = [];
  for (let x of xs) {
    if (!Number.isFinite(x)) return NaN; // amounts are finite; Python would return inf or nan
    let i = 0;
    for (let j = 0; j < p.length; j++) {
      let y = p[j]!;
      if (Math.abs(x) < Math.abs(y)) [x, y] = [y, x];
      const hi = x + y;
      const lo = y - (hi - x);
      if (lo !== 0) p[i++] = lo;
      x = hi;
    }
    if (!Number.isFinite(x)) return NaN; // intermediate overflow
    p.length = i;
    p.push(x);
  }
  let n = p.length;
  if (n === 0) return 0;
  let hi = p[--n]!;
  let lo = 0;
  while (n > 0) {
    const x = hi;
    const y = p[--n]!;
    hi = x + y;
    const yr = hi - x;
    lo = y - yr;
    if (lo !== 0) break;
  }
  if (n > 0 && ((lo < 0 && p[n - 1]! < 0) || (lo > 0 && p[n - 1]! > 0))) {
    const y = lo * 2;
    const x = hi + y;
    const yr = x - hi;
    if (y === yr) hi = x;
  }
  return hi;
}

/** f"{int(v):,}" */
export function intCommas(v: number): string {
  const t = Math.trunc(v);
  const s = Number.isSafeInteger(t) ? String(Math.abs(t)) : BigInt(Math.abs(t)).toString();
  return (t < 0 ? "-" : "") + s.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** f"{k:+d}" */
export function signed(k: number): string {
  return (k >= 0 ? "+" : "") + String(k);
}

// ---------------------------------------------------------------- JSON

export class RecursionError extends Error {}

/**
 * json.dumps(obj, default=str): ", " and ": " separators, non-ASCII escaped (unless `ensureAscii` is
 * false, as json.dumps(ensure_ascii=False) writes it), floats as repr.
 */
export function dumps(obj: unknown, ensureAscii = true): string {
  const parts: string[] = [];
  write(obj, parts, 0, ensureAscii ? quote : quoteUnicode);
  return parts.join("");
}

const MAX_DUMP_DEPTH = 990;

function write(v: unknown, out: string[], depth: number, quote: (s: string) => string): void {
  if (depth > MAX_DUMP_DEPTH) throw new RecursionError("maximum recursion depth exceeded");
  if (v === null || v === undefined) out.push("null");
  else if (v === true) out.push("true");
  else if (v === false) out.push("false");
  else if (typeof v === "string") out.push(quote(v));
  else if (v instanceof PyFloat) out.push(floatJson(v.value));
  else if (typeof v === "number") out.push(Number.isInteger(v) ? str(v) : floatJson(v));
  else if (typeof v === "bigint") {
    const s = v.toString();
    // Python refuses to print an int of more than 4,300 digits (sys.int_info.default_max_str_digits)
    if (s.length - (v < 0n ? 1 : 0) > MAX_INT_DIGITS) throw new RangeError("Exceeds the limit for integer string conversion");
    out.push(s);
  } else if (Array.isArray(v)) {
    out.push("[");
    v.forEach((x, i) => {
      if (i) out.push(", ");
      write(x, out, depth + 1, quote);
    });
    out.push("]");
  } else if (v instanceof Uint8Array || typeof v === "function" || typeof v === "symbol") {
    out.push(quote(v instanceof Uint8Array ? `b'${decodeBytes(v)}'` : String(v)));
  } else if (v instanceof Map) {
    write(Object.fromEntries(v), out, depth, quote);
  } else if (typeof v === "object") {
    if (!isPlainObject(v) && typeof (v as { toJSON?: unknown }).toJSON !== "function") {
      out.push(quote(String(v)));
      return;
    }
    if (!isPlainObject(v)) {
      write((v as { toJSON: () => unknown }).toJSON(), out, depth, quote);
      return;
    }
    out.push("{");
    let first = true;
    for (const [k, x] of Object.entries(v)) {
      if (!first) out.push(", ");
      first = false;
      out.push(quote(k), ": ");
      write(x, out, depth + 1, quote);
    }
    out.push("}");
  } else out.push(quote(String(v)));
}

function floatJson(x: number): string {
  if (Number.isNaN(x)) return "NaN";
  if (x === Infinity) return "Infinity";
  if (x === -Infinity) return "-Infinity";
  return repr(x);
}

const SHORT: Record<string, string> = { '"': '\\"', "\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t", "\b": "\\b", "\f": "\\f" };

function quote(s: string): string {
  let out = '"';
  let start = 0;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c >= 0x20 && c <= 0x7e && c !== 0x22 && c !== 0x5c) continue;
    out += s.slice(start, i);
    out += SHORT[s[i]!] ?? "\\u" + c.toString(16).padStart(4, "0");
    start = i + 1;
  }
  return out + s.slice(start) + '"';
}

/** A JSON string as json.dumps(ensure_ascii=False) writes it: only quotes, backslashes and controls escaped. */
function quoteUnicode(s: string): string {
  let out = '"';
  let start = 0;
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c >= 0x20 && c !== 0x22 && c !== 0x5c) continue;
    out += s.slice(start, i);
    out += SHORT[s[i]!] ?? "\\u" + c.toString(16).padStart(4, "0");
    start = i + 1;
  }
  return out + s.slice(start) + '"';
}

const FLOAT_INT = /[0-9]\.0+(?![0-9])|[0-9][eE][+-]?[0-9]/;
type Ctx = { source?: string } | undefined;
/** The most digits Python's int() and json.loads read in an integer (sys.int_info.default_max_str_digits). */
export const MAX_INT_DIGITS = 4300;

function reviveFloats(_k: string, v: unknown, ctx?: Ctx): unknown {
  // ctx is undefined on runtimes without the reviver's source text (Node 20): 23.0 then reads as 23
  if (typeof v === "number" && Number.isInteger(v) && ctx?.source && /[.eE]/.test(ctx.source)) return new PyFloat(v);
  if (typeof v === "string" && v.startsWith("\u0000\u0001")) {
    const t = v.slice(2);
    if (t === "NaN") return new PyFloat(NaN);
    if (t === "Infinity") return new PyFloat(Infinity);
    if (t === "-Infinity") return new PyFloat(-Infinity);
  }
  return v;
}

/**
 * json.loads: NaN and Infinity are accepted, and an integer-valued float literal (120.0) comes back
 * as a PyFloat so it prints as Python prints it. Throws SyntaxError like JSON.parse otherwise.
 */
export function loads(text: string, options: { keyOrder?: boolean; bigInts?: boolean } = {}): unknown {
  if (options.keyOrder && INT_KEY.test(text)) text = markIntKeys(text);
  const big = options.bigInts === true && BIG_INT.test(text);
  if (text.length > MAX_INT_DIGITS && longDigitRun(text)) {
    const data = parseSpecials(text, big ? rejectLongIntsBig : rejectLongInts);
    if (data === NOT_JSON) throw new SyntaxError("not JSON");
    return data;
  }
  const reviver = big ? reviveBigInts : reviveFloats;
  try {
    return big || FLOAT_INT.test(text) ? JSON.parse(text, reviver as never) : JSON.parse(text);
  } catch (err) {
    if (!/NaN|Infinity/.test(text)) throw err;
    const data = parseSpecials(text, reviver);
    if (data === NOT_JSON) throw err;
    return data;
  }
}

const NOT_JSON = Symbol("not JSON");

/** JSON with NaN and Infinity as values (not as keys, which Python's parser also rejects). */
function parseSpecials(text: string, reviver: (k: string, v: unknown, ctx?: Ctx) => unknown): unknown {
  const marked = /NaN|Infinity/.test(text) ? markSpecials(text) : text;
  if (marked === null) return NOT_JSON;
  try {
    return JSON.parse(marked, reviver as never);
  } catch (err) {
    if (err instanceof SyntaxError) return NOT_JSON;
    throw err;
  }
}

/** A run of more than MAX_INT_DIGITS digits somewhere in `text`. */
function longDigitRun(text: string): boolean {
  let run = 0;
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    if (c >= 48 && c <= 57) {
      if (++run > MAX_INT_DIGITS) return true;
    } else run = 0;
  }
  return false;
}

/** Python's json.loads reads an integer literal with int(), which refuses more than 4,300 digits. */
function rejectLongInts(k: string, v: unknown, ctx?: Ctx): unknown {
  const source = ctx?.source;
  if (typeof v === "number" && source && !/[.eE]/.test(source) && source.length - (source[0] === "-" ? 1 : 0) > MAX_INT_DIGITS)
    throw new SyntaxError("Exceeds the limit for integer string conversion");
  return reviveFloats(k, v, ctx);
}

function rejectLongIntsBig(k: string, v: unknown, ctx?: Ctx): unknown {
  return reviveBigInts(k, rejectLongInts(k, v, ctx), ctx);
}

const BIG_INT = /\d{16}/;
const INT_SOURCE = /^-?\d+$/;

/** An integer literal past 2**53 as the exact BigInt Python's int() reads (needs the reviver's source text). */
function reviveBigInts(k: string, v: unknown, ctx?: Ctx): unknown {
  if (typeof v === "number" && !Number.isSafeInteger(v) && ctx?.source && INT_SOURCE.test(ctx.source)) return BigInt(ctx.source);
  return reviveFloats(k, v, ctx);
}

/**
 * A JS object lists integer-like keys ("1234") first, in numeric order, whatever order the JSON gave
 * them in; a Python dict keeps the JSON's order. `loads(text, { keyOrder: true })` prefixes such keys
 * with KEY_MARK so they keep their place; `unmark` gives the key back.
 */
export const KEY_MARK = "\u0000";
const INT_KEY = /"\d+"\s*:/;
export function unmark(key: string): string {
  return key.startsWith(KEY_MARK) ? key.slice(1) : key;
}

function markIntKeys(text: string): string {
  let out = "";
  let i = 0;
  while (i < text.length) {
    const c = text[i]!;
    if (c !== '"') {
      out += c;
      i++;
      continue;
    }
    let j = i + 1;
    while (j < text.length && text[j] !== '"') j += text[j] === "\\" ? 2 : 1;
    const body = text.slice(i + 1, j);
    let k = j + 1;
    while (k < text.length && (text[k] === " " || text[k] === "\t" || text[k] === "\n" || text[k] === "\r")) k++;
    out += text[k] === ":" && /^\d+$/.test(body) ? `"\\u0000${body}"` : text.slice(i, j + 1);
    i = j + 1;
  }
  return out;
}

/**
 * NaN, Infinity and -Infinity outside strings as marked strings, which reviveFloats turns back into
 * numbers; null when one stands where an object key goes ({NaN: 1}), which Python rejects as well.
 */
function markSpecials(text: string): string | null {
  let out = "";
  let inStr = false;
  const objects: boolean[] = []; // per open container: is it an object
  let keyNext = false; // the next token in the innermost object is a key
  for (let i = 0; i < text.length; i++) {
    const c = text[i]!;
    if (inStr) {
      out += c;
      if (c === "\\") out += text[++i] ?? "";
      else if (c === '"') inStr = false;
      continue;
    }
    if (c === '"') {
      inStr = true;
      keyNext = false;
      out += c;
      continue;
    }
    if (c === "{" || c === "[") {
      objects.push(c === "{");
      keyNext = c === "{";
    } else if (c === "}" || c === "]") {
      objects.pop();
      keyNext = false;
    } else if (c === ",") keyNext = objects.length > 0 && objects[objects.length - 1]!;
    else if (c === ":") keyNext = false;
    const tok = c === "N" || c === "I" || c === "-" ? SPECIALS.find((t) => text.startsWith(t, i)) : undefined;
    if (tok) {
      if (keyNext) return null;
      out += `"\\u0000\\u0001${tok}"`;
      i += tok.length - 1;
    } else out += c;
  }
  return out;
}
const SPECIALS = ["-Infinity", "Infinity", "NaN"];

// ---------------------------------------------------------------- random.Random

/** CPython's random.Random: MT19937 seeded by init_by_array, random() from two 32-bit draws. */
export class Random {
  private mt = new Uint32Array(624);
  private i = 625;
  constructor(seed: number) {
    const key: number[] = [];
    let s = BigInt(Math.abs(Math.trunc(seed)));
    if (s === 0n) key.push(0);
    while (s > 0n) {
      key.push(Number(s & 0xffffffffn));
      s >>= 32n;
    }
    this.initByArray(key);
  }
  private initGenrand(s: number): void {
    const mt = this.mt;
    mt[0] = s >>> 0;
    for (let i = 1; i < 624; i++) {
      const prev = mt[i - 1]! ^ (mt[i - 1]! >>> 30);
      mt[i] = (Math.imul(1812433253, prev) + i) >>> 0;
    }
    this.i = 624;
  }
  private initByArray(key: number[]): void {
    this.initGenrand(19650218);
    const mt = this.mt;
    let i = 1;
    let j = 0;
    for (let k = Math.max(624, key.length); k; k--) {
      const prev = mt[i - 1]! ^ (mt[i - 1]! >>> 30);
      mt[i] = ((mt[i]! ^ Math.imul(prev, 1664525)) + key[j]! + j) >>> 0;
      i++;
      j++;
      if (i >= 624) {
        mt[0] = mt[623]!;
        i = 1;
      }
      if (j >= key.length) j = 0;
    }
    for (let k = 623; k; k--) {
      const prev = mt[i - 1]! ^ (mt[i - 1]! >>> 30);
      mt[i] = ((mt[i]! ^ Math.imul(prev, 1566083941)) - i) >>> 0;
      i++;
      if (i >= 624) {
        mt[0] = mt[623]!;
        i = 1;
      }
    }
    mt[0] = 0x80000000;
  }
  private int32(): number {
    const mt = this.mt;
    if (this.i >= 624) {
      for (let k = 0; k < 624; k++) {
        const y = (mt[k]! & 0x80000000) | (mt[(k + 1) % 624]! & 0x7fffffff);
        mt[k] = mt[(k + 397) % 624]! ^ (y >>> 1) ^ (y & 1 ? 0x9908b0df : 0);
      }
      this.i = 0;
    }
    let y = mt[this.i++]!;
    y ^= y >>> 11;
    y ^= (y << 7) & 0x9d2c5680;
    y ^= (y << 15) & 0xefc60000;
    y ^= y >>> 18;
    return y >>> 0;
  }
  random(): number {
    const a = this.int32() >>> 5;
    const b = this.int32() >>> 6;
    return (a * 67108864 + b) * (1 / 9007199254740992);
  }
  uniform(a: number, b: number): number {
    return a + (b - a) * this.random();
  }
}

// ---------------------------------------------------------------- fnmatch

const globCache = new Map<string, RegExp>();

/** fnmatch.fnmatchcase(name, pattern). */
export function fnmatch(name: string, pattern: string): boolean {
  let rx = globCache.get(pattern);
  if (!rx) {
    if (globCache.size >= 4096) globCache.clear();
    try {
      rx = new RegExp(globToRegex(pattern), "u");
    } catch {
      rx = /(?!)/; // unreachable for any pattern Python compiles; never a match rather than a throw
    }
    globCache.set(pattern, rx);
  }
  return rx.test(name);
}

const STAR = "\u0000*";
const ANY = "[\\s\\S]";
const lit = (ch: string): string => `\\u{${ch.codePointAt(0)!.toString(16)}}`;

/**
 * fnmatch.translate, step for step and over code points as Python reads the pattern: `[...]` sets with
 * `!` for negation, a `]` first in a set taken literally, reversed ranges dropped (an empty set never
 * matches, a negated empty one matches anything), an unclosed `[` taken literally. Never throws.
 */
export function globToRegex(pattern: string): string {
  return "^" + globBody(pattern, 0)[0] + "$";
}

/**
 * An argument-path pattern ("send_email.to", "refund.*", "transfer.batches[].to") as a regex. It also
 * matches every path below the one it names, so a rule on `send_email.to` still applies when the model
 * passes the recipient as a list (`send_email.to[]`) or an object (`send_email.to.email`). `[]` is the
 * list marker, not an empty character class; the rest is fnmatch syntax.
 */
export function pathRx(pattern: string): RegExp {
  let rx = pathCache.get(pattern);
  if (!rx) {
    if (pathCache.size >= 4096) pathCache.clear();
    const parts: string[] = [];
    let groups = 0;
    for (const piece of pattern.split("[]")) {
      const [body, n] = globBody(piece, groups);
      parts.push(body);
      groups += n;
    }
    try {
      rx = new RegExp("^" + parts.join("\\[\\]") + "(?:[.\\[][\\s\\S]*)?$", "u");
    } catch {
      rx = /(?!)/;
    }
    pathCache.set(pattern, rx);
  }
  return rx;
}

const pathCache = new Map<string, RegExp>();

/** fnmatch.translate without its anchors, and how many capture groups it used (numbered after `group0`). */
function globBody(pattern: string, group0: number): [string, number] {
  const pat = [...pattern];
  const n = pat.length;
  const parts: string[] = [];
  let i = 0;
  while (i < n) {
    const c = pat[i++]!;
    if (c === "*") {
      if (!parts.length || parts[parts.length - 1] !== STAR) parts.push(STAR);
    } else if (c === "?") parts.push(ANY);
    else if (c === "[") {
      let j = i;
      if (j < n && pat[j] === "!") j++;
      if (j < n && pat[j] === "]") j++;
      while (j < n && pat[j] !== "]") j++;
      if (j >= n) {
        parts.push(lit("["));
        continue;
      }
      // chunks of literal characters; consecutive chunks are joined by a range from the last character
      // of one to the first of the next
      let chunks: string[][];
      const stuff = pat.slice(i, j);
      if (!stuff.includes("-")) chunks = [stuff];
      else {
        chunks = [];
        let k = pat[i] === "!" ? i + 2 : i + 1;
        for (;;) {
          while (k < j && pat[k] !== "-") k++;
          if (k >= j) break;
          chunks.push(pat.slice(i, k));
          i = k + 1;
          k = k + 3;
        }
        const chunk = pat.slice(i, j);
        if (chunk.length) chunks.push(chunk);
        else chunks[chunks.length - 1]!.push("-");
        for (let k2 = chunks.length - 1; k2 > 0; k2--) {
          const prev = chunks[k2 - 1]!;
          const next = chunks[k2]!;
          if (prev[prev.length - 1]!.codePointAt(0)! > next[0]!.codePointAt(0)!) {
            chunks[k2 - 1] = [...prev.slice(0, -1), ...next.slice(1)];
            chunks.splice(k2, 1);
          }
        }
      }
      i = j + 1;
      const flat = chunks.flat();
      if (!flat.length) parts.push("(?!)");
      else if (flat.length === 1 && flat[0] === "!") parts.push(ANY);
      else {
        let body = "";
        chunks.forEach((chunk, k) => {
          chunk.forEach((ch, m) => {
            if (k === 0 && m === 0 && ch === "!") body += "^";
            else body += (k > 0 && m === 0 ? "-" : "") + lit(ch);
          });
        });
        parts.push(`[${body}]`);
      }
    } else parts.push(lit(c));
  }
  // STAR fixed STAR fixed ...: an interior star takes the shortest run before its fixed part and never
  // gives it back (Python's atomic group, here a lookahead and a backreference), so no pattern backtracks
  let out = "";
  let k = 0;
  while (k < parts.length && parts[k] !== STAR) out += parts[k++];
  let group = group0;
  while (k < parts.length) {
    k++; // the star
    let fixed = "";
    while (k < parts.length && parts[k] !== STAR) fixed += parts[k++];
    if (k >= parts.length) out += `${ANY}*` + fixed;
    else out += `(?=(${ANY}*?${fixed}))\\${++group}`;
  }
  return [out, group - group0];
}

// ---------------------------------------------------------------- dates

const DATE_BRAND: unique symbol = Symbol.for("figured.PyDate");

/** A calendar date as Python's datetime.date holds it. Months are 1-12. */
export class PyDate {
  static [Symbol.hasInstance](v: unknown): boolean {
    return branded(this, PyDate, v, DATE_BRAND);
  }
  get [DATE_BRAND](): true {
    return true;
  }
  readonly year: number;
  readonly month: number;
  readonly day: number;
  constructor(year: number, month: number, day: number) {
    if (!validDate(year, month, day)) throw new RangeError(`invalid date ${year}-${month}-${day}`);
    this.year = year;
    this.month = month;
    this.day = day;
  }
  static tryNew(year: number, month: number, day: number): PyDate | null {
    return validDate(year, month, day) ? new PyDate(year, month, day) : null;
  }
  static fromOrdinal(n: number): PyDate {
    const [y, m, d] = civil(n);
    return new PyDate(y, m, d);
  }
  ordinal(): number {
    return daysFromCivil(this.year, this.month, this.day);
  }
  /** Monday is 0, as in Python. */
  weekday(): number {
    return (((this.ordinal() + 3) % 7) + 7) % 7;
  }
  addDays(n: number): PyDate {
    return PyDate.fromOrdinal(this.ordinal() + n);
  }
  minus(other: PyDate): number {
    return this.ordinal() - other.ordinal();
  }
  compare(other: PyDate): number {
    return this.ordinal() - other.ordinal();
  }
  replaceDay(day: number): PyDate {
    return new PyDate(this.year, this.month, day);
  }
  iso(): string {
    return `${String(this.year).padStart(4, "0")}-${String(this.month).padStart(2, "0")}-${String(this.day).padStart(2, "0")}`;
  }
  toString(): string {
    return this.iso();
  }
}

export function isLeap(y: number): boolean {
  return (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0;
}
export function monthDays(y: number, m: number): number {
  return [31, isLeap(y) ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]!;
}
function validDate(y: number, m: number, d: number): boolean {
  return Number.isInteger(y) && y >= 1 && y <= 9999 && m >= 1 && m <= 12 && d >= 1 && d <= monthDays(y, m);
}
// days since 1970-01-01 (Howard Hinnant's algorithms)
function daysFromCivil(y: number, m: number, d: number): number {
  y -= m <= 2 ? 1 : 0;
  const era = Math.floor(y / 400);
  const yoe = y - era * 400;
  const doy = Math.floor((153 * (m + (m > 2 ? -3 : 9)) + 2) / 5) + d - 1;
  const doe = yoe * 365 + Math.floor(yoe / 4) - Math.floor(yoe / 100) + doy;
  return era * 146097 + doe - 719468;
}
function civil(z: number): [number, number, number] {
  z += 719468;
  const era = Math.floor(z / 146097);
  const doe = z - era * 146097;
  const yoe = Math.floor((doe - Math.floor(doe / 1460) + Math.floor(doe / 36524) - Math.floor(doe / 146096)) / 365);
  const doy = doe - (365 * yoe + Math.floor(yoe / 4) - Math.floor(yoe / 100));
  const mp = Math.floor((5 * doy + 2) / 153);
  const d = doy - Math.floor((153 * mp + 2) / 5) + 1;
  const m = mp + (mp < 10 ? 3 : -9);
  return [yoe + era * 400 + (m <= 2 ? 1 : 0), m, d];
}

/** divmod for integers, floor semantics. */
export function divmod(a: number, b: number): [number, number] {
  const q = Math.floor(a / b);
  return [q, a - q * b];
}

// ---------------------------------------------------------------- collections

/** dict.setdefault(key, []) then append. */
export function pushTo<K, V>(map: Map<K, V[]>, key: K, value: V): void {
  const list = map.get(key);
  if (list) list.push(value);
  else map.set(key, [value]);
}

/** Python's sorted(): stable, by key. Numbers ascending; tuples compared element-wise. */
export function sortedBy<T>(items: Iterable<T>, key: (t: T) => number): T[] {
  return [...items].sort((a, b) => key(a) - key(b));
}

export function bisectLeft(a: ArrayLike<number>, x: number, lo = 0, hi = a.length): number {
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (a[mid]! < x) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}
export function bisectRight(a: ArrayLike<number>, x: number, lo = 0, hi = a.length): number {
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (x < a[mid]!) hi = mid;
    else lo = mid + 1;
  }
  return lo;
}

/** Python truthiness: None, False, 0, "", and empty containers are false. */
export function truthy(v: unknown): boolean {
  if (v === null || v === undefined || v === false || v === 0 || v === "") return false;
  if (Array.isArray(v)) return v.length > 0;
  if (v instanceof PyFloat) return v.value !== 0;
  if (v instanceof Map || v instanceof Set) return v.size > 0;
  if (isPlainObject(v)) return Object.keys(v).length > 0;
  return true;
}

/** int(s) for a run of decimal digits from any script. */
export function int(s: string): number {
  return Number(asciiDigits(s));
}

/** Python ==, for the scalar values tool arguments hold: 1 == 1.0 == True, "1" != 1. */
export function pyEq(a: unknown, b: unknown): boolean {
  const na = typeof a === "number" || typeof a === "boolean" || a instanceof PyFloat;
  const nb = typeof b === "number" || typeof b === "boolean" || b instanceof PyFloat;
  if (na && nb) return Number(a instanceof PyFloat ? a.value : a) === Number(b instanceof PyFloat ? b.value : b);
  if (na || nb) return false;
  if (a === undefined) a = null;
  if (b === undefined) b = null;
  return a === b;
}

/** Decode bytes as Python's bytes.decode("utf-8", errors="replace"). */
export function decodeBytes(b: Uint8Array | ArrayBuffer): string {
  return new HOST.TextDecoder("utf-8", { fatal: false }).decode(b);
}

/** The few host globals figured uses, typed here so the library builds without DOM or Node types. */
export const HOST = globalThis as unknown as {
  TextDecoder: new (label?: string, options?: { fatal?: boolean }) => { decode(input: Uint8Array | ArrayBuffer): string };
  process?: { emitWarning?: (message: string) => void };
  console?: { warn(message: string): void };
};
export function isBytes(v: unknown): v is Uint8Array | ArrayBuffer {
  return v instanceof Uint8Array || v instanceof ArrayBuffer;
}
