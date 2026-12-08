"""Integer arguments above 2**53 under a key that is not ID-named are compared as floats, so a
snowflake ID with its last digits transposed is 'exact'. js/DEVIATIONS.md says Python keeps the exact integer."""
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

for v, exp in ((1234567890123456789, "allow"), (1234567890123456798, "block"), (1234567890123456700, "block")):
    m = RunMonitor(AgentPolicy.build(block_unsourced=["*"]))
    m.user("Post the update to the general channel.")
    m.tool_result("list_channels", {"channels": [{"channel": 1234567890123456789, "name": "general"}]})
    dec = m.before_call("post_message", {"channel": v, "text": "update"})
    print(f"channel={v} actual={dec.action:6} expected={exp}  {[c.how for c in dec.checks]}")
