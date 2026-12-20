"""Exercise P5 against the disposable native fixture, not the active desktop."""

import asyncio
import base64
import io
import json
import subprocess
from pathlib import Path

from AppKit import NSWorkspace
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image


async def check(pid):
    params = StdioServerParameters(
        command=str(Path(".venv/bin/deskpilot").absolute()), args=["--backend","sandbox","--switchable"]
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(name, **kwargs):
            result = await client.call_tool("computer_" + name, kwargs)
            assert not result.isError, result.content
            return result

        front = lambda: (
            NSWorkspace.sharedWorkspace().frontmostApplication().processIdentifier()
        )
        before = front()
        assert (await call("info")).structuredContent["simulation"]
        assert (await call("bind", mode="native", pid=pid)).structuredContent[
            "pid"
        ] == pid
        await call("act", lines=['set #editor "你好，DeskPilot"'])
        frame = await call("observe")
        width, height = Image.open(
            io.BytesIO(base64.b64decode(frame.content[1].data))
        ).size
        await call(
            "act", lines=[f"click {width * 84 // 480} {height - width * 52 // 480}"]
        )
        result = await call("elements", query="已验证")
        assert any(json.loads(x.text)["id"] == "verify" for x in result.content)
        await call("act", lines=["click #editor", "press cmd+a", "scroll -80"])
        assert before == front()
        assert (await call("bind", mode="sandbox")).structuredContent["simulation"]
        print(
            "PASS P5 native binding, coordinate press, filtered verification, foreground, reset"
        )


if __name__ == "__main__":
    with subprocess.Popen([".venv/bin/DeskPilotFixture"]) as p:
        try:
            asyncio.run(check(p.pid))
        finally:
            p.terminate()
