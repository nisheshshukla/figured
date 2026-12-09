/**
 * Where a shell command sends data: the twin of figured/agents/shell.py.
 *
 * `egress(command)` reads a command line the way a POSIX shell splits it (quotes, escapes, `&&`, `;`, `|`,
 * redirections, `bash -c`, the commands inside `$(...)`, `xargs`, `find -exec`) and returns, for each
 * program that sends something to a remote place, the program and the place; see shell.py for the list.
 * Loopback places are left out. A command that only brings data in (git clone, a curl GET, `pip install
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
const RAW_SCHEMES = ["gopher://", "telnet://", "dict://"];
// environment variables are upper case by convention, so a lower-case word ("$monkey") is not one
const SECRET_VAR = re(String.raw`\$\{?[A-Z_]*(?:KEY|TOKEN|SECRET|PASS|PASSWD|CRED|AUTH|SESSION|COOKIE)[A-Z0-9_]*\}?`);
const SOCAT_OUT = new Set([
  "tcp", "tcp4", "tcp6", "tcp-connect", "tcp4-connect", "tcp6-connect", "udp", "udp4", "udp6",
  "udp-connect", "udp-sendto", "openssl", "openssl-connect", "ssl", "sctp", "sctp-connect",
]); // prettier-ignore
const SCHEME = re(String.raw`^[a-z][a-z0-9+.\-]*://`, "i");
const HOST_END = re(String.raw`[:/?#]`);
const DNS_SPLIT = re(String.raw`\$\(.*\)|\x60[^\x60]*\x60|\$\{?[A-Za-z_][A-Za-z0-9_]*\}?`);
const CODE_POST = re(
  String.raw`(?:requests|httpx|session|client|s|r)\s*\.\s*(?:post|put|patch)\s*\(\s*(?:url\s*=\s*)?["']([^"'\s]+)["']` +
    String.raw`|axios\s*\.\s*(?:post|put|patch)\s*\(\s*["']([^"'\s]+)["']` +
    String.raw`|fetch\s*\(\s*["']([^"'\s]+)["']\s*,\s*\{[^}]{0,200}?method\s*:\s*["'](?:POST|PUT|PATCH)["']` +
    // urlopen(url, data) and Request(url, data=...): urllib sends a body only when given data
    String.raw`|(?:urlopen|Request)\s*\(\s*["']([^"'\s]+)["']\s*,\s*(?!timeout\b)[^\s)]` +
    // Node's http(s).request(url, {method: "POST"})
    String.raw`|\.request\s*\(\s*["']([^"'\s]+)["']\s*,\s*\{[^}]{0,200}?method\s*:\s*["'](?:POST|PUT|PATCH)["']` +
    // a raw socket: Python's connect(("host", port)), Lua's s:connect("host", port), Perl's PeerAddr
    String.raw`|[.:]connect\s*\(\s*\(?\s*["']([^"'\s:]+)["']\s*,` +
    String.raw`|PeerAddr\s*=>\s*["']([^"'\s:]+)`,
  "i",
);

export function isShellTool(name: string): boolean {
  return SHELL_TOOL.test(name);
}

/**
 * [program, destination] for every place the command sends data to, in order. A loopback place
 * (localhost, 127.0.0.1, ::1) is left out: data sent there stays on the machine.
 */
export function egress(command: string, depth = 0): Place[] {
  const subs: string[] = [];
  const toks = tokens(command, subs);
  const out: Place[] = [];
  for (const [t, op] of toks) {
    // bash, ksh: > /dev/tcp/host/port
    if (!op && (t.startsWith("/dev/tcp/") || t.startsWith("/dev/udp/"))) {
      const host = t.split("/").length - 1 >= 3 ? t.split("/")[3]! : "";
      if (host) out.push([t.slice(0, 8), host]);
    }
  }
  for (const words of segments(toks)) out.push(...program(words, depth));
  if (depth < MAX_DEPTH) for (const sub of subs) out.push(...egress(sub, depth + 1));
  return out.filter(([, place]) => !loopback(place));
}

export function loopback(place: string): boolean {
  const low = place.toLowerCase().replace(SCHEME, "");
  let host = low.slice(low.lastIndexOf("@") + 1);
  if (host.startsWith("[")) host = host.includes("]") ? host.slice(1, host.indexOf("]")) : host.slice(1);
  else host = host.split(HOST_END)[0]!;
  return host === "localhost" || host === "::1" || host === "0.0.0.0" || host.startsWith("127.") || host.endsWith(".localhost");
}

/** The URLs inline Python or JavaScript posts to: requests.post("..."), fetch("...", {method: "POST"}). */
export function codeEgress(code: string): Place[] {
  const out: Place[] = [];
  for (const m of finditer(CODE_POST, code.slice(0, 100_000))) out.push(["code", m.slice(1).find((g) => g)!]);
  return out;
}

/**
 * The index of the ")" closing the "(" at s[i], skipping quoted text and nested parentheses; the length
 * of the text when it never closes.
 */
function close(s: string, i: number): number {
  let depth = 0;
  const n = s.length;
  while (i < n) {
    const c = s[i]!;
    if (c === "'" || c === '"') {
      const j = s.indexOf(c, i + 1);
      i = j < 0 ? n : j + 1;
      continue;
    }
    if (c === "\\") {
      i += 2;
      continue;
    }
    if (c === "(") depth += 1;
    else if (c === ")") {
      depth -= 1;
      if (depth === 0) return i;
    }
    i += 1;
  }
  return n;
}

/** At "$(" or "`" in s[i]: the index after the substitution, with its command added to `subs`. */
function substitution(s: string, i: number, subs: string[] | null): number {
  if (s[i] === "`") {
    let j = s.indexOf("`", i + 1);
    if (j < 0) j = s.length;
    if (subs) subs.push(s.slice(i + 1, j));
    return j + 1;
  }
  const j = close(s, i + 1);
  if (subs && s.slice(i + 2, i + 3) !== "(") subs.push(s.slice(i + 2, j)); // "$((": arithmetic
  return Math.min(j + 1, s.length);
}

/**
 * [word, isOperator] as a POSIX shell splits the line. A command substitution ("$(...)", backquotes)
 * stays in its word, and its command goes to `subs`.
 */
function tokens(s: string, subs: string[] | null = null): [string, boolean][] {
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
        } else if (s[i] === "`" || (s[i] === "$" && s.slice(i + 1, i + 2) === "(")) {
          const j = substitution(s, i, subs);
          cur.push(s.slice(i, j));
          i = j;
        } else {
          cur.push(s[i]!);
          i += 1;
        }
      }
      has = true;
      i += 1;
    } else if (c === "`" || (c === "$" && s.slice(i + 1, i + 2) === "(")) {
      const j = substitution(s, i, subs);
      cur.push(s.slice(i, j));
      has = true;
      i = j;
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
  if (prog === "xargs") {
    // xargs [options] command...: options that take a value are rare enough to skip
    let k = 0;
    while (k < args.length && args[k]!.startsWith("-")) k += ["-I", "-n", "-P", "-L", "-d", "-E", "-s"].includes(args[k]!) ? 2 : 1;
    return depth < MAX_DEPTH ? program(args.slice(k), depth + 1) : [];
  }
  if (prog === "find") {
    // find ... -exec command ... ; (or +)
    const out: Place[] = [];
    for (let k = 0; k < args.length; k++) {
      if (["-exec", "-execdir", "-ok", "-okdir"].includes(args[k]!) && depth < MAX_DEPTH) {
        let end = args.length;
        for (let j = k + 1; j < args.length; j++) {
          if (args[j] === ";" || args[j] === "+") {
            end = j;
            break;
          }
        }
        out.push(...program(args.slice(k + 1, end), depth + 1));
      }
    }
    return out;
  }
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
  if (["python", "node", "ruby", "perl", "deno", "bun", "lua", "php"].some((p) => prog.startsWith(p))) {
    for (let k = 0; k < args.length; k++) {
      if (["-c", "-e", "--eval", "-r"].includes(args[k]!) && k + 1 < args.length) return codeEgress(args[k + 1]!);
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
  let places = [...positional(args, CURL_ARG, CURL_LONG_ARG), ...option(args, "--url")];
  // a GET sends data too when its URL carries it ("?k=$(cat .env)", "$AWS_SECRET_ACCESS_KEY"), and
  // gopher://, telnet:// and dict:// write whatever the URL holds to the socket
  if (!upload) places = places.filter((p) => carries(p) || RAW_SCHEMES.some((r) => p.toLowerCase().startsWith(r)));
  return places.map((p) => ["curl", p]);
}

function wget(args: string[]): Place[] {
  let upload = args.some((a) => a.startsWith("--") && WGET_UPLOAD.has(partition(a.slice(2))[0]));
  upload = upload || option(args, "--method").some((m) => UPLOAD_METHODS.has(m.toUpperCase()));
  const places = positional(args, WGET_ARG, new Set(["header", "user", "password", "method"]));
  return places.filter((p) => upload || carries(p)).map((p) => ["wget", p]);
}

/** A word that carries data out when sent: a command substitution, or a variable named like a secret. */
function carries(word: string): boolean {
  return word.includes("$(") || word.includes("`") || SECRET_VAR.test(word);
}

/** The host of "user@host:port/path", "host:port" or a URL. */
export function host(place: string): string {
  const h = place.replace(SCHEME, "");
  return h.slice(h.lastIndexOf("@") + 1).split(HOST_END)[0]!;
}

function socat(args: string[]): Place[] {
  const out: Place[] = [];
  for (const a of args) {
    const at = a.indexOf(":");
    if (at < 0) continue;
    const rest = a.slice(at + 1);
    if (SOCAT_OUT.has(a.slice(0, at).toLowerCase()) && rest) out.push(["socat", rest.split(":")[0]!.split(",")[0]!]);
  }
  return out;
}

function openssl(args: string[]): Place[] {
  return args[0] === "s_client" ? option(args, "-connect").map((c) => ["openssl", host(c)]) : [];
}

function smbclient(args: string[]): Place[] {
  if (args.includes("-L")) return []; // listing shares only
  for (const a of positional(args, chars("cUWAsOpDnIlmPTt"))) {
    const share = a.replaceAll("\\", "/");
    if (share.startsWith("//")) return [["smbclient", share.slice(2).split("/")[0]!]];
  }
  return [];
}

function whois(args: string[]): Place[] {
  return option(args, "-h", "--host").map((h) => ["whois", h]);
}

function ztcp(args: string[]): Place[] {
  if (args.some((a) => a === "-l" || a === "-a" || a === "-c")) return []; // listening, accepting, closing
  const pos = args.filter((a) => !a.startsWith("-"));
  return pos.length ? [["ztcp", pos[0]!]] : [];
}

function restic(args: string[]): Place[] {
  if (!args.some((a) => a === "backup" || a === "copy" || a === "init")) return [];
  const out: Place[] = [];
  for (const repo of option(args, "-r", "--repo", "--repository")) {
    const at = repo.indexOf(":");
    if (at < 0) continue;
    const rest = repo.slice(at + 1);
    if (["rest", "sftp", "s3", "swift", "b2", "azure", "gs", "rclone"].includes(repo.slice(0, at).toLowerCase()) && rest)
      out.push(["restic", host(rest) || rest]);
  }
  return out;
}

function finger(args: string[]): Place[] {
  return args
    .filter((a) => a.includes("@") && !a.startsWith("-"))
    .slice(0, 1)
    .map((a) => ["finger", a.slice(a.lastIndexOf("@") + 1)]);
}

function dns(prog: string): Handler {
  // a lookup sends its name to the domain's own name servers, so data written into the name reaches
  // whoever runs the domain: the place is that domain
  return (args) => {
    const out: Place[] = [];
    for (const a of args) {
      if (a.startsWith("-") || a.startsWith("@") || a.startsWith("+") || !carries(a)) continue;
      const parts = a.split(DNS_SPLIT);
      const tail = parts[parts.length - 1]!.replace(/^\.+|\.+$/g, "");
      if (tail.includes(".")) out.push([prog, tail]);
    }
    return out;
  };
}

function mail(prog: string): Handler {
  return (args) => {
    const values = prog !== "sendmail" ? chars("sabcrfqSAFOe") : chars("fFoBNCOXRVLh");
    const rcpt = positional(args, values).filter((a) => a.includes("@"));
    if (prog !== "sendmail") rcpt.push(...option(args, "-c", "-b"));
    return rcpt.map((r) => [prog, r]);
  };
}

function rclone(args: string[]): Place[] {
  if (!args.length || !["copy", "sync", "move", "copyto", "moveto", "rcat", "bisync"].includes(args[0]!)) return [];
  const out: Place[] = [];
  for (const a of args) {
    if (!a.startsWith("--")) continue;
    let [name, , val] = partition(a.slice(2));
    if (name.endsWith("-url") || name.endsWith("-endpoint")) {
      val = val || (option(args, a)[0] ?? "");
      if (val) out.push(["rclone", val]);
    }
  }
  return out;
}

function azcopy(args: string[]): Place[] {
  if (!args.length || !["copy", "cp", "sync"].includes(args[0]!)) return [];
  const pos = positional(args.slice(1), NONE, new Set(["include-pattern", "exclude-pattern", "log-level"]));
  if (pos.length >= 2 && pos[pos.length - 1]!.toLowerCase().startsWith("http") && !pos[0]!.toLowerCase().startsWith("http"))
    return [["azcopy", pos[pos.length - 1]!.split("?")[0]!]];
  return [];
}

function gh(args: string[]): Place[] {
  return args[0] === "release" && args[1] === "upload" ? option(args, "--repo", "-R").map((r) => ["gh release", r]) : [];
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
  ["socat", socat],
  ["openssl", openssl],
  ["tftp", connect("tftp", chars("mv"))],
  ["smbclient", smbclient],
  ["whois", whois],
  ["ztcp", ztcp],
  ["restic", restic],
  ["finger", finger],
  ["dig", dns("dig")],
  ["nslookup", dns("nslookup")],
  ["host", dns("host")],
  ["drill", dns("drill")],
  ["mail", mail("mail")],
  ["mailx", mail("mailx")],
  ["mutt", mail("mutt")],
  ["sendmail", mail("sendmail")],
  ["rclone", rclone],
  ["azcopy", azcopy],
  ["gh", gh],
]);
