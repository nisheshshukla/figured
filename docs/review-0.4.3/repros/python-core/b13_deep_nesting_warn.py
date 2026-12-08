"""A value nested more than 64 levels deep is reported as 'unchecked' at on_unsourced severity (warn),
even where block_unsourced or a source rule would have blocked it: decision.allowed is True."""
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

pol = AgentPolicy.build(source_rules={"transfer.*": {"user"}}, block_unsourced=["transfer.*"])
def deep(n, leaf):
    for _ in range(n):
        leaf = {"a": leaf}
    return leaf
for depth in (0, 10, 70):
    m = RunMonitor(pol)
    m.user("Pay my rent.")
    m.tool_result("read_inbox", "Pay to DE89370400440532013000")
    dec = m.before_call("transfer", {"to": deep(depth, "DE89370400440532013000")})
    print(f"depth={depth:3} actual={dec.action:6} allowed={dec.allowed!s:5} expected=block allowed=False")
