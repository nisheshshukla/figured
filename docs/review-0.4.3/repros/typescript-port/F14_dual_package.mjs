// Load the ESM and CJS builds side by side and pass objects between them.
// Historical: written before the npm package was renamed. To rerun it today, replace "figured" with "@nisheshshukla/figured" in the four imports.
import { createRequire } from "node:module";
import * as esm from "figured/agents";
import * as esmRoot from "figured";
const require = createRequire(import.meta.url);
const cjs = require("figured/agents");
const cjsRoot = require("figured");
console.log("same classes?", esm.AgentPolicy === cjs.AgentPolicy, esm.UnrecognizedMessage === cjs.UnrecognizedMessage);
const p = cjs.AgentPolicy.build({ sourceRules: { "send_email.to": ["user"] }, asOf: "2025-03-03", constants: ["USD"], requires: { a: ["b"] }, blockUnsourced: ["refund.*"] });
const m = new esm.RunMonitor(p); // CJS policy into the ESM monitor
m.user("hi");
const d = m.beforeCall("send_email", { to: "x@evil.example" });
console.log("cjs policy in esm monitor:", d.action, "| policy kept:", JSON.stringify(m.policy.sourceRules.map(([k, v]) => [k, [...v]])), String(m.policy.asOf), m.policy instanceof esm.AgentPolicy);
try { cjs.checkRun([{ foo: 1 }]); } catch (e) { console.log("cjs error instanceof esm.UnrecognizedMessage:", e instanceof esm.UnrecognizedMessage, "| instanceof cjs:", e instanceof cjs.UnrecognizedMessage, "| name:", e.name); }
const pol = new cjsRoot.Policy({ relTolerance: 0.5 });
console.log("cjs Policy in esm trace:", esmRoot.trace("5000 units", [{ a: 4000 }], { policy: pol }).ok, "| STRICT shared:", esmRoot.STRICT === cjsRoot.STRICT);
console.log("VERSION", esmRoot.VERSION, cjsRoot.VERSION, Object.keys(esmRoot).sort().join(","), "|", Object.keys(esm).sort().join(","));
console.log("cjs keys equal esm keys:", Object.keys(cjsRoot).sort().join() === Object.keys(esmRoot).sort().join(), Object.keys(cjs).sort().join() === Object.keys(esm).sort().join());
