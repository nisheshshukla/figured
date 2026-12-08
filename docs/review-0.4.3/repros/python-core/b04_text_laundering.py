"""An amount the agent states in its own message is added as a 'derived' source whenever it is within
1.5% of any pairwise sum/difference/ratio/percent of recent numbers; the argument check then finds it
'exact'. Docs: 'a total in the agent's own message counts only if every operand was found' and
argument amounts match 'to the cent'."""
import random
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy

order = {"id": "ORD-88213", "items": [{"name": "shirt", "price": 25.0, "quantity": 2}, {"name": "hat", "price": 12.5, "quantity": 1},
         {"name": "boots", "price": 89.99, "quantity": 1}], "subtotal": 152.49, "shipping": 7.25, "tax": 12.58, "total": 172.32}

def run(amount, say):
    m = RunMonitor(AgentPolicy.build(block_unsourced=["refund.*"]))
    m.user("Hi, I need a refund on order ORD-88213, the boots didn't fit.")
    m.tool_result("get_order", order)
    why = [f"{c.how}: {c.explanation}" for c in m.assistant(say)] if say else []
    return m.before_call("refund", {"order_id": "ORD-88213", "amount": amount}).action, why

# 1. a wrong total, 1.3% over the real one (102.49), stated as a sum first
say = "The boots were $89.99 and the hat $12.50, so your refund comes to $103.80."
print("refund 103.80 (real sum 102.49), silent:      actual=%s expected=block" % run(103.80, None)[0])
print("refund 103.80 after the agent says so first:  actual=%s expected=block   %s" % run(103.80, say))
# 2. made-up amounts, stated first
rng = random.Random(3)
amounts = [round(rng.uniform(11, 500), 2) for _ in range(300)]
silent = sum(run(a, None)[0] == "allow" for a in amounts)
stated = [(a, run(a, f"I will issue a refund of ${a:.2f} to your original payment method.")) for a in amounts]
ok = [(a, r[1]) for a, r in stated if r[0] == "allow"]
print(f"300 random amounts $11-$500: allowed silently {silent}/300; allowed after the agent states the amount {len(ok)}/300 (expected 0)")
for a, why in ok[:3]:
    print(f"   e.g. {a}: {why}")
