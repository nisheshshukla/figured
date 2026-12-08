"""A dash before a price ('Blue Shirt - $25.00') is read as a minus sign, so the positive amount is
'not in context'."""
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

for result in ("Order ORD-88213\n1 x Blue Shirt - $25.00\n1 x Red Hat - $12.50",
               {"id": "ORD-88213", "lines": ["1 x Blue Shirt - $25.00", "1 x Red Hat - $12.50"], "summary": "Total - $37.50"}):
    for amount in (25.0, 12.5, 37.5):
        m = RunMonitor()
        m.user("Refund the blue shirt from order ORD-88213.")
        m.tool_result("get_order", result)
        dec = m.before_call("refund", {"order_id": "ORD-88213", "amount": amount})
        print(f"{type(result).__name__:4} result, refund {amount:5}: actual={dec.action:5} expected=allow  {dec.reason()}")
