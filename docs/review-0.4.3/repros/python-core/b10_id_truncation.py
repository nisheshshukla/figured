"""Docs: 'Not found: a digit run inside another identifier'. Any hyphen/dot/slash-delimited piece of a
longer identifier is found, so a truncated UUID or account number passes as an argument."""
import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "src"))
from figured.agents import RunMonitor, AgentPolicy, check_run

for v, exp in (("ACC-0045-7781", "allow"), ("ACC-0045", "block"), ("0045-7781", "block"), ("550e8400-e29b-41d4-a716", "block"),
               ("446655440000", "block"), ("e29b-41d4", "block")):
    m = RunMonitor(AgentPolicy.build(block_unsourced=["*"]))
    m.user("Close my account.")
    m.tool_result("get_account", {"account_id": "ACC-0045-7781", "payment_id": "550e8400-e29b-41d4-a716-446655440000"})
    print(f"id={v:26} actual={m.before_call('close', {'id': v}).action:6} expected={exp}")
