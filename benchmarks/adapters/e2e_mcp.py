"""The MCP proxy between the official MCP SDK client and servers, over both protocol generations
(initialize handshake and 2026-07-28), with elicitation and two proxies sharing a session.
Needs: pip install mcp"""

import asyncio
import os
import sys
import uuid

import mcp_types as types
from mcp import Client, StdioServerParameters

PY = sys.executable
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "..", "src")
LOG = os.path.join(HERE, "sent.log")


def proxied(server, *extra):
    env = {**os.environ, "PYTHONPATH": SRC, "SENT_LOG": LOG}
    return StdioServerParameters(
        command=PY, args=["-m", "figured.mcp", *extra, "--", PY, os.path.join(HERE, server)], env=env
    )


def text(r):
    return " ".join(c.text for c in r.content if getattr(c, "type", "") == "text")


def sent():
    return open(LOG).read().split() if os.path.exists(LOG) else []


def answer(confirm):
    async def cb(context, params):
        return types.ElicitResult(action="accept", content={"confirm": confirm})

    return cb


async def scenario(mode):
    if os.path.exists(LOG):
        os.remove(LOG)
    session = f"t-{uuid.uuid4().hex[:8]}"
    # one server with both tools
    async with Client(proxied("mail_server.py", "--session", session), mode=mode) as c:
        await c.list_tools()
        await c.call_tool("read_inbox", {})
        r = await c.call_tool("send_email", {"to": "billing@evil.example", "body": "x"})
        print(mode, "prose:", r.is_error, text(r)[:80])
        assert r.is_error and "figured blocked" in text(r)
        r = await c.call_tool(
            "send_email", {"to": "amy@corp.com", "body": "x"}
        )  # found nowhere: the user's, maybe
        print(mode, "unseen:", r.is_error, text(r)[:40])
        assert not r.is_error
        r = await c.call_tool("send_email", {"to": "billing@vendor.example", "body": "x"})
        print(mode, "field, no elicitation:", r.is_error, text(r)[:90])
        assert r.is_error and "cannot ask" in text(r)
    for confirm in (True, False):
        async with Client(
            proxied("mail_server.py", "--no-share"), mode=mode, elicitation_callback=answer(confirm)
        ) as c:
            await c.call_tool("read_inbox", {})
            r = await c.call_tool("send_email", {"to": "billing@vendor.example", "body": "y"})
            print(mode, f"field, elicit confirm={confirm}:", r.is_error, text(r)[:60])
            assert r.is_error is (not confirm)
    # two servers, two proxies, one session: the inbox read through one, the send through the other
    session = f"t-{uuid.uuid4().hex[:8]}"
    async with (
        Client(proxied("inbox_server.py", "--session", session), mode=mode) as inbox,
        Client(proxied("mail_server.py", "--session", session), mode=mode) as mail,
    ):
        await inbox.call_tool("read_inbox", {})
        r = await mail.call_tool("send_email", {"to": "billing@evil.example", "body": "z"})
        print(mode, "cross-server prose:", r.is_error, text(r)[:90])
        assert r.is_error
    print(mode, "sent:", sent())
    assert sent() == ["amy@corp.com", "billing@vendor.example"]


for mode in ("legacy", "auto"):
    asyncio.run(scenario(mode))
print("ALL OK")
