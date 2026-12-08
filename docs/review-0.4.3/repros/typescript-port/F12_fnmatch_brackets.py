# The path notation for nested arrays ("items[].options[]") used as a policy pattern.
import sys, fnmatch; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy
m = RunMonitor(AgentPolicy.build(ignore=["create_order.items[].options[]"]))
d = m.before_call("create_order", {"items": [{"options": ["gift-wrap-2024"]}]})
print("PY", d.action, "|", d.reason())
for name, pat in [("a]b", "a[]]b"), ("a-b", "a[z-a]b"), ("a]", "a[]-a]")]: print("PY fnmatchcase", (name, pat), fnmatch.fnmatchcase(name, pat))
