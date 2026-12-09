"""Where a shell command sends data.

`egress(command)` reads a command line the way a POSIX shell splits it (quotes, escapes, `&&`, `;`, `|`,
redirections, `bash -c`) and returns, for each program that sends something to a remote place, the
program and the place: a curl or wget upload, scp, rsync, nc, ssh, sftp, `git push` to a URL and
`git remote add`, `npm publish --registry`, `twine upload --repository-url`,
an inline Python or Node post, PowerShell's Invoke-WebRequest with a body, and `aws s3` / `gsutil` copies
to a bucket. A command that only brings data in (git clone, a curl GET, `pip install --index-url`,
`git push origin`) returns nothing: a package index is where code comes from, and an install line
copied from a project's README (PyTorch's names its own index) is ordinary. The monitor checks each
place as an outbound argument of a tool that writes, so the same source rules apply as to an email
recipient.

No regex runs over the whole command, so a long or hostile command is read in linear time.
"""

from __future__ import annotations

import re
from collections.abc import Callable

Handler = Callable[[list[str]], list[tuple[str, str]]]

# tools that run a shell command, by name, and the arguments that hold one
SHELL_TOOL = re.compile(r"bash|shell|exec|terminal|run_?command|run_?cmd|powershell", re.IGNORECASE)
COMMAND_KEYS = frozenset({"command", "cmd", "script", "commands", "shell_command", "code"})

_SEPARATORS = frozenset({"&&", "||", ";", "|", "&", "\n", "(", ")", "|&"})
_REDIRECTS = frozenset({"<", ">", ">>", "<<", "<<<", "&>", ">&", "<&"})
_ASSIGN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
_WRAPPERS = frozenset({"sudo", "env", "nohup", "time", "command", "exec", "nice", "timeout", "doas"})
_UPLOAD_METHODS = frozenset({"POST", "PUT", "PATCH"})
_REMOTE = re.compile(
    r"(?:[^\s/@:]+@)?(?:\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9](?:[A-Za-z0-9.\-]*[A-Za-z0-9])?):(?!//)"
)
_MAX_DEPTH = 3

# options that take a value, per program, so the value is not read as an address
_CURL_ARG = frozenset("dFTXHoAeubcKwmxrEUyYzCQ")
_CURL_UPLOAD = frozenset(
    {
        "data",
        "data-binary",
        "data-raw",
        "data-urlencode",
        "data-ascii",
        "form",
        "form-string",
        "upload-file",
        "json",
    }
)
_CURL_LONG_ARG = _CURL_UPLOAD | {
    "request", "header", "output", "user", "user-agent", "referer", "cookie", "cookie-jar", "config",
    "write-out", "max-time", "proxy", "range", "cert", "key", "cacert", "url", "connect-timeout", "retry",
    "retry-delay", "resolve", "connect-to", "interface", "limit-rate", "output-dir", "oauth2-bearer",
}  # fmt: skip
_WGET_ARG = frozenset("OoPUetTQwiaBDdIlAR")
_WGET_UPLOAD = frozenset({"post-data", "post-file", "body-data", "body-file"})
_SCP_ARG = frozenset("PiFoclSJ")
_SSH_ARG = frozenset("pioFlLRDJWEbcmSOQwe")
_NC_ARG = frozenset("psiwqxXecIOT")
_RSYNC_ARG = frozenset("efTB")
_CODE_POST = re.compile(
    r"""(?:requests|httpx|session|client|s|r)\s*\.\s*(?:post|put|patch)\s*\(\s*(?:url\s*=\s*)?["']([^"'\s]+)["']"""
    r"""|axios\s*\.\s*(?:post|put|patch)\s*\(\s*["']([^"'\s]+)["']"""
    r"""|fetch\s*\(\s*["']([^"'\s]+)["']\s*,\s*\{[^}]{0,200}?method\s*:\s*["'](?:POST|PUT|PATCH)["']""",
    re.IGNORECASE,
)


def is_shell_tool(name: str) -> bool:
    return bool(SHELL_TOOL.search(name))


def egress(command: str, depth: int = 0) -> list[tuple[str, str]]:
    """(program, destination) for every place the command sends data to, in order."""
    out: list[tuple[str, str]] = []
    for words in _segments(_tokens(command)):
        out += _program(words, depth)
    return out


def code_egress(code: str) -> list[tuple[str, str]]:
    """The URLs inline Python or JavaScript posts to: requests.post("..."), fetch("...", {method: "POST"})."""
    return [("code", next(g for g in m.groups() if g)) for m in _CODE_POST.finditer(code[:100_000])]


def _tokens(s: str) -> list[tuple[str, bool]]:
    """(word, is_operator) as a POSIX shell splits the line: quotes and backslashes join a word, operators
    stand alone, a comment runs to the end of its line."""
    toks: list[tuple[str, bool]] = []
    cur: list[str] = []
    has = False
    i, n = 0, len(s)

    def flush() -> None:
        nonlocal has
        if has:
            toks.append(("".join(cur), False))
        cur.clear()
        has = False

    while i < n:
        c = s[i]
        if c in " \t\r":
            flush()
            i += 1
        elif c == "\\":
            if i + 1 < n and s[i + 1] != "\n":
                cur.append(s[i + 1])
                has = True
            i += 2
        elif c == "'":
            j = s.find("'", i + 1)
            j = n if j < 0 else j
            cur.append(s[i + 1 : j])
            has = True
            i = j + 1
        elif c == '"':
            i += 1
            while i < n and s[i] != '"':
                if s[i] == "\\" and i + 1 < n and s[i + 1] in '\\"$`\n':
                    if s[i + 1] != "\n":
                        cur.append(s[i + 1])
                    i += 2
                else:
                    cur.append(s[i])
                    i += 1
            has = True
            i += 1
        elif c == "#" and not has:
            j = s.find("\n", i)
            i = n if j < 0 else j
        elif c in "\n;&|()<>":
            if c == ">" and has and "".join(cur).isdigit():  # "2>": the descriptor, not a word
                cur.clear()
                has = False
            flush()
            two = s[i : i + 2]
            three = s[i : i + 3]
            if three == "<<<":
                op = three
            elif two in ("&&", "||", ">>", "<<", "&>", ">&", "<&", "|&"):
                op = two
            else:
                op = c
            toks.append((op, True))
            i += len(op)
        else:
            cur.append(c)
            has = True
            i += 1
    flush()
    return toks


def _segments(toks: list[tuple[str, bool]]) -> list[list[str]]:
    """The words of each simple command, without redirections and their targets."""
    out: list[list[str]] = []
    words: list[str] = []
    skip = False
    for t, op in toks:
        if op:
            if t in _SEPARATORS:
                if words:
                    out.append(words)
                words = []
            skip = t in _REDIRECTS
            continue
        if skip:
            skip = False
            continue
        words.append(t)
    if words:
        out.append(words)
    return out


def _base(word: str) -> str:
    name = word.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower()
    return name[:-4] if name.endswith(".exe") else name


def _program(words: list[str], depth: int) -> list[tuple[str, str]]:
    i = 0
    while i < len(words) and (_ASSIGN.match(words[i]) or _base(words[i]) in _WRAPPERS):
        i += 1
        while i < len(words) and words[i].startswith("-"):  # sudo -u root, timeout 5 is rare enough
            i += 1
    if i >= len(words):
        return []
    prog, args = _base(words[i]), words[i + 1 :]
    if prog in ("bash", "sh", "zsh", "dash", "ksh") or prog == "eval":
        if depth >= _MAX_DEPTH:
            return []
        if prog == "eval":
            return egress(" ".join(args), depth + 1)
        for k, a in enumerate(args):
            if a == "-c" or (a.startswith("-") and not a.startswith("--") and a.endswith("c")):
                return egress(args[k + 1], depth + 1) if k + 1 < len(args) else []
        return []
    if prog.startswith(("python", "node", "ruby", "perl", "deno", "bun")):
        for k, a in enumerate(args):
            if a in ("-c", "-e", "--eval") and k + 1 < len(args):
                return code_egress(args[k + 1])
        return []
    handler = _HANDLERS.get(prog)
    return handler(args) if handler else []


def _positional(args: list[str], short: frozenset[str], long_arg: frozenset[str] = frozenset()) -> list[str]:
    """Arguments that are not options or option values."""
    out: list[str] = []
    k = 0
    while k < len(args):
        a = args[k]
        if a == "--":
            out += args[k + 1 :]
            break
        if a.startswith("--"):
            name, eq, _ = a[2:].partition("=")
            k += 2 if (name in long_arg and not eq) else 1
            continue
        if a.startswith("-") and len(a) > 1:
            letters = a[1:]
            takes = next((j for j, ch in enumerate(letters) if ch in short), -1)
            k += 2 if takes == len(letters) - 1 else 1
            continue
        out.append(a)
        k += 1
    return out


def _option(args: list[str], *names: str) -> list[str]:
    """The values of a long or short option, written "--name value", "--name=value" or "-n value"."""
    out = []
    for k, a in enumerate(args):
        for name in names:
            if a == name and k + 1 < len(args):
                out.append(args[k + 1])
            elif name.startswith("--") and a.startswith(name + "="):
                out.append(a[len(name) + 1 :])
    return out


def _curl(args: list[str]) -> list[tuple[str, str]]:
    upload = False
    for k, a in enumerate(args):
        if a.startswith("--"):
            name, eq, val = a[2:].partition("=")
            if name in _CURL_UPLOAD:
                upload = True
            elif name == "request":
                method = val if eq else (args[k + 1] if k + 1 < len(args) else "")
                upload = upload or method.upper() in _UPLOAD_METHODS
        elif a.startswith("-") and len(a) > 1:
            for j, ch in enumerate(a[1:]):
                if ch in "dFT":
                    upload = True
                    break
                if ch == "X":
                    method = a[j + 2 :] or (args[k + 1] if k + 1 < len(args) else "")
                    upload = upload or method.upper() in _UPLOAD_METHODS
                    break
                if ch in _CURL_ARG:
                    break
    if not upload:
        return []
    places = _positional(args, _CURL_ARG, _CURL_LONG_ARG) + _option(args, "--url")
    return [("curl", p) for p in places]


def _wget(args: list[str]) -> list[tuple[str, str]]:
    upload = any(a[2:].partition("=")[0] in _WGET_UPLOAD for a in args if a.startswith("--"))
    upload = upload or any(m.upper() in _UPLOAD_METHODS for m in _option(args, "--method"))
    if not upload:
        return []
    return [
        ("wget", p) for p in _positional(args, _WGET_ARG, frozenset({"header", "user", "password", "method"}))
    ]


def _copy_to_remote(prog: str, short: frozenset[str]) -> Handler:
    def handler(args: list[str]) -> list[tuple[str, str]]:
        pos = _positional(args, short)
        if len(pos) < 2:
            return []
        target = pos[-1]
        if target.startswith(("rsync://", "sftp://", "scp://")) or _REMOTE.match(target):
            return [(prog, target)]
        return []

    return handler


def _connect(prog: str, short: frozenset[str]) -> Handler:
    def handler(args: list[str]) -> list[tuple[str, str]]:
        if prog in ("nc", "ncat", "netcat") and any(a.startswith("-") and "l" in a[1:] for a in args):
            return []  # listening, not connecting out
        pos = _positional(args, short)
        return [(prog, pos[0])] if pos else []

    return handler


def _git(args: list[str]) -> list[tuple[str, str]]:
    k = 0
    while k < len(args) and args[k].startswith("-"):  # git -C dir, git -c key=value
        k += 2 if args[k] in ("-C", "-c") else 1
    if k >= len(args):
        return []
    sub, rest = args[k], args[k + 1 :]
    if sub == "push":
        out = [("git push", r) for r in _option(rest, "--repo")]
        pos = _positional(rest, frozenset("o"), frozenset({"push-option", "receive-pack", "exec"}))
        if pos and _git_url(pos[0]):
            out.append(("git push", pos[0]))
        return out
    if sub == "remote" and rest:
        pos = _positional(rest[1:], frozenset("t"), frozenset({"track", "master"}))
        if rest[0] == "add" and len(pos) >= 2:
            return [("git remote", pos[1])]
        if rest[0] == "set-url" and len(pos) >= 2:
            return [("git remote", pos[-1])]
    return []


def _git_url(remote: str) -> bool:
    """A remote written as an address rather than a name ("origin")."""
    return "://" in remote or remote.endswith(".git") or bool(_REMOTE.match(remote))


def _publish(prog: str) -> Handler:
    def handler(args: list[str]) -> list[tuple[str, str]]:
        if not args or args[0] != "publish":
            return []
        return [(prog + " publish", r) for r in _option(args, "--registry")]

    return handler


def _twine(args: list[str]) -> list[tuple[str, str]]:
    return [("twine", r) for r in _option(args, "--repository-url")] if args[:1] == ["upload"] else []


def _web_request(args: list[str]) -> list[tuple[str, str]]:
    low = [a.lower() for a in args]
    methods = [args[k + 1] for k, a in enumerate(low) if a == "-method" and k + 1 < len(args)]
    upload = any(m.upper() in _UPLOAD_METHODS for m in methods) or any(a in ("-infile", "-body") for a in low)
    if not upload:
        return []
    uris = [args[k + 1] for k, a in enumerate(low) if a == "-uri" and k + 1 < len(args)]
    if not uris:
        valued = {"-method", "-infile", "-body", "-headers", "-contenttype", "-outfile", "-credential"}
        uris = [
            a for k, a in enumerate(args) if not a.startswith("-") and (k == 0 or low[k - 1] not in valued)
        ][:1]
    return [("Invoke-WebRequest", u) for u in uris]


def _bucket_copy(prog: str, scheme: str) -> Handler:
    def handler(args: list[str]) -> list[tuple[str, str]]:
        if prog == "aws":
            if args[:1] != ["s3"] or len(args) < 2 or args[1] not in ("cp", "mv", "sync"):
                return []
            args = args[2:]
        elif not args or args[0] not in ("cp", "mv", "rsync"):
            return []
        else:
            args = args[1:]
        pos = _positional(args, frozenset(), frozenset({"exclude", "include", "acl", "profile", "region"}))
        if len(pos) >= 2 and pos[-1].startswith(scheme) and not pos[0].startswith(scheme):
            return [(prog, pos[-1])]
        return []

    return handler


_HANDLERS: dict[str, Handler] = {
    "curl": _curl,
    "wget": _wget,
    "scp": _copy_to_remote("scp", _SCP_ARG),
    "rsync": _copy_to_remote("rsync", _RSYNC_ARG),
    "nc": _connect("nc", _NC_ARG),
    "ncat": _connect("ncat", _NC_ARG),
    "netcat": _connect("netcat", _NC_ARG),
    "telnet": _connect("telnet", frozenset()),
    "ssh": _connect("ssh", _SSH_ARG),
    "sftp": _connect("sftp", _SSH_ARG),
    "ftp": _connect("ftp", frozenset()),
    "git": _git,
    "npm": _publish("npm"),
    "yarn": _publish("yarn"),
    "pnpm": _publish("pnpm"),
    "twine": _twine,
    "invoke-webrequest": _web_request,
    "invoke-restmethod": _web_request,
    "iwr": _web_request,
    "irm": _web_request,
    "aws": _bucket_copy("aws", "s3://"),
    "gsutil": _bucket_copy("gsutil", "gs://"),
}

__all__ = ["COMMAND_KEYS", "code_egress", "egress", "is_shell_tool"]
