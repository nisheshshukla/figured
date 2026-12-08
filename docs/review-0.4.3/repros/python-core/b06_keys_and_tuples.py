"""Only dict values and list items are walked. A made-up ID used as a dict key, or held in a tuple or
set, is never looked at."""
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

for args in ({"order_id": "ORD-88231", "amount": 49.99}, {"refunds": {"ORD-88231": 49.99}}, {"order_ids": ("ORD-88231",)}, {"order_ids": {"ORD-88231"}}):
    m = RunMonitor(AgentPolicy.build(block_unsourced=["refund.*"]))
    m.user("Refund order ORD-88213 please")
    m.tool_result("get_order", {"id": "ORD-88213", "total": 49.99})
    dec = m.before_call("refund", args)
    print(f"args={str(args):48} actual={dec.action:6} expected=block  checks={[c.value for c in dec.checks]}")
