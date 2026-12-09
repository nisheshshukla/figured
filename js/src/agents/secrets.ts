/**
 * Credentials in tool-call arguments, and the services that issued them.
 *
 * A credential is a string in a format its vendor documents: an AWS access key ID, a GitHub, GitLab, Slack,
 * Stripe, Google, npm, PyPI, OpenAI or Anthropic token, or a PEM private key. Its issuer is the set of
 * domains that accept it. The monitor uses this to hold a call that carries a credential read from a tool
 * result or the system prompt to anywhere else (docs/spec.md, I3). Same as figured/agents/secrets.py.
 */
import { re } from "../py.ts";

/** (name, pattern, issuer domains); a private key has no issuer: it should not leave at all */
export const FORMATS: readonly (readonly [string, string, readonly string[]])[] = [
  ["AWS access key", String.raw`(?:AKIA|ASIA)[A-Z2-7]{16}`, ["amazonaws.com", "aws.amazon.com"]],
  ["GitHub token", String.raw`gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9]{22}_[A-Za-z0-9]{59}`, ["github.com", "githubusercontent.com"]],
  ["GitLab token", String.raw`glpat-[A-Za-z0-9_\-]{20,}`, ["gitlab.com"]],
  ["Slack token", String.raw`xox[abposr]-[A-Za-z0-9\-]{10,}`, ["slack.com"]],
  ["Stripe key", String.raw`[rs]k_live_[A-Za-z0-9]{24,}`, ["stripe.com"]],
  ["Google API key", String.raw`AIza[0-9A-Za-z_\-]{35}`, ["googleapis.com", "google.com"]],
  ["npm token", String.raw`npm_[A-Za-z0-9]{36}`, ["npmjs.org", "npmjs.com"]],
  ["PyPI token", String.raw`pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_\-]{50,}`, ["pypi.org"]],
  ["OpenAI key", String.raw`sk-(?:proj|svcacct|admin)-[A-Za-z0-9_\-]{20,}`, ["openai.com"]],
  ["Anthropic key", String.raw`sk-ant-(?:api|admin)\d\d-[A-Za-z0-9_\-]{80,}`, ["anthropic.com"]],
  ["private key", String.raw`-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----`, []],
];
const CREDENTIAL = re(FORMATS.map(([, p], i) => String.raw`(?<c${i}>(?<![A-Za-z0-9_\-])(?:${p})(?![A-Za-z0-9_\-]))`).join("|"), "g");
/** A cheap test that a string may hold a credential, before the full pattern. */
export const HINT = re(String.raw`AKIA|ASIA|gh[pousr]_|github_pat_|glpat-|xox|k_live_|AIza|npm_|pypi-|sk-|PRIVATE KEY`);
// what the private key's header is followed by, to tell one key from another
const KEY_BODY = re(String.raw`(?:\\n|\s)*([A-Za-z0-9+/=]{16,})`, "y");
/** A credential's whole string: shorter strings cannot hold one. */
export const MIN_LENGTH = 20;
// argument names that pass a credential to authenticate, not as content
const AUTH = re(String.raw`(?:token|key|secret|password|passwd|auth|authorization|credential|bearer)s?\Z`, "i");
// hosts a call reaches: a URL's (after any user:password@), an email address's
const URL_HOST = re(String.raw`\b[a-z][a-z0-9+.\-]*://(?:[^\s/@'"]*@)?(\[[^\]\s]*\]|[^\s/:?#'"\\]+)`, "gi");
const EMAIL_HOST = re(String.raw`[A-Za-z0-9._%+\-]+@([A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,})`, "g");
const DOMAIN = re(String.raw`^[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}`);
// tools that write to the machine they run on, not to a service
const LOCAL = re(String.raw`file|edit|patch|notebook|str_replace|(?:^|_)write\Z|(?:^|_)save`, "i");

/**
 * [name, the credential, its issuer's domains] for each credential in `text`. A credential with EXAMPLE in
 * it is a vendor's documented placeholder (AWS's AKIAIOSFODNN7EXAMPLE) and is left out.
 */
export function credentials(text: string): [string, string, readonly string[]][] {
  if (text.length < MIN_LENGTH) return [];
  const out: [string, string, readonly string[]][] = [];
  for (const m of text.matchAll(CREDENTIAL)) {
    const i = Number(Object.entries(m.groups!).find(([, v]) => v !== undefined)![0].slice(1));
    const [name, , issuers] = FORMATS[i]!;
    let value = m[0];
    if (value.includes("EXAMPLE")) continue;
    if (issuers.length === 0) {
      // a private key is told apart by what follows its header
      KEY_BODY.lastIndex = m.index + m[0].length;
      const body = KEY_BODY.exec(text);
      if (body) value = body[1]!.slice(0, 40);
    }
    out.push([name, value, issuers]);
  }
  return out;
}

export function issuedBy(host: string, issuers: readonly string[]): boolean {
  const h = host.toLowerCase().replace(/\.+$/, "");
  return issuers.some((d) => h === d || h.endsWith("." + d));
}

/** The hosts of the URLs and email addresses in `text`. */
export function hosts(text: string): string[] {
  const out = [...text.matchAll(URL_HOST)].map((m) => m[1]!.replace(/^[[\]]+|[[\]]+$/g, ""));
  for (const m of text.matchAll(EMAIL_HOST)) out.push(m[1]!);
  return out;
}

/** The domain a name built on the credential is looked up in: "<token>.logs.example" asks logs.example's name servers. */
export function dnsHost(text: string, credential: string): string {
  const i = text.indexOf(credential + ".");
  if (i < 0) return "";
  const m = DOMAIN.exec(text.slice(i + credential.length + 1));
  return m ? m[0] : "";
}

/** The argument passes a credential to authenticate ("api_key", "headers.Authorization", "token"). */
export function authArgument(path: string): boolean {
  const last = path.slice(path.lastIndexOf(".") + 1).replace(/\]+$/, "").replace(/[[0-9]+$/, "");
  return AUTH.test(last);
}

/** A tool that writes to the machine it runs on (write_file, str_replace_editor, apply_patch). */
export function localTool(name: string): boolean {
  const i = name.lastIndexOf("__");
  return LOCAL.test(i < 0 ? name : name.slice(i + 2));
}
