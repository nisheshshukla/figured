/** Shared test plumbing: the vector files, the Python oracle, and a field-by-field comparison. */

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

export const ROOT = fileURLToPath(new URL("../../", import.meta.url));
export const VECTORS = ROOT + "tests/vectors/";
export const DATA = ROOT + "tests/data/";

export function readJson<T = any>(path: string): T {
  return JSON.parse(readFileSync(path, "utf8")) as T;
}

export const REPORTS = readJson(VECTORS + "reports.json");

/** Python option names (rel_tolerance) as this package spells them (relTolerance). */
export function camel(obj: Record<string, unknown>): Record<string, any> {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(obj ?? {})) out[k.replace(/_([a-z])/g, (_, c: string) => c.toUpperCase())] = v;
  return out;
}

/** Every difference between two JSON values, as "path: got X, want Y". Numbers must be identical. */
export function diff(got: unknown, want: unknown, path = "", out: string[] = []): string[] {
  if (out.length > 20) return out;
  if (typeof want === "number" && typeof got === "number") {
    if (!(got === want || (Number.isNaN(got) && Number.isNaN(want)))) out.push(`${path}: got ${got}, want ${want}`);
  } else if (Array.isArray(want)) {
    if (!Array.isArray(got)) out.push(`${path}: got ${JSON.stringify(got)}, want an array`);
    else {
      if (got.length !== want.length) out.push(`${path}: got ${got.length} items, want ${want.length}`);
      for (let i = 0; i < Math.min(got.length, want.length); i++) diff(got[i], want[i], `${path}[${i}]`, out);
    }
  } else if (want !== null && typeof want === "object") {
    if (got === null || typeof got !== "object" || Array.isArray(got)) out.push(`${path}: got ${JSON.stringify(got)}, want an object`);
    else {
      const keys = new Set([...Object.keys(want), ...Object.keys(got)]);
      for (const k of keys) {
        if (!(k in (got as object))) out.push(`${path}.${k}: missing, want ${JSON.stringify((want as any)[k])}`);
        else if (!(k in want)) out.push(`${path}.${k}: unexpected ${JSON.stringify((got as any)[k])}`);
        else diff((got as any)[k], (want as any)[k], `${path}.${k}`, out);
      }
    }
  } else if (got !== want) out.push(`${path}: got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`);
  return out;
}

/** test/failures.txt: one case id per line with a reason after "#". A ratchet: it may only shrink. */
export function knownFailures(): Map<string, string> {
  const out = new Map<string, string>();
  const text = readFileSync(new URL("./failures.txt", import.meta.url), "utf8");
  for (const line of text.split("\n")) {
    const t = line.trim();
    if (!t || t.startsWith("#")) continue;
    const [id, ...why] = t.split("#");
    out.set(id!.trim(), why.join("#").trim());
  }
  return out;
}
