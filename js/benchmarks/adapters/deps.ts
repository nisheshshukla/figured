/**
 * The frameworks these scripts drive live outside the repository, in a directory named by $DEPS, so the
 * package itself never depends on them. Run every script here with:
 *
 *     DEPS=/path/to/scratch node --experimental-import-meta-resolve js/benchmarks/adapters/<script>.ts
 *
 * after, in that directory:
 *
 *     npm init -y && npm install @anthropic-ai/claude-agent-sdk @openai/agents langchain @langchain/core \
 *       @langchain/langgraph ai @modelcontextprotocol/sdk @modelcontextprotocol/client \
 *       @modelcontextprotocol/server zod
 *     (cd /path/to/figured/js && npm run build && npm pack --pack-destination "$OLDPWD") && npm install ./figured-*.tgz
 *
 * so that figured is imported as a user would install it (`FIGURED_SRC=1` imports js/src instead).
 */
import { pathToFileURL } from "node:url";

if (!process.env.DEPS) throw new Error("set DEPS to the directory where the frameworks are installed");
export const DEPS = process.env.DEPS;
const BASE = pathToFileURL(DEPS.replace(/\/?$/, "/")).href;

/** Import a package installed under $DEPS. */
export function dep(name: string): Promise<any> {
  return import(import.meta.resolve(name, BASE));
}

/** Import a module of figured: the package installed under $DEPS, or with FIGURED_SRC=1 the source. */
export function fig(sub: string): Promise<any> {
  if (process.env.FIGURED_SRC) return import(new URL(`../../src/${sub === "adapters" ? "adapters/index" : sub}.ts`, import.meta.url).href);
  return dep(`figured/${sub}`);
}

/** The installed version of a package under $DEPS. */
export async function version(name: string): Promise<string> {
  const { readFileSync } = await import("node:fs");
  return JSON.parse(readFileSync(`${DEPS}/node_modules/${name}/package.json`, "utf8")).version;
}

export function check(cond: unknown, msg: string): asserts cond {
  if (!cond) throw new Error("FAILED: " + msg);
}
