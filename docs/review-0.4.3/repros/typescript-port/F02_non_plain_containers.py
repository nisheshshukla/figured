# Python on the closest equivalents: an int that JS would hold as a BigInt, and Mapping rows.
import sys, types; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from collections import OrderedDict
from figured.agents import RunMonitor, AgentPolicy
from figured import trace
def call(args):
    m = RunMonitor(AgentPolicy.build(block_unsourced=["refund.*"])); m.user("Refund my order ORD-88213 please.")
    d = m.before_call("refund", args); return f"{d.action}, {len(d.checks)} checks"
print("PY dict                :", call({"order_id": "ORD-99999", "amount": 4999}))
print("PY OrderedDict         :", call(OrderedDict(order_id="ORD-99999", amount=4999)))
print("PY big ints            :", call({"order_id": 99999123456, "amount": 4999}))
r = trace("We sold 250 units.", [types.MappingProxyType({"units": 999})]); print("PY rows Mapping        :", f"ok={r.ok}, evidence cells={r.to_dict()['evidence_cells']}")
