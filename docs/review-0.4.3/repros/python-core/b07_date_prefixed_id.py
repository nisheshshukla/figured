"""A string that starts with a date and has up to 9 more characters is classified as a date; only the
calendar day is looked up. A made-up invoice ID or a made-up time of day passes."""
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

def run(tool, key, value):
    m = RunMonitor(AgentPolicy.build(block_unsourced=["*"]))
    m.user("Pay my invoice from May 20 and book the 2pm slot on 2025-08-02.")
    m.tool_result("list_invoices", {"invoices": [{"invoice_id": "2024-05-20-00417", "date": "2024-05-20", "amount": 120.0}]})
    m.tool_result("get_slots", {"slots": ["2025-08-02T14:00:00", "2025-08-02T15:00:00"]})
    dec = m.before_call(tool, {key: value})
    return dec.action, [(c.kind, c.how) for c in dec.checks]
for v, exp in (("2024-05-20-00417", "allow"), ("2024-05-20-00999", "block"), ("2024-05-20_run7", "block")):
    print(f"pay_invoice invoice_id={v:18} actual={run('pay_invoice', 'invoice_id', v)} expected={exp}")
for v, exp in (("2025-08-02T14:00:00", "allow"), ("2025-08-02T03:17:00", "block")):
    print(f"book_slot start={v} actual={run('book_slot', 'start', v)} expected={exp}")
m = RunMonitor(AgentPolicy.build(block_unsourced=["*"]))
m.user("Change the booking for passenger Kumar 12 bags, and Ivanov 21 too.")
print("date 2025-03-12 from 'Kumar 12':", m.before_call("change_date", {"date": "2025-03-12"}).action, "expected=block;",
      "2025-11-21 from 'Ivanov 21':", m.before_call("change_date", {"date": "2025-11-21"}).action, "expected=block")
