# Audit log format

`figured.agents.AuditLog` (Python) and `AuditLog` from `@nisheshshukla/figured` (TypeScript) write one JSON object per decision, one per line. Adapters write one for every checked call when given `audit=`; the MCP proxy does with `--audit PATH`. Files are opened for append and created with mode 0600. In TypeScript, `new AuditLog(sink)` takes a callback or anything with `write()` and runs anywhere; a file path goes through `openAuditLog(path, options)` from `@nisheshshukla/figured/node`. Redaction uses a pure-JS SHA-256, so it works in browsers and edge runtimes and hashes exactly as Python does.

```json
{"figured": 1, "ts": "2026-12-08T10:00:00.000Z", "run": "5f0c...", "conversation": "a91e...", "seq": 3,
 "tool": "send_email", "call_id": "toolu_01", "decision": "confirm", "action": "confirm", "enforced": true,
 "checks": [{"step": 5, "where": "send_email.to", "value": "billing@vendor.example", "kind": "email",
             "status": "violation", "source": "tool:read_inbox@4", "how": "exact"}],
 "findings": [{"type": "source_rule", "severity": "confirm", "step": 5, "where": "send_email.to",
               "message": "send_email.to=billing@vendor.example came from tool:read_inbox, but must come from system, user, or a contact or directory lookup; it is a whole field there, not prose, so confirm it"}]}
```

| Key | Meaning |
|---|---|
| `figured` | format version, 1 |
| `ts` | UTC time with milliseconds |
| `run` | the log's id: given to `AuditLog(run=...)`, or random per log |
| `conversation` | the Guard that decided, one per conversation in the adapters; `null` for `record` called by hand |
| `seq` | 1, 2, 3... per log |
| `tool`, `call_id` | the call |
| `decision` | what figured concluded: `allow`, `warn`, `confirm`, `block` |
| `action` | what happened to the call: `allow`, `confirm` (the model was told to ask), `block`; after a yes or a `confirm=` callback it is `allow` |
| `enforced` | false in shadow mode, where every call runs |
| `checks` | every value checked: where it sat in the arguments, its kind, `sourced` / `unsourced` / `violation`, the source it was found in (`user@1`, `tool:read_inbox@4`, `user:confirmed@9` after a yes), and how it matched (`exact`, `derived:total`, ...) with an explanation |
| `findings` | what the decision rests on, with severity and a message for a person |

With `redact=True`, every checked value is replaced by `sha256:` and the first 16 hex digits of the SHA-256 of its text, in `checks` and inside `messages`. Other values a message lists (the other order IDs of the same shape, emails, URLs, runs of five or more digits) are hashed too. The same value always hashes the same way, so a log can still show that one recipient was asked about three times without holding the address.

Adding a key is not a format change; renaming or removing one is, and bumps `figured`.
