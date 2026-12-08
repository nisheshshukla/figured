"""docs/agents.md: 'a transcript is never reported clean because nothing in it was read'. A recognized
message whose tool call sits in a block or field the adapter does not know is reported clean."""
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

pol = AgentPolicy.build(block_unsourced=["refund.*"])
u = {"role": "user", "content": "Refund my last order."}
bad = {"order_id": "ORD-FAKE99", "amount": 9999}
cases = {
    "Anthropic tool_use (control)": [u, {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "refund", "input": bad}]}],
    "Anthropic mcp_tool_use": [u, {"role": "assistant", "content": [{"type": "mcp_tool_use", "id": "t1", "name": "refund", "server_name": "shop", "input": bad}]}],
    "Anthropic server_tool_use": [u, {"role": "assistant", "content": [{"type": "server_tool_use", "id": "t1", "name": "refund", "input": bad}]}],
    "OpenAI custom tool call": [u, {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "custom", "custom": {"name": "refund", "input": '{"order_id":"ORD-FAKE99","amount":9999}'}}]}],
    "LangChain additional_kwargs.tool_calls": [{"type": "human", "content": "Refund my last order."}, {"type": "ai", "content": "", "additional_kwargs": {
        "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "refund", "arguments": '{"order_id":"ORD-FAKE99","amount":9999}'}}]}}],
}
for label, msgs in cases.items():
    r = check_run(msgs, pol)
    print(f"{label:40} actual: ok={r.ok!s:5} values checked={len(r.checks)}   expected: ok=False (2 unsourced) or UnrecognizedMessage")
