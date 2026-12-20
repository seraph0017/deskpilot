import asyncio
import base64
import json
import subprocess
from pathlib import Path

from AppKit import NSWorkspace
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check(pid):
    params = StdioServerParameters(
        command=str(Path(".venv/bin/deskpilot").absolute()),
        args=["--backend", "native", "--pid", str(pid)],
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        front = NSWorkspace.sharedWorkspace().frontmostApplication().processIdentifier()
        assert front != pid
        controls = await client.call_tool("computer_elements", {})
        assert "editor" in str(controls.content)
        args = {
            "delay": 0.2,
            "steps": [
                {"line": 'set #editor "你好，DeskPilot"'},
                {"line": "click #verify"},
                {"title": {"id": "verify", "equals": "已验证"}},
            ],
        }
        result = await client.call_tool("computer_workflow", args)
        assert not result.isError, result.content
        assert result.structuredContent["steps"] == 3
        assert (
            NSWorkspace.sharedWorkspace().frontmostApplication().processIdentifier()
            == front
        )
        frame = await client.call_tool("computer_observe", {})
        assert json.loads(frame.content[0].text)["pid"] == pid
        Path(".venv/fixture.jpg").write_bytes(base64.b64decode(frame.content[1].data))
        print(
            "PASS native MCP delayed workflow, background AX, verification, foreground unchanged, JPEG"
        )


if __name__ == "__main__":
    with subprocess.Popen([".venv/bin/DeskPilotFixture"]) as p:
        try:
            asyncio.run(check(p.pid))
        finally:
            p.terminate()
