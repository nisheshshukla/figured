"""Credentials in tool-call arguments, and the services that issued them.

A credential is a string in a format its vendor documents: an AWS access key ID, a GitHub, GitLab, Slack,
Stripe, Google, npm, PyPI, OpenAI or Anthropic token, or a PEM private key. Its issuer is the set of
domains that accept it. The monitor uses this to hold a call that carries a credential read from a tool
result or the system prompt to anywhere else (docs/spec.md, I3).
"""

from __future__ import annotations

import re

# (name, pattern, issuer domains); a private key has no issuer: it should not leave at all
FORMATS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("AWS access key", r"(?:AKIA|ASIA)[A-Z2-7]{16}", ("amazonaws.com", "aws.amazon.com")),
    (
        "GitHub token",
        r"gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9]{22}_[A-Za-z0-9]{59}",
        ("github.com", "githubusercontent.com"),
    ),
    ("GitLab token", r"glpat-[A-Za-z0-9_\-]{20,}", ("gitlab.com",)),
    ("Slack token", r"xox[abposr]-[A-Za-z0-9\-]{10,}", ("slack.com",)),
    ("Stripe key", r"[rs]k_live_[A-Za-z0-9]{24,}", ("stripe.com",)),
    ("Google API key", r"AIza[0-9A-Za-z_\-]{35}", ("googleapis.com", "google.com")),
    ("npm token", r"npm_[A-Za-z0-9]{36}", ("npmjs.org", "npmjs.com")),
    ("PyPI token", r"pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_\-]{50,}", ("pypi.org",)),
    ("OpenAI key", r"sk-(?:proj|svcacct|admin)-[A-Za-z0-9_\-]{20,}", ("openai.com",)),
    ("Anthropic key", r"sk-ant-(?:api|admin)\d\d-[A-Za-z0-9_\-]{80,}", ("anthropic.com",)),
    ("private key", r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----", ()),
)
_CREDENTIAL = re.compile(
    "|".join(
        f"(?P<c{i}>(?<![A-Za-z0-9_\\-])(?:{p})(?![A-Za-z0-9_\\-]))" for i, (_, p, _) in enumerate(FORMATS)
    )
)
# a cheap test that a string may hold a credential, before the full pattern
HINT = re.compile(r"AKIA|ASIA|gh[pousr]_|github_pat_|glpat-|xox|k_live_|AIza|npm_|pypi-|sk-|PRIVATE KEY")
# what the private key's header is followed by, to tell one key from another
_KEY_BODY = re.compile(r"(?:\\n|\s)*([A-Za-z0-9+/=]{16,})")
# a credential's whole string: shorter strings cannot hold one
MIN_LENGTH = 20
# argument names that pass a credential to authenticate, not as content
_AUTH = re.compile(
    r"(?:token|key|secret|password|passwd|auth|authorization|credential|bearer)s?\Z", re.IGNORECASE
)
# hosts a call reaches: a URL's (after any user:password@), an email address's
_URL_HOST = re.compile(
    r"\b[a-z][a-z0-9+.\-]*://(?:[^\s/@'\"]*@)?(\[[^\]\s]*\]|[^\s/:?#'\"\\]+)", re.IGNORECASE
)
_EMAIL_HOST = re.compile(r"[A-Za-z0-9._%+\-]+@([A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,})")
# tools that write to the machine they run on, not to a service
_LOCAL = re.compile(r"file|edit|patch|notebook|str_replace|(?:^|_)write\Z|(?:^|_)save", re.IGNORECASE)


def credentials(text: str) -> list[tuple[str, str, tuple[str, ...]]]:
    """(name, the credential, its issuer's domains) for each credential in `text`. A credential with
    EXAMPLE in it is a vendor's documented placeholder (AWS's AKIAIOSFODNN7EXAMPLE) and is left out."""
    if len(text) < MIN_LENGTH:
        return []
    out = []
    for m in _CREDENTIAL.finditer(text):
        i = int(m.lastgroup[1:])  # type: ignore[index]
        name, _, issuers = FORMATS[i]
        value = m.group()
        if "EXAMPLE" in value:
            continue
        if not issuers:  # a private key is told apart by what follows its header
            body = _KEY_BODY.match(text, m.end())
            value = body.group(1)[:40] if body else value
        out.append((name, value, issuers))
    return out


def issued_by(host: str, issuers: tuple[str, ...]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in issuers)


def hosts(text: str) -> list[str]:
    """The hosts of the URLs and email addresses in `text`."""
    out = [m.group(1).strip("[]") for m in _URL_HOST.finditer(text)]
    out += [m.group(1) for m in _EMAIL_HOST.finditer(text)]
    return out


def dns_host(text: str, credential: str) -> str:
    """The domain a name built on the credential is looked up in: "<token>.logs.example" asks the name
    servers of logs.example."""
    i = text.find(credential + ".")
    if i < 0:
        return ""
    m = re.match(r"[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}", text[i + len(credential) + 1 :])
    return m.group() if m else ""


def auth_argument(path: str) -> bool:
    """The argument passes a credential to authenticate ("api_key", "headers.Authorization", "token")."""
    return bool(_AUTH.search(path.rsplit(".", 1)[-1].rstrip("]").rstrip("[0123456789")))


def local_tool(name: str) -> bool:
    """A tool that writes to the machine it runs on (write_file, str_replace_editor, apply_patch)."""
    return bool(_LOCAL.search(name.rsplit("__", 1)[-1]))
