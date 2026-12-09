/**
 * Row binding, opt-in (`bind: "rows"`): a right number attached to the wrong row. The twin of
 * figured/bind.py.
 *
 * A figure that matches a single cell is checked against the words around it. If the figure's clause
 * names a word only another row has, and names none of a row holding the matched value, the figure is
 * reported ungrounded with the reason "misbound: <that row's label>". Exempt: a matched row that is an
 * aggregate (Total, Majority, Turnout...), mentions of an aggregate row, and a row already claimed by an
 * earlier number in the same clause. Columns too: a figure whose next word is a header word only another
 * column has is "misbound: column <word>", and a percentage matched in no percentage column of a table
 * that has one is "misbound: a percentage column".
 */

import type { Evidence } from "./evidence.ts";
import { finditer, re } from "./py.ts";
import { Result } from "./report.ts";

const STOP: ReadonlySet<string> = new Set([
  "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
  "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "the",
  "a", "an", "of", "in", "on", "at", "to", "for", "and", "or", "by", "with", "from", "was", "were",
  "is", "are", "be", "as", "that", "this", "it", "its", "his", "her", "their", "he", "she", "they",
  "which", "who", "also", "had", "has", "have", "not", "but", "than", "then", "there", "after",
  "before", "during", "into", "over", "under", "between", "about", "only", "more", "most",
]); // prettier-ignore
const AGGREGATE: ReadonlySet<string> = new Set([
  "total", "overall", "career", "majority", "margin", "turnout", "all", "sum", "average", "combined",
  "swing", "registered", "elector", "valid", "invalid", "rejected", "result",
]); // prettier-ignore
const WORD = re(String.raw`[A-Za-z][A-Za-z\-]+`);
// the word right after a figure, which says what it counts
const NEXT_WORD = re(String.raw`\s+([A-Za-z][A-Za-z\-]+)`, "y");
// a column header that says its values are percentages
const PERCENT_HEADER = re(String.raw`%|\bper ?cent|\bshare\b|\bpct\b`, "i");
// a clause ends at ";", a sentence end, "while", "whereas", ", and" or "but"
const CLAUSE = re(String.raw`(?=[;.,wb])(?:;|\.\s|,\s+and\b|\b(?:while|whereas|but)\b)`);
const TOTAL_SRC = String.raw`\b(?:totals?|totall?ed|totall?ing|combined|altogether|overall|sum|summed|together|aggregate|in all)\b`;
const TOTAL = re(TOTAL_SRC);
const TOTAL_ANY = re(TOTAL_SRC, "i");
const TOTAL_WORDS = ["total", "combined", "altogether", "overall", "sum", "together", "aggregate", "in all"];
const CLAUSES_CACHE = new Map<string, [number, number][]>();

/**
 * The clauses of `text` that say something is a total ("in total", "combined", "altogether"), as
 * [start, end] spans. Worked out once per text, the first time a figure gets as far as row sums.
 */
export function totalClauses(text: string): [number, number][] {
  const cached = CLAUSES_CACHE.get(text);
  if (cached) return cached;
  const out: [number, number][] = [];
  const low = text.toLowerCase();
  if (TOTAL_WORDS.some((w) => low.includes(w))) {
    // lowercasing can change the length ("İ"); positions must be the text's own
    const same = low.length === text.length;
    const hits = [...finditer(same ? TOTAL : TOTAL_ANY, same ? low : text)].map((m) => m.index);
    if (hits.length) {
      const cuts = [...finditer(CLAUSE, text)];
      let a = 0;
      let i = 0;
      for (let k = 0; k <= cuts.length; k++) {
        const m = cuts[k];
        const b = m ? m.index : text.length;
        while (i < hits.length && hits[i]! < a) i++;
        if (i < hits.length && hits[i]! < b) out.push([a, b]);
        if (m) a = m.index + m[0].length;
      }
    }
  }
  if (CLAUSES_CACHE.size >= 64) CLAUSES_CACHE.clear();
  CLAUSES_CACHE.set(text, out);
  return out;
}

/** Whether the clause holding text[start:end] says it is a total. */
export function saysTotal(text: string, start: number, end: number): boolean {
  return totalClauses(text).some(([a, b]) => a <= start && end <= b);
}

function stripDashes(w: string): string {
  let a = 0;
  let b = w.length;
  while (a < b && w[a] === "-") a++;
  while (b > a && w[b - 1] === "-") b--;
  return w.slice(a, b);
}

/** The label words of a string: ASCII-folded, lowercase, no possessive, no plural s, no stop words. */
export function words(s: string): Set<string> {
  // eslint-disable-next-line no-control-regex
  const folded = s.normalize("NFKD").replace(/[^\x00-\x7f]/g, "").replaceAll("'s", " ");
  const out = new Set<string>();
  for (const m of finditer(WORD, folded)) {
    let w = stripDashes(m[0]).toLowerCase();
    if (w.length > 3 && w.endsWith("s") && !w.endsWith("ss")) w = w.slice(0, -1);
    if (w.length > 2 && !STOP.has(w)) out.add(w);
  }
  return out;
}

function intersects(a: ReadonlySet<string>, b: ReadonlySet<string>): boolean {
  for (const x of a) if (b.has(x)) return true;
  return false;
}

class Rows {
  readonly distinct: Set<string>[] = [];
  readonly aggregate: boolean[] = [];
  readonly label: string[] = [];
  readonly byValue = new Map<number, Set<number>>();
  // columns, keyed "resultSet:column": header words, the columns holding each value, which columns hold
  // percentages, and header words only one column has
  readonly colsByValue = new Map<number, Set<string>>();
  readonly head = new Map<string, Set<string>>();
  readonly percent = new Set<string>();
  readonly headDistinct = new Map<string, Set<string>>();

  constructor(ev: Evidence) {
    let base = 0;
    for (const rs of ev.results) {
      const numeric = [...new Set(rs.colOf)].sort((x, y) => x - y);
      const heads = rs.headers ?? [];
      const header = (c: number): string => (c < heads.length ? String(heads[c]) : "");
      const byText = new Map<string, number>();
      const same = new Map<string, number>();
      for (const c of numeric) {
        const h = header(c);
        const ws = new Set([...words(h)].filter((w) => !AGGREGATE.has(w)));
        this.head.set(`${rs.index}:${c}`, ws);
        if (PERCENT_HEADER.test(h)) this.percent.add(`${rs.index}:${c}`);
        for (const w of ws) byText.set(w, (byText.get(w) ?? 0) + 1);
        same.set(h, (same.get(h) ?? 0) + 1); // the same header written twice ("League", "League") is one heading
      }
      for (const c of numeric) {
        const key = `${rs.index}:${c}`;
        const n = same.get(header(c))!;
        this.headDistinct.set(key, new Set([...this.head.get(key)!].filter((w) => byText.get(w) === n)));
      }
      rs.values.forEach((v, k) => {
        let set = this.colsByValue.get(v);
        if (!set) this.colsByValue.set(v, (set = new Set()));
        set.add(`${rs.index}:${rs.colOf[k]}`);
      });
      const n = rs.labels.length;
      const texts: string[][] = Array.from({ length: n }, () => []);
      for (const [r, , s] of rs.textCells) if (r >= 0 && r < n) texts[r]!.push(s);
      const labs = texts.map((t) => {
        const all = new Set<string>();
        for (const s of t) for (const w of words(s)) all.add(w);
        return all;
      });
      const count = new Map<string, number>();
      for (const lab of labs) for (const w of lab) count.set(w, (count.get(w) ?? 0) + 1);
      for (let r = 0; r < n; r++) {
        this.distinct.push(new Set([...labs[r]!].filter((w) => count.get(w) === 1)));
        let agg = intersects(labs[r]!, AGGREGATE);
        if (agg && texts[r]!.length) {
          // "Total No. of Houses" names an attribute, "Career Total" a sum
          agg = [...words(texts[r]![0]!)].filter((w) => !AGGREGATE.has(w)).every((w) => (count.get(w) ?? 0) > 1);
        }
        this.aggregate.push(agg);
        this.label.push(rs.labels[r]!);
      }
      rs.values.forEach((v, k) => {
        let set = this.byValue.get(v);
        if (!set) this.byValue.set(v, (set = new Set()));
        set.add(base + rs.rowOf(k));
      });
      base += n;
    }
  }
}

const NONE: ReadonlySet<number> = new Set();

/** `results` with each grounded single-cell figure bound to the wrong row made ungrounded. */
export function bindRows(text: string, results: readonly Result[], ev: Evidence): Result[] {
  const isCell = (r: Result): boolean => r.status === "grounded" && r.match !== null && r.match.kind === "cell";
  if (!results.some(isCell)) return [...results];
  if (!ev.results.some((rs) => rs.labels.length >= 2)) return [...results];
  const rows = new Rows(ev);
  const cuts: [number, number][] = [];
  for (const m of finditer(CLAUSE, text)) cuts.push([m.index, m.index + m[0].length]);
  const out = [...results];
  results.forEach((res, i) => {
    if (!isCell(res)) return;
    const column = wrongColumn(res, rows, text);
    if (column) {
      out[i] = new Result(res.figure, "ungrounded", res.match, `misbound: ${column}`);
      return;
    }
    const hold = rows.byValue.get(res.match!.value) ?? NONE;
    if (!hold.size || [...hold].some((h) => rows.aggregate[h])) return;
    const { start, end } = res.figure;
    let a = 0;
    let b = text.length;
    for (const [cs, ce] of cuts) {
      if (ce <= start) a = ce;
      else if (cs >= end) {
        b = cs;
        break;
      }
    }
    const named = words(text.slice(a, b));
    if ([...hold].some((h) => intersects(rows.distinct[h]!, named))) return;
    const claimed = new Set<number>();
    for (const other of results) {
      if (other !== res && isCell(other) && a <= other.figure.start && other.figure.start < start) {
        for (const r of rows.byValue.get(other.match!.value) ?? NONE) claimed.add(r);
      }
    }
    for (let r = 0; r < rows.distinct.length; r++) {
      if (!hold.has(r) && !claimed.has(r) && !rows.aggregate[r] && intersects(rows.distinct[r]!, named)) {
        out[i] = new Result(res.figure, "ungrounded", res.match, `misbound: ${rows.label[r]}`);
        return;
      }
    }
  });
  return out;
}

/**
 * The column the figure says it belongs to, when the matched value is in none of its kind: a percentage
 * matched in a table that has percentage columns, but not in one of them; or a figure whose next word
 * ("530 wins", "70169 seats") is a header word only another column has.
 */
function wrongColumn(res: Result, rows: Rows, text: string): string {
  const hold = rows.colsByValue.get(res.match!.value);
  if (!hold || !hold.size) return "";
  const tables = new Set([...hold].map((c) => c.slice(0, c.indexOf(":"))));
  if (res.figure.isPercent && ![...hold].some((c) => rows.percent.has(c))) {
    if ([...rows.percent].some((c) => tables.has(c.slice(0, c.indexOf(":"))))) return "a percentage column";
  }
  NEXT_WORD.lastIndex = res.figure.end;
  const m = NEXT_WORD.exec(text);
  const named = m ? words(m[1]!) : new Set<string>();
  if (!named.size || [...hold].some((c) => intersects(rows.head.get(c)!, named))) return "";
  for (const [c, distinct] of rows.headDistinct) {
    if (tables.has(c.slice(0, c.indexOf(":"))) && !hold.has(c)) {
      const both = [...distinct].filter((w) => named.has(w)).sort();
      if (both.length) return `column ${both[0]}`;
    }
  }
  return "";
}
