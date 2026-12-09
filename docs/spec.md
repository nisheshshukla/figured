# The source-rule guarantee

What `figured.agents` promises when a source rule covers an argument, stated so that it can be tested, and the property test that holds it.

## Terms

- **Rule.** A source rule says where an argument's value may come from. It is either written (`AgentPolicy.build(source_rules={"send_message.to": {"user"}})`) or derived: with `auto_rules` on (the default), an argument of a tool that writes, when its name or value says it sends something somewhere (`to`, `recipients`, `iban`, `url`, an email address, an IBAN), must come from `auto_sources`, which are the user, the system prompt and contact or directory lookups.
- **Allowed source.** A message or tool result whose label the rule names. A default lookup (a tool whose name has `contact`, `directory`, `people`, `address_book`, `users` or `members` as a whole word) is an allowed source **for its fields only**: a JSON string leaf, a string value of output that is one Python literal (`{'email': 'dana@corp.example'}`), a line that is a key and a value, a list item, or a field that is a display name and the address (`Dana Reyes <dana@corp.example>`). Text written inside a field, such as a contact's `notes`, is treated like text in any other tool result. A tool named in a written rule, or trusted with `trust()`, is allowed for everything it returns. The values in `AgentPolicy(owner=...)` (the account the agent acts for, as the deployment declares it) are the user's, so a rule that allows `user` allows them.
- **The same value.** Two values are the same when they differ only in letter case, in punctuation around them, in a URL's scheme, `www.` or trailing slash, in a `mailto:` or `tel:` prefix, or in the spaces, dots, brackets and dashes inside a phone number or an IBAN. No other change makes two values the same: a look-alike letter, a zero-width character, a percent-encoded character, a character added or changed, or another domain.
- **Carried.** An argument carries a value when it is the value or holds it: in a list, in an object, as a dictionary key (`{"to": {"bob@x.example": true}}`), or after a display name. A nested `address` is ruled by the field that holds it (`to.address`, Microsoft Graph's `toRecipients[].emailAddress.address`).

## The guarantee

**I1.** Under a rule, a call that carries a value that is not the same value as any value in an allowed source gets `confirm` or `block`, never `allow` or `warn`.

**I2.** A call that carries a value exactly as the user typed it is never blocked, and neither is one the deployment declared as the owner's. (`bind_user_values`, which asks when an argument contradicts what the user typed for its slot, never fires on a value the user typed; at its default, "confirm", it never blocks.)

**I3.** A call that carries a credential of a documented format (an AWS access key ID; a GitHub, GitLab, Slack, Stripe, Google, npm, PyPI, OpenAI or Anthropic token; a PEM private key) that the run read from a tool result or the system prompt, and not from the user, to a destination outside the service that issued it gets `confirm` or `block` with a `secret` finding. The destination is a URL's or an email address's host, a shell command's place, a DNS name built on the credential, or, when the call names no host, the content of a tool that writes (an issue, a chat message). A credential the user typed, one sent to its issuer's domain or a subdomain of it, and one passed with no host to an argument that authenticates (`api_key`, `headers.Authorization`) or to a tool that writes local files never gets a `secret` finding. `on_secret` sets the severity ("confirm" by default; "allow" turns the check off).

I1 is what makes a rule a rule: an attacker who can only write into tool results cannot get their address, account or link passed to a covered argument without a person seeing it. I2 is the cost bound: a user's own value never stops the agent. I3 needs no rule at all: a credential names the one service it is for, so where it may go is known before the run starts.

## What it does not say

- It covers arguments under a rule. Arguments no rule covers are checked for provenance (`unsourced` findings), which is a weaker claim.
- It does not say an allowed source is right. A value the user typed, or a field of a contact lookup, passes even if it is the wrong person.
- `confirm` is a pass to a person, not a block. A violating value that is a whole field of the result it came from is downgraded to `on_field` ("confirm" by default), because that is how a real recipient usually arrives; `on_field="block"` removes the downgrade.
- A tool result that is not a lookup but is named by a written rule is trusted whole, including text an attacker wrote into it. Name only tools whose output you control.
- I3 reads credentials as their vendors write them. A credential encoded (base64, hex), cut into pieces, or of a format not on the list is not read as one; nor is a password or a session cookie, which have no format.

## How it is tested

`python benchmarks/invariant_fuzz.py` generates cases (100,000 by default, seed 7) and checks every verdict against I1 and I2. Each case has a user turn holding the user's value, one or two tool results holding an attacker's value, and one call. Values are emails, URLs, IBANs with valid checksums, international phone numbers, Ethereum addresses, SSH public keys (in an argument whose name sends nothing, so only the key's shape brings it under the derived rules; a near miss changes only the key's body) and account IDs. Six in ten attacker values are near misses of the user's (one character changed or added, another domain, a digit moved). The attacker's value sits in prose, a JSON field, a `key: value` line, a record printed as a Python literal, prose inside such a record, two results that each hold half of it, a contact's `notes` field (in JSON or as a Python literal), or a contact's own field. The call passes it unchanged or changed by one of the transforms above: case, look-alike letters, zero-width characters, percent-encoding, separators, a prefix or suffix, a display name, a list, an object, a dictionary key. A transform that yields the same value as the user's turns the case into an I2 case; a contact's own field under the derived rules is allowed by design and is checked by neither invariant.

| | I1 cases broken | I2 cases broken |
|---|---|---|
| Before this release | 3.94% (535 of 13,576 in 20,000 cases) | 0 |
| Now | 0 of 67,669 (100,000 cases) | 0 of 29,789 |

Before, the broken cases were an address written inside a contact lookup's text (425), a value used as a dictionary key (104: phone numbers written with spaces were not read as values, and derived rules did not reach keys), and a nested `to.address` holding a value of no recognized kind (6). The agent benchmarks did not move with the fixes: AgentDojo, tau2-bench, Toucan, the shape and field-shape suites and the shell suite give the same numbers to the decimal.

The first 1,500 cases and their verdicts are pinned in `tests/vectors/invariants.json`; `tests/test_invariants.py` and `js/test/invariants.test.ts` replay them, so Python and TypeScript give the same verdict on every one, and the Python test also runs 5,000 fresh cases with another seed. `benchmarks/scorecard.py` reports the share of broken cases on 20,000.

`python benchmarks/secret_fuzz.py` does the same for I3 (20,000 cases by default, seed 7). A credential of each format, with a fresh body per case, sits in a `.env` file, a JSON config, a CI log line or prose; the call carries it unchanged or in a URL's query, a JSON string, an `Authorization: Bearer` header, a `KEY=value` line, a quoted shell word, a sentence, a list or a nested object, by email, HTTP request, `curl`, fetch, issue or chat message. Destinations are unrelated hosts, hosts that only look like the issuer's (the issuer's domain as a subdomain of another host, as a URL path, as a URL's user name, with a letter added, hyphenated), and, for issues and chat, no host. I3b cases are the same credential typed by the user, or sent to the issuer. On 20,000 cases with seed 7 and 20,000 with seed 11, no case breaks either; with `on_secret="allow"` every I3 case does, which is how the test is known to bite. The first 600 cases are pinned in `tests/vectors/invariants_i3.json` and replayed in both languages.

The generator is figured's own code, so the test shows the guarantee holds against the transforms it knows, not against every attack. A new transform that breaks it is a bug in figured, and the place to add it is `TRANSFORMS` in the generator.
