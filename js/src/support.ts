/**
 * How much of each answer sentence a single source sentence holds: a ranking signal with a citation. The
 * mirror of figured/support.py.
 *
 * `GroundReport.support()` reads each sentence of the answer, finds the one source sentence that holds most
 * of its content words, and gives the share of those words it lacks (`unsupported_share`), the words no
 * source sentence holds at all, and the best sentence as a quote. `GroundReport.supportScore()` is the worst
 * sentence's share. It is not a verdict, and never part of `ok`: it counts words, so a paraphrase scores
 * badly, and a negation or a swapped subject scores well.
 *
 * Positions are UTF-16 offsets inside and code points in what it returns, as in Python.
 */

const SP = " \t\n\r\f\v";
// a sentence ends at ".", "!" or "?" before white space, or at a line break; the separator is the white space
// (`bounds` starts it after the mark)
// both patterns are ASCII, so they are written without the u flag `re()` adds, which makes them slower
const SEPARATOR = /[.!?][ \t\n\r\f\v]+|\n+/g;
// both cases spelled out, so that text need not be lowered: lowering a long source costs more than reading it
const WORD = /[A-Za-z][A-Za-z0-9'-]*|[0-9][0-9.,]*/g;
const LETTERS = /^[a-z]+$/;
// words of letters alone, for `extractive`: numbers are left to `ground`'s value check, and an apostrophe ends a
// word ("Eiffel's" reads as "Eiffel")
const LETTER_WORD = /[A-Za-z][A-Za-z-]*/g;
const STOP = new Set([
  "about", "above", "according", "after", "again", "against", "all", "also", "and", "answer", "any",
  "are", "based", "because", "been", "before", "being", "below", "between", "both", "but", "can",
  "context", "could", "did", "does", "doing", "document", "documents", "down", "during", "each", "few",
  "for", "from", "further", "given", "had", "has", "have", "having", "her", "here", "hers", "herself",
  "him", "himself", "his", "how", "however", "include", "includes", "including", "information", "into",
  "its", "itself", "just", "like", "may", "mentioned", "might", "more", "most", "must", "myself", "nor",
  "not", "now", "off", "once", "one", "only", "other", "our", "ours", "ourselves", "out", "over", "own",
  "passage", "passages", "provided", "question", "same", "shall", "she", "should", "some", "stated",
  "such", "text", "than", "that", "the", "their", "theirs", "them", "themselves", "then", "there",
  "therefore", "these", "they", "this", "those", "three", "through", "thus", "too", "two", "under",
  "until", "use", "used", "using", "very", "was", "well", "were", "what", "when", "where", "which",
  "while", "who", "whom", "why", "will", "with", "would", "you", "your", "yours", "yourself",
  "yourselves",
]); // prettier-ignore
/** a sentence with fewer content words is not scored */
export const MIN_WORDS = 3;
// each word's stem, kept across calls (`stem` depends on the word alone); cleared past STEMS_MAX words
const STEMS = new Map<string, string>();
const STEMS_MAX = 50_000;

export interface SupportQuote {
  start: number;
  end: number;
  text: string;
}

export interface SupportSentence {
  start: number;
  end: number;
  text: string;
  /** the share of its content words the best source sentence lacks, 0 to 1 */
  unsupported_share: number;
  /** its words that no source sentence holds, as written but for punctuation around them */
  missing: string[];
  /** the best source sentence's label, when one holds any word */
  source?: string;
  quote?: SupportQuote;
}

/** Where each sentence of `text` stands, white space untrimmed. */
export function bounds(text: string): [number, number][] {
  const out: [number, number][] = [];
  let pos = 0;
  SEPARATOR.lastIndex = 0;
  for (let m = SEPARATOR.exec(text); m !== null; m = SEPARATOR.exec(text)) {
    out.push([pos, ".!?".includes(text[m.index]!) ? m.index + 1 : m.index]);
    pos = m.index + m[0].length;
  }
  out.push([pos, text.length]);
  return out;
}

export function trim(text: string, s: number, e: number): [number, number] {
  while (s < e && SP.includes(text[s]!)) s++;
  while (e > s && SP.includes(text[e - 1]!)) e--;
  return [s, e];
}

const STRIP = "'-.,";

function strip(w: string): string {
  let s = 0;
  let e = w.length;
  while (s < e && STRIP.includes(w[s]!)) s++;
  while (e > s && STRIP.includes(w[e - 1]!)) e--;
  return w.slice(s, e);
}

/** A word's content stem; "" for a stopword or a word under three characters. */
function stem(word: string): string {
  let w = word.toLowerCase(); // an ASCII word: WORD matches no other
  if (w.length <= 2 || STOP.has(w)) return "";
  w = strip(w);
  return LETTERS.test(w) ? w.slice(0, 6) : w.replaceAll(",", "");
}

function stemOf(w: string): string {
  const st = STEMS.get(w);
  if (st !== undefined) return st;
  const made = stem(w);
  STEMS.set(w, made);
  return made;
}

/** The content stems of `text.slice(s, e)`, in order, repeats kept (`blame.ts` reads words with it). */
export function contentStems(text: string, s = 0, e = text.length): string[] {
  if (STEMS.size > STEMS_MAX) STEMS.clear();
  const out: string[] = [];
  for (const w of text.slice(s, e).match(WORD) ?? []) {
    const st = stemOf(w);
    if (st) out.push(st);
  }
  return out;
}

// the first two characters of the stems the answer uses, as `prefix` gives them; set and cleared by each call
const PREFIX = new Uint8Array(128 * 128);

/**
 * A word's first two characters, lowered, when they are its stem's first two: it starts with a letter and
 * goes on with a letter or a digit (stripping and stemming then keep both). -1 otherwise.
 */
function prefix(w: string): number {
  const a = w.charCodeAt(0) | 32;
  if (a < 97 || a > 122) return -1;
  const c = w.charCodeAt(1);
  const b = c >= 65 && c <= 90 ? c | 32 : c;
  if (!((b >= 97 && b <= 122) || (b >= 48 && b <= 57))) return -1;
  return (a << 7) | b;
}

export function label(ref: string): string {
  let s = ref.startsWith("tool:") ? ref.slice(5) : ref;
  const at = s.lastIndexOf("@");
  if (at >= 0) s = s.slice(0, at);
  return s === "user" ? "question" : s;
}

const SURROGATE = /[\uD800-\uDBFF][\uDC00-\uDFFF]/g;
const ANY_SURROGATE = /[\uD800-\uDFFF]/;

/** The code point offset of the UTF-16 offset `i` in `text`; `plain`: whether `text` has no surrogate. */
export function cp(text: string, i: number, plain: Map<string, boolean>): number {
  let p = plain.get(text);
  if (p === undefined) {
    p = !ANY_SURROGATE.test(text);
    plain.set(text, p);
  }
  if (p) return i;
  const pairs = text.slice(0, i).match(SURROGATE);
  return pairs ? i - pairs.length : i;
}

export interface SupportOptions {
  /** a sentence is scored from this many content words (3) */
  minWords?: number;
  /** read words without their digits, and numbers not at all */
  letters?: boolean;
  /** stems that are not content words */
  drop?: ReadonlySet<string>;
}

/**
 * Each scored sentence of `answer`, against the sentences of `given` (`[reference, text]` pairs, in order;
 * a tie goes to the earlier sentence).
 */
export function support(answer: string, given: Iterable<readonly [string, string]>, opts: SupportOptions = {}): SupportSentence[] {
  if (STEMS.size > STEMS_MAX) STEMS.clear();
  const word = opts.letters ? LETTER_WORD : WORD;
  const minWords = opts.minWords ?? MIN_WORDS;
  const drop = opts.drop;
  const scored: [number, number, [string, string][]][] = [];
  for (const [s, e] of bounds(answer)) {
    const words: [string, string][] = []; // [stem, the word as written]
    for (const w of answer.slice(s, e).match(word) ?? []) {
      const st = stemOf(w);
      if (st && !drop?.has(st)) words.push([st, w]);
    }
    if (words.length >= minWords) scored.push([...trim(answer, s, e), words]);
  }
  if (scored.length === 0) return [];
  const wanted = new Set<string>();
  for (const [, , words] of scored) for (const [w] of words) wanted.add(w);
  const keys: number[] = [];
  for (const w of wanted) {
    if (w.length >= 2) {
      const k = (w.charCodeAt(0) << 7) | w.charCodeAt(1);
      if (!PREFIX[k]) {
        PREFIX[k] = 1;
        keys.push(k);
      }
    }
  }
  // each source's sentences, and for each stem the answer uses, the sentences holding it (in order)
  const sources: [string, string, [number, number][], Map<string, number[]>][] = [];
  const held = new Set<string>();
  for (const [ref, raw] of given) {
    const [bs, index] = raw.length > INDEX_MIN ? sourceIndex(raw, opts.letters === true) : shortIndex(raw, word, wanted);
    sources.push([ref, raw, bs, index]);
    for (const w of wanted) if (index.has(w)) held.add(w);
  }
  for (const k of keys) PREFIX[k] = 0;
  const out: SupportSentence[] = [];
  const plain = new Map<string, boolean>();
  for (const [s, e, words] of scored) {
    const counts = new Map<string, number>();
    for (const [w] of words) counts.set(w, (counts.get(w) ?? 0) + 1);
    let best = 0;
    let atK = -1; // the earliest of the best: [source, sentence]
    let atU = -1;
    for (let k = 0; k < sources.length; k++) {
      const index = sources[k]![3];
      const score = new Map<number, number>();
      for (const [w, c] of counts) for (const u of index.get(w) ?? []) score.set(u, (score.get(u) ?? 0) + c);
      for (const [u, c] of score) {
        if (c > best || (c === best && (k < atK || (k === atK && u < atU)))) {
          best = c;
          atK = k;
          atU = u;
        }
      }
    }
    const missing: string[] = [];
    const gone = new Set<string>();
    for (const [w, written] of words) {
      if (!held.has(w) && !gone.has(w)) {
        gone.add(w);
        missing.push(strip(written));
      }
    }
    const item: SupportSentence = {
      start: cp(answer, s, plain),
      end: cp(answer, e, plain),
      text: answer.slice(s, e),
      unsupported_share: 1 - best / words.length,
      missing,
    };
    if (atK >= 0) {
      const [ref, raw, bs] = sources[atK]!;
      const [us, ue] = bs[atU]!;
      const [qs, qe] = trim(raw, us, ue);
      item.source = label(ref);
      item.quote = { start: cp(raw, qs, plain), end: cp(raw, qe, plain), text: raw.slice(qs, qe) };
    }
    out.push(item);
  }
  return out;
}

type SourceIndex = [[number, number][], Map<string, number[]>];

/** A short source's sentences, and for each stem in `wanted` the sentences holding it (`PREFIX` set). */
function shortIndex(raw: string, word: RegExp, wanted: Set<string>): SourceIndex {
  const bs = bounds(raw);
  const index = new Map<string, number[]>();
  for (let u = 0; u < bs.length; u++) {
    const ws = raw.slice(bs[u]![0], bs[u]![1]).match(word);
    if (ws === null) continue;
    let seen: Set<string> | null = null;
    for (const w of ws) {
      if (w.length <= 2) continue; // never a content word
      const k = prefix(w);
      if (k >= 0 && !PREFIX[k]) continue; // its stem starts as no stem the answer uses does
      const st = stemOf(w);
      if (wanted.has(st)) (seen ??= new Set<string>()).add(st);
    }
    if (seen === null) continue;
    for (const st of seen) {
      const list = index.get(st);
      if (list) list.push(u);
      else index.set(st, [u]);
    }
  }
  return [bs, index];
}

// a long source is indexed once, for every answer checked against it (each field of an extraction, each answer
// of a batch): its sentences and every stem it holds, for the last INDEXED long sources
const INDEX_MIN = 2000;
const INDEXED = 64;
const LONG: [Map<string, SourceIndex>, Map<string, SourceIndex>] = [new Map(), new Map()]; // words, letters

function sourceIndex(raw: string, letters: boolean): SourceIndex {
  const cache = LONG[letters ? 1 : 0];
  const hit = cache.get(raw);
  if (hit !== undefined) {
    cache.delete(raw); // the most recent last
    cache.set(raw, hit);
    return hit;
  }
  const word = letters ? LETTER_WORD : WORD;
  const bs = bounds(raw);
  const index = new Map<string, number[]>();
  for (let u = 0; u < bs.length; u++) {
    const ws = raw.slice(bs[u]![0], bs[u]![1]).match(word);
    if (ws === null) continue;
    const seen = new Set<string>();
    for (const w of ws) {
      if (w.length <= 2) continue;
      const st = stemOf(w);
      if (st) seen.add(st);
    }
    for (const st of seen) {
      const list = index.get(st);
      if (list) list.push(u);
      else index.set(st, [u]);
    }
  }
  if (cache.size >= INDEXED) cache.delete(cache.keys().next().value!);
  cache.set(raw, [bs, index]);
  return [bs, index];
}

/** The content stems of `text`, in order, as `support` reads its words (numbers included). */
export function stems(text: string): string[] {
  if (STEMS.size > STEMS_MAX) STEMS.clear();
  const out: string[] = [];
  for (const w of text.match(WORD) ?? []) {
    const st = stemOf(w);
    if (st) out.push(st);
  }
  return out;
}

/** Where each sentence of `text` stands (UTF-16 offsets), white space untrimmed, as `support` splits it. */
export function sentenceBounds(text: string): [number, number][] {
  return bounds(text);
}

/** The worst sentence's share, 0 when no sentence is scored. */
export function score(rows: readonly SupportSentence[]): number {
  let worst = 0;
  for (const r of rows) if (r.unsupported_share > worst) worst = r.unsupported_share;
  return worst;
}
