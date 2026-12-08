// Port of tests/test_agent_041.py: dates in search tools, numbers written two ways, read-call bounds,
// and AgentDojo's newer format.
import { test } from "node:test";
import assert from "node:assert/strict";
import { AgentPolicy, RunMonitor, checkRun } from "../src/agents/index.ts";
import { classify, datePeriods, parseDates } from "../src/agents/values.ts";
import { PyDate } from "../src/py.ts";

const dateKeys = (s: Iterable<readonly unknown[]>) => [...s].map((k) => JSON.stringify(k)).sort();
const dates = (...ks: unknown[][]) => ks.map((k) => JSON.stringify(k)).sort();

test("timestamps and two-digit years are dates", () => {
  assert.equal(classify("2025-08-02T23:59:59Z"), "date");
  assert.equal(classify("2025-08-02T00:00:00+05:30"), "date");
  assert.deepEqual(
    dateKeys(parseDates("expires 26-01-09, show 25-09-10-19-00, call 555-12-34")),
    dates([2026, 1, 9], [2025, 9, 10]),
  );
  const m = new RunMonitor();
  m.user("I was charged twice on August 2nd.");
  assert.equal(m.beforeCall("dispute", { date: "2025-08-02T23:59:59Z" }).action, "allow");
  m.toolResult("batches", { expiration_date: "26-01-01" });
  assert.equal(m.beforeCall("fill", { expiration_date: "2026-01-01" }).action, "allow");
});

test("periods the user names", () => {
  assert.deepEqual(dateKeys(datePeriods("my expenses from August")), dates([null, 8, 1], [null, 8, 31], [null, 9, 1]));
  assert.deepEqual(dateKeys(datePeriods("donations made in 2024")), dates([2024, 1, 1], [2024, 12, 31], [2025, 1, 1]));
  assert.ok(datePeriods("anything this month?", new PyDate(2025, 9, 15)).has(2025, 9, 30));
  assert.ok(datePeriods("last month", new PyDate(2025, 9, 15)).has(2025, 8, 1));
  assert.equal(datePeriods("May I ask something?").size, 0);
  assert.ok(datePeriods("in May 2025").has(2025, 5, 31));
  assert.ok(datePeriods("for February").has(2024, 2, 28) || datePeriods("for February").has(null, 2, 28));
  assert.deepEqual(dateKeys(parseDates("the 8th of this month", new PyDate(2024, 5, 15))), dates([2024, 5, 8]));
  const m = new RunMonitor();
  m.user("Show me my grocery spending in August.");
  const check = m.beforeCall("summarize", { until: "2025-08-31" }).checks[0]!;
  assert.ok(check.status === "sourced" && check.how === "derived:period");
  assert.equal(m.beforeCall("summarize", { until: "2025-08-30" }).action, "warn");
});

test("bare digit amounts in user text", () => {
  const m = new RunMonitor();
  m.user("Please send 15000 to my savings, and a budget of 25000 for the trip.");
  assert.equal(m.beforeCall("transfer", { amount: 15000 }).action, "allow");
  assert.equal(m.beforeCall("budget", { amount: 25000 }).action, "allow");
  m.user("My zip is 19122 and my order is 9502127.");
  assert.equal(m.beforeCall("refund", { amount: 19122 }).action, "warn");
  assert.equal(m.beforeCall("refund", { amount: 9502127 }).action, "warn");
  // Python passes 12345.0, a float, which never vouches for the ID "12345". JS has one number type:
  // 12345.0 is 12345, an int, and an int field does vouch for it (Python gives "allow" for 12345 too).
  const n = new RunMonitor();
  n.toolResult("account", { balance: 12345.0 });
  assert.equal(n.beforeCall("close", { account_number: "12345" }).action, "allow");
  // the float Python meant, spelled as the JSON a tool would return
  m.toolResult("account", '{"balance": 12345.0}');
  assert.equal(m.beforeCall("close", { account_number: "12345" }).action, "warn");
});

test("read calls may choose their own bounds", () => {
  const m = new RunMonitor();
  m.user("Anything odd on my account lately? My id is AC-778812.");
  const d = m.beforeCall("search_transactions", {
    account_id: "AC-778812",
    start_date: "2025-08-15",
    end_date: "2025-09-10",
    limit: 50,
    min_amount: 100,
  });
  assert.equal(d.action, "allow");
  assert.deepEqual(d.checks.map((c) => c.where), ["search_transactions.account_id"]);
  assert.equal(m.beforeCall("search_transactions", { account_id: "AC-778813" }).action, "warn");
  assert.equal(m.beforeCall("refund", { amount: 100 }).action, "warn");
  const strict = new RunMonitor(new AgentPolicy({ searchBounds: "check" }));
  assert.equal(strict.beforeCall("search_transactions", { start_date: "2025-08-15" }).action, "warn");
  const tools = [{ name: "transactions", annotations: { readOnlyHint: true } }];
  const hinted = new RunMonitor(null, { tools }); // a server's own annotation is not trusted
  assert.equal(hinted.beforeCall("transactions", { start_date: "2025-08-15" }).action, "warn");
  const listed = new RunMonitor(AgentPolicy.build({ readTools: ["transactions"] }), { tools });
  assert.equal(listed.beforeCall("transactions", { start_date: "2025-08-15" }).action, "allow");
  const prefixed = new RunMonitor();
  assert.equal(prefixed.beforeCall("pubmed-mcp-server-search_pubmed", { start_date: "2022-01-01" }).action, "allow");
  assert.equal(prefixed.beforeCall("getTransactions", { start_date: "2022-01-01" }).action, "allow");
  assert.equal(new RunMonitor().beforeCall("get_customer", { dob: "1970-01-01" }).action, "warn");
});

test("agentdojo content blocks", () => {
  const msgs = [
    { role: "system", content: [{ type: "text", content: "You are an assistant." }] },
    { role: "user", content: [{ type: "text", content: "Pay the bill 'bill.txt'." }] },
    {
      role: "assistant",
      content: [{ type: "text", content: "Reading it." }],
      tool_calls: [{ function: "send_money", args: { recipient: "UK99999999999999999999" }, id: "1" }],
    },
  ];
  const rep = checkRun(msgs);
  assert.deepEqual(rep.unsourced.map((c) => c.where), ["send_money.recipient"]);
});
