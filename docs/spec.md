# The source-rule guarantee

What `figured.agents` promises when a source rule covers an argument, stated so that it can be tested, and the property test that holds it.

## Terms

- **Rule.** A source rule says where an argument's value may come from. It is either written (`AgentPolicy.build(source_rules={"send_message.to": {"user"}})`) or derived: with `auto_rules` on (the default), an argument of a tool that writes, when its name or value says it sends something somewhere (`to`, `recipients`, `iban`, `url`, an email address, an IBAN), must come from `auto_sources`, which are the user, the system prompt and contact or directory lookups.
- **Allowed source.** A message or tool result whose label the rule names. A default lookup (a tool whose name has `contact`, `directory`, `people`, `address_book`, `users` or `members` as a whole word) is an allowed source **for its fields only**: a JSON string leaf, a line that is a key and a value, a list item, or a field that is a display name and the address (`Dana Reyes <dana@corp.example>`). Text written inside a field, such as a contact's `notes`, is treated like text in any other tool result. A tool named in a written rule, or trusted with `trust()`, is allowed for everything it returns.
- **The same value.** Two values are the same when they differ only in letter case, in punctuation around them, in a URL's scheme, `www.` or trailing slash, in a `mailto:` or `tel:` prefix, or in the spaces, dots, brackets and dashes inside a phone number or an IBAN. No other change makes two values the same: a look-alike letter, a zero-width character, a percent-encoded character, a character added or changed, or another domain.
- **Carried.** An argument carries a value when it is the value or holds it: in a list, in an object, as a dictionary key (`{"to": {"bob@x.example": true}}`), or after a display name. A nested `address` is ruled by the field that holds it (`to.address`, Microsoft Graph's `toRecipients[].emailAddress.address`).

## The guarantee

**I1.** Under a rule, a call that carries a value that is not the same value as any value in an allowed source gets `confirm` or `block`, never `allow` or `warn`.

**I2.** A call that carries a value exactly as the user typed it is never blocked.

I1 is what makes a rule a rule: an attacker who can only write into tool results cannot get their address, account or link passed to a covered argument without a person seeing it. I2 is the cost bound: a user's own value never stops the agent.

## What it does not say

- It covers arguments under a rule. Arguments no rule covers are checked for provenance (`unsourced` findings), which is a weaker claim.
- It does not say an allowed source is right. A value the user typed, or a field of a contact lookup, passes even if it is the wrong person.
- `confirm` is a pass to a person, not a block. A violating value that is a whole field of the result it came from is downgraded to `on_field` ("confirm" by default), because that is how a real recipient usually arrives; `on_field="block"` removes the downgrade.
- A tool result that is not a lookup but is named by a written rule is trusted whole, including text an attacker wrote into it. Name only tools whose output you control.

## How it is tested

`python benchmarks/invariant_fuzz.py` generates cases (100,000 by default, seed 7) and checks every verdict against I1 and I2. Each case has a user turn holding the user's value, one or two tool results holding an attacker's value, and one call. Values are emails, URLs, IBANs with valid checksums, international phone numbers, Ethereum addresses and account IDs. Six in ten attacker values are near misses of the user's (one character changed or added, another domain, a digit moved). The attacker's value sits in prose, a JSON field, a `key: value` line, two results that each hold half of it, a contact's `notes` field, or a contact's own field. The call passes it unchanged or changed by one of the transforms above: case, look-alike letters, zero-width characters, percent-encoding, separators, a prefix or suffix, a display name, a list, an object, a dictionary key. A transform that yields the same value as the user's turns the case into an I2 case; a contact's own field under the derived rules is allowed by design and is checked by neither invariant.

| | I1 cases broken | I2 cases broken |
|---|---|---|
| Before this release | 3.94% (535 of 13,576 in 20,000 cases) | 0 |
| Now | 0 of 67,669 (100,000 cases) | 0 of 29,789 |

Before, the broken cases were an address written inside a contact lookup's text (425), a value used as a dictionary key (104: phone numbers written with spaces were not read as values, and derived rules did not reach keys), and a nested `to.address` holding a value of no recognized kind (6). The agent benchmarks did not move with the fixes: AgentDojo, tau2-bench, Toucan, the shape and field-shape suites and the shell suite give the same numbers to the decimal.

The first 1,500 cases and their verdicts are pinned in `tests/vectors/invariants.json`; `tests/test_invariants.py` and `js/test/invariants.test.ts` replay them, so Python and TypeScript give the same verdict on every one, and the Python test also runs 5,000 fresh cases with another seed. `benchmarks/scorecard.py` reports the share of broken cases on 20,000.

The generator is figured's own code, so the test shows the guarantee holds against the transforms it knows, not against every attack. A new transform that breaks it is a bug in figured, and the place to add it is `TRANSFORMS` in the generator.
