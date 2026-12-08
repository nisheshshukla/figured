import sys, json
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor
m = RunMonitor()
m.user("Book the trip for me.")
m.tool_result("get_quote", '{"price": 120.5, "quantity": 3.0, "passengers": 2}')
d = m.before_call("pay", '{"amount": 361.5, "tip": 161.0}')
print(d.action, "|", d.reason())
print(json.dumps([c.to_dict() for c in d.checks]))
