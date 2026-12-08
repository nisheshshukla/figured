"""Two smaller latency/claim checks. (1) 'Indexing is capped at 1 MB per source' holds for numbers and
dates, not for the token index: an ID past the first 1 MB is found, an amount beside it is not.
(2) A number lookup scans every occurrence of that value: repeated values in tool results make each
before_call tens of milliseconds (docs: 45 to 76 microseconds at 400 KB to 2 MB)."""
import json, time
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor

m = RunMonitor()
m.user("Refund my last order.")
m.tool_result("export_orders", "x" * 1_000_100 + ' {"order_id": "ORD-88213", "total": 49.99}')
dec = m.before_call("refund", {"order_id": "ORD-88213", "amount": 49.99})
print("value past 1 MB:", [(c.value, c.status) for c in dec.checks], " expected: both sourced, or both unsourced")

m = RunMonitor()
m.user("Refund order ORD-1.")
for i in range(5):
    m.tool_result("list_prices", json.dumps({"lines": [{"quantity": k} for k in range(2, 13)], "prices": [50.0] * 150_000}))
for amount in (50.0, 600.0):
    t = time.perf_counter()
    action = m.before_call("refund", {"amount": amount}).action
    print(f"5 results x 150,000 repeats of one price (4.5 MB): before_call(amount={amount}) {action} in {1000 * (time.perf_counter() - t):.0f} ms   expected < 1 ms")
