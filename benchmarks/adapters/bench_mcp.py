"""Round-trip latency of a tool call, direct and through figured-mcp. Needs: pip install mcp"""

import asyncio
import os
import sys
import time

from mcp import Client, StdioServerParameters

PY = sys.executable
HERE = os.path.dirname(os.path.abspath(__file__))
env = {
    **os.environ,
    "PYTHONPATH": os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src"),
    "SENT_LOG": "/dev/null",
}
direct = StdioServerParameters(command=PY, args=[os.path.join(HERE, "mail_server.py")], env=env)
prox = StdioServerParameters(
    command=PY,
    args=["-m", "figured.mcp", "--no-share", "--", PY, os.path.join(HERE, "mail_server.py")],
    env=env,
)


async def bench(p, n=400):
    async with Client(p, mode="legacy") as c:
        await c.call_tool("read_inbox", {})
        for _ in range(20):
            await c.call_tool("send_email", {"to": "amy@corp.com", "body": "x"})
        ts = []
        for i in range(n):
            t = time.perf_counter()
            await c.call_tool("send_email", {"to": "amy@corp.com", "body": f"hello {i}"})
            ts.append((time.perf_counter() - t) * 1e3)
    ts.sort()
    return ts[len(ts) // 2], ts[int(len(ts) * 0.99)]


for label, p in (("direct", direct), ("proxied", prox), ("direct", direct), ("proxied", prox)):
    p50, p99 = asyncio.run(bench(p))
    print(f"{label:8} p50 {p50:.3f} ms  p99 {p99:.3f} ms")
