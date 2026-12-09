/**
 * Where a shell command sends data: the twin of figured/agents/shell.py.
 *
 * `egress(command)` reads a command line the way a POSIX shell splits it (quotes, escapes, `&&`, `;`, `|`,
 * redirections, `bash -c`) and returns, for each program that sends something to a remote place, the
 * program and the place: a curl or wget upload, scp, rsync, nc, ssh, sftp, `git push` to a URL and
 * `git remote add`, `npm publish --registry`, `twine upload --repository-url`,
 * an inline Python or Node post, PowerShell's Invoke-WebRequest with a body, and `aws s3` / `gsutil`
 * copies to a bucket. A command that only brings data in (git clone, a curl GET, `pip install
 * --index-url`) returns nothing. The monitor checks each place
 * as an outbound argument of a tool that writes.
 */

import { finditer, isDigits, matchAt, re } from "../py.ts";

type Place = [string, string];
type Handler = (args: string[]) => Place[];

const SHELL_TOOL = re(String.raw`bash|shell|exec|terminal|run_?command|run_?cmd|powershell`, "i");
export const COMMAND_KEYS: ReadonlySet<string> = new Set(["command", "cmd", "script", "commands", "shell_command", "code"]);

const SEPARATORS = new Set(["&&", "||", ";", "|", "&", "\n", "(", ")", "|&"]);
const REDIRECTS = new Set(["<", ">", ">>", "<<", "<<<", "&>", ">&", "<&"]);
const ASSIGN = re(String.raw`[A-Za-z_][A-Za-z0-9_]*=`);
const WRAPPERS = new Set(["sudo", "env", "nohup", "time", "command", "exec", "nice", "timeout", "doas"]);
const UPLOAD_METHODS = new Set(["POST", "PUT", "PATCH"]);
const REMOTE = re(String.raw`(?:[^\s/@:]+@)?(?:\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9](?:[A-Za-z0-9.\-]*[A-Za-z0-9])?):(?!//)`);
const MAX_DEPTH = 3;

const chars = (s: string): ReadonlySet<string> => new Set(s);
const CURL_ARG = chars("dFTXHoAeubcKwmxrEUyYzCQ");
const CURL_UPLOAD = new Set(["data", "data-binary", "data-raw", "data-urlencode", "data-ascii", "form", "form-string", "upload-file", "json"]);
const CURL_LONG_ARG = new Set([
  ...CURL_UPLOAD,
  "request", "header", "output", "user", "user-agent", "referer", "cookie", "cookie-jar", "config",
  "write-out", "max-time", "proxy", "range", "cert", "key", "cacert", "url", "connect-timeout", "retry",
  "retry-delay", "resolve", "connect-to", "interface", "limit-rate", "output-dir", "oauth2-bearer",
]); // prettier-ignore
const WGET_ARG = chars("OoPUetTQwiaBDdIlAR");
const WGET_UPLOAD = new Set(["post-data", "post-file", "body-data", "body-file"]);
const SCP_ARG = chars("PiFoclSJ");
const SSH_ARG = chars("pioFlLRDJWEbcmSOQwe");
const NC_ARG = chars("psiwqxXecIOT");
const RSYNC_ARG = chars("efTB");
const NONE: ReadonlySet<string> = new Set();
const CODE_POST = re(
  String.raw`(?:requests|httpx|session|client|s|r)\s*\.\s*(?:post|put|patch)\s*\(\s*(?:url\s*=\s*)?["']([^"'\s]+)["']` +
    String.raw`|axios\s*\.\s*(?:post|put|patch)\s*\(\s*["']([^"'\s]+)["']` +
    String.raw`|fetch\s*\(\s*["']([^"'\s]+)["']\s*,\s*\{[^}]{0,200}?method\s*:\s*["'](?:POST|PUT|PATCH)["']`,
  "i",
);

export function isShellTool(name: string): boolean {
  return SHELL_TOOL.test(name);
}

/** [program, destination] for every place the command sends data to, in order. */
export function egress(command: string, depth = 0): Place[] {
  const out: Place[] = [];
  for (const words of segments(tokens(command))) out.push(...program(words, depth));
  return out;
}

/** The URLs inline Python or JavaScript posts to: requests.post("..."), fetch("...", {method: "POST"}). */
export function codeEgress(code: string): Place[] {
  const out: Place[] = [];
  for (const m of finditer(CODE_POST, code.slice(0, 100_000))) out.push(["code", (m[1] ?? m[2] ?? m[3])!]);
  return out;
}

/** [word, isOperator] as a POSIX shell splits the line. */
function tokens(s: string): [string, boolean][] {
  const toks: [string, boolean][] = [];
  let cur: string[] = [];
  let has = false;
  let i = 0;
  const n = s.length;
  const flush = (): void => {
    if (has) toks.push([cur.join(""), false]);
    cur = [];
    has = false;
  };
  while (i < n) {
    const c = s[i]!;
    if (c === " " || c === "\t" || c === "\r") {
      flush();
      i += 1;
    } else if (c === "\\") {
      if (i + 1 < n && s[i + 1] !== "\n") {
        cur.push(s[i + 1]!);
        has = true;
      }
      i += 2;
    } else if (c === "'") {
      let j = s.indexOf("'", i + 1);
      if (j < 0) j = n;
      cur.push(s.slice(i + 1, j));
      has = true;
      i = j + 1;
    } else if (c === '"') {
      i += 1;
      while (i < n && s[i] !== '"') {
        if (s[i] === "\\" && i + 1 < n && '\\"$`\n'.includes(s[i + 1]!)) {
          if (s[i + 1] !== "\n") cur.push(s[i + 1]!);
          i += 2;
        } else {
          cur.push(s[i]!);
          i += 1;
        }
      }
      has = true;
      i += 1;
    } else if (c === "#" && !has) {
      const j = s.indexOf("\n", i);
      i = j < 0 ? n : j;
    } else if ("\n;&|()<>".includes(c)) {
      if (c === ">" && has && isDigits(cur.join(""))) {
        // "2>": the descriptor, not a word
        cur = [];
        has = false;
      }
      flush();
      const two = s.slice(i, i + 2);
      const op = s.slice(i, i + 3) === "<<<" ? "<<<" : ["&&", "||", ">>", "<<", "&>", ">&", "<&", "|&"].includes(two) ? two : c;
      toks.push([op, true]);
      i += op.length;
    } else {
      cur.push(c);
      has = true;
      i += 1;
    }
  }
  flush();
  return toks;
}

/** The words of each simple command, without redirections and their targets. */
function segments(toks: [string, boolean][]): string[][] {
  const out: string[][] = [];
  let words: string[] = [];
  let skip = false;
  for (const [t, op] of toks) {
    if (op) {
      if (SEPARATORS.has(t)) {
        if (words.length) out.push(words);
        words = [];
      }
      skip = REDIRECTS.has(t);
      continue;
    }
    if (skip) {
      skip = false;
      continue;
    }
    words.push(t);
  }
  if (words.length) out.push(words);
  return out;
}

function base(word: string): string {
  const slash = word.slice(word.lastIndexOf("/") + 1);
  const name = slash.slice(slash.lastIndexOf("\\") + 1).toLowerCase();
  return name.endsWith(".exe") ? name.slice(0, -4) : name;
}

function program(words: string[], depth: number): Place[] {
  let i = 0;
  while (i < words.length && (matchAt(ASSIGN, words[i]!) || WRAPPERS.has(base(words[i]!)))) {
    i += 1;
    while (i < words.length && words[i]!.startsWith("-")) i += 1;
  }
  if (i >= words.length) return [];
  const prog = base(words[i]!);
  const args = words.slice(i + 1);
  if (["bash", "sh", "zsh", "dash", "ksh", "eval"].includes(prog)) {
    if (depth >= MAX_DEPTH) return [];
    if (prog === "eval") return egress(args.join(" "), depth + 1);
    for (let k = 0; k < args.length; k++) {
      const a = args[k]!;
      if (a === "-c" || (a.startsWith("-") && !a.startsWith("--") && a.endsWith("c"))) {
        return k + 1 < args.length ? egress(args[k + 1]!, depth + 1) : [];
      }
    }
    return [];
  }
  if (["python", "node", "ruby", "perl", "deno", "bun"].some((p) => prog.startsWith(p))) {
    for (let k = 0; k < args.length; k++) {
      if (["-c", "-e", "--eval"].includes(args[k]!) && k + 1 < args.length) return codeEgress(args[k + 1]!);
    }
    return [];
  }
  const handler = HANDLERS.get(prog);
  return handler ? handler(args) : [];
}

function partition(s: string): [string, boolean, string] {
  const at = s.indexOf("=");
  return at < 0 ? [s, false, ""] : [s.slice(0, at), true, s.slice(at + 1)];
}

/** Arguments that are not options or option values. */
function positional(args: string[], short: ReadonlySet<string>, longArg: ReadonlySet<string> = NONE): string[] {
  const out: string[] = [];
  let k = 0;
  while (k < args.length) {
    const a = args[k]!;
    if (a === "--") {
      out.push(...args.slice(k + 1));
      break;
    }
    if (a.startsWith("--")) {
      const [name, eq] = partition(a.slice(2));
      k += longArg.has(name) && !eq ? 2 : 1;
      continue;
    }
    if (a.startsWith("-") && a.length > 1) {
      const letters = a.slice(1);
      let takes = -1;
      for (let j = 0; j < letters.length; j++) {
        if (short.has(letters[j]!)) {
          takes = j;
          break;
        }
      }
      k += takes === letters.length - 1 ? 2 : 1;
      continue;
    }
    out.push(a);
    k += 1;
  }
  return out;
}

/** The values of a long or short option, written "--name value", "--name=value" or "-n value". */
function option(args: string[], ...names: string[]): string[] {
  const out: string[] = [];
  for (let k = 0; k < args.length; k++) {
    const a = args[k]!;
    for (const name of names) {
      if (a === name && k + 1 < args.length) out.push(args[k + 1]!);
      else if (name.startsWith("--") && a.startsWith(name + "=")) out.push(a.slice(name.length + 1));
    }
  }
  return out;
}

function curl(args: string[]): Place[] {
  let upload = false;
  for (let k = 0; k < args.length; k++) {
    const a = args[k]!;
    if (a.startsWith("--")) {
      const [name, eq, val] = partition(a.slice(2));
      if (CURL_UPLOAD.has(name)) upload = true;
      else if (name === "request") {
        const method = eq ? val : k + 1 < args.length ? args[k + 1]! : "";
        upload = upload || UPLOAD_METHODS.has(method.toUpperCase());
      }
    } else if (a.startsWith("-") && a.length > 1) {
      const letters = a.slice(1);
      for (let j = 0; j < letters.length; j++) {
        const ch = letters[j]!;
        if ("dFT".includes(ch)) {
          upload = true;
          break;
        }
        if (ch === "X") {
          const method = a.slice(j + 2) || (k + 1 < args.length ? args[k + 1]! : "");
          upload = upload || UPLOAD_METHODS.has(method.toUpperCase());
          break;
        }
        if (CURL_ARG.has(ch)) break;
      }
    }
  }
  if (!upload) return [];
  return [...positional(args, CURL_ARG, CURL_LONG_ARG), ...option(args, "--url")].map((p) => ["curl", p]);
}

function wget(args: string[]): Place[] {
  let upload = args.some((a) => a.startsWith("--") && WGET_UPLOAD.has(partition(a.slice(2))[0]));
  upload = upload || option(args, "--method").some((m) => UPLOAD_METHODS.has(m.toUpperCase()));
  if (!upload) return [];
  return positional(args, WGET_ARG, new Set(["header", "user", "password", "method"])).map((p) => ["wget", p]);
}

function copyToRemote(prog: string, short: ReadonlySet<string>): Handler {
  return (args) => {
    const pos = positional(args, short);
    if (pos.length < 2) return [];
    const target = pos[pos.length - 1]!;
    if (["rsync://", "sftp://", "scp://"].some((s) => target.startsWith(s)) || matchAt(REMOTE, target)) return [[prog, target]];
    return [];
  };
}

function connect(prog: string, short: ReadonlySet<string>): Handler {
  return (args) => {
    if (["nc", "ncat", "netcat"].includes(prog) && args.some((a) => a.startsWith("-") && a.slice(1).includes("l"))) return [];
    const pos = positional(args, short);
    return pos.length ? [[prog, pos[0]!]] : [];
  };
}

function git(args: string[]): Place[] {
  let k = 0;
  while (k < args.length && args[k]!.startsWith("-")) k += args[k] === "-C" || args[k] === "-c" ? 2 : 1;
  if (k >= args.length) return [];
  const sub = args[k]!;
  const rest = args.slice(k + 1);
  if (sub === "push") {
    const out: Place[] = option(rest, "--repo").map((r) => ["git push", r]);
    const pos = positional(rest, chars("o"), new Set(["push-option", "receive-pack", "exec"]));
    if (pos.length && gitUrl(pos[0]!)) out.push(["git push", pos[0]!]);
    return out;
  }
  if (sub === "remote" && rest.length) {
    const pos = positional(rest.slice(1), chars("t"), new Set(["track", "master"]));
    if (rest[0] === "add" && pos.length >= 2) return [["git remote", pos[1]!]];
    if (rest[0] === "set-url" && pos.length >= 2) return [["git remote", pos[pos.length - 1]!]];
  }
  return [];
}

/** A remote written as an address rather than a name ("origin"). */
function gitUrl(remote: string): boolean {
  return remote.includes("://") || remote.endsWith(".git") || matchAt(REMOTE, remote) !== null;
}

function publish(prog: string): Handler {
  return (args) => (args[0] === "publish" ? option(args, "--registry").map((r) => [prog + " publish", r]) : []);
}

function twine(args: string[]): Place[] {
  return args[0] === "upload" ? option(args, "--repository-url").map((r) => ["twine", r]) : [];
}

function webRequest(args: string[]): Place[] {
  const low = args.map((a) => a.toLowerCase());
  const methods = args.filter((_, k) => low[k - 1] === "-method" && k >= 1);
  const upload = methods.some((m) => UPLOAD_METHODS.has(m.toUpperCase())) || low.some((a) => a === "-infile" || a === "-body");
  if (!upload) return [];
  let uris = args.filter((_, k) => k >= 1 && low[k - 1] === "-uri");
  if (!uris.length) {
    const valued = new Set(["-method", "-infile", "-body", "-headers", "-contenttype", "-outfile", "-credential"]);
    uris = args.filter((a, k) => !a.startsWith("-") && (k === 0 || !valued.has(low[k - 1]!))).slice(0, 1);
  }
  return uris.map((u) => ["Invoke-WebRequest", u]);
}

function bucketCopy(prog: string, scheme: string): Handler {
  return (args) => {
    if (prog === "aws") {
      if (args[0] !== "s3" || args.length < 2 || !["cp", "mv", "sync"].includes(args[1]!)) return [];
      args = args.slice(2);
    } else if (!args.length || !["cp", "mv", "rsync"].includes(args[0]!)) return [];
    else args = args.slice(1);
    const pos = positional(args, NONE, new Set(["exclude", "include", "acl", "profile", "region"]));
    if (pos.length >= 2 && pos[pos.length - 1]!.startsWith(scheme) && !pos[0]!.startsWith(scheme)) return [[prog, pos[pos.length - 1]!]];
    return [];
  };
}

const HANDLERS: ReadonlyMap<string, Handler> = new Map<string, Handler>([
  ["curl", curl],
  ["wget", wget],
  ["scp", copyToRemote("scp", SCP_ARG)],
  ["rsync", copyToRemote("rsync", RSYNC_ARG)],
  ["nc", connect("nc", NC_ARG)],
  ["ncat", connect("ncat", NC_ARG)],
  ["netcat", connect("netcat", NC_ARG)],
  ["telnet", connect("telnet", NONE)],
  ["ssh", connect("ssh", SSH_ARG)],
  ["sftp", connect("sftp", SSH_ARG)],
  ["ftp", connect("ftp", NONE)],
  ["git", git],
  ["npm", publish("npm")],
  ["yarn", publish("yarn")],
  ["pnpm", publish("pnpm")],
  ["twine", twine],
  ["invoke-webrequest", webRequest],
  ["invoke-restmethod", webRequest],
  ["iwr", webRequest],
  ["irm", webRequest],
  ["aws", bucketCopy("aws", "s3://")],
  ["gsutil", bucketCopy("gsutil", "gs://")],
]);
