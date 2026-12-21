"""End-to-end test through real stdio MCP, Chrome and a loopback-only site."""

import asyncio
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HTML = """<!doctype html><meta charset=utf-8><title>Probe</title>
<label>搜索<input type="search"></label>
<button onclick="localStorage.setItem('fixture','saved');show()">保存</button>
<div id="state"></div>
<table><tr id="first"><td>74046</td><td><input type="checkbox" aria-label="Blue"></td></tr>
<tr><td>74047</td><td><input type="checkbox" aria-label="Blue"></td></tr></table>
<script>function show(){document.querySelector('#state').innerText=localStorage.getItem('fixture')||'empty'}show()</script>
""".encode()


async def serve(reader, writer):
    try:
        if await reader.readline():
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nConnection: close\r\nContent-Length: "
                + str(len(HTML)).encode()
                + b"\r\n\r\n"
                + HTML
            )
            await writer.drain()
    finally:
        writer.close()


async def check(url, home, first):
    params = StdioServerParameters(
        command=str(Path(".venv/bin/deskpilot").absolute()),
        args=["--backend", "sandbox", "--switchable"],
        env={"HOME": home},
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(tool="browser", **kw):
            result = await client.call_tool("computer_" + tool, kw)
            assert not result.isError, result.content
            return result.structuredContent

        headed = first and "--headed" in sys.argv
        info = await call("bind", mode="browser", profile="probe", headed=headed)
        assert info["headed"] is headed
        await call(action="goto", url=url)
        await call(action="verify", css="#state", value="empty" if first else "saved")
        if first:
            bad = await client.call_tool(
                "computer_browser", {"action": "click", "label": "Blue"}
            )
            assert bad.isError
            steps = [
                {"action": "fill", "label": "搜索", "value": "中文测试"},
                {
                    "action": "check",
                    "within": "#first",
                    "label": "Blue",
                    "checked": True,
                },
                {
                    "action": "verify_checked",
                    "within": "#first",
                    "label": "Blue",
                    "checked": True,
                },
                {
                    "action": "verify_checked",
                    "within": "tr:last-child",
                    "label": "Blue",
                    "checked": False,
                },
                {"action": "click", "role": "button", "name": "保存"},
                {"action": "verify", "css": "#state", "value": "saved"},
            ]
            result = await call("workflow", steps=[{"web": s} for s in steps])
            assert result["steps"] == len(steps)
            assert (await call(action="read", css="tr"))["count"] == 2
            assert "74046" in (await call(action="snapshot"))["snapshot"]
            image = await client.call_tool(
                "computer_observe", {"crop": [0, 0, 100, 100]}
            )
            assert image.content[1].mimeType == "image/jpeg"
            await call(action="new", url=url)
            assert len((await call(action="tabs"))["tabs"]) == 2
            await call(action="switch", index=0)
            await call(action="close")
        else:
            await call("bind", mode="browser", profile="separate")
            await call(action="goto", url=url)
            await call(action="verify", css="#state", value="empty")
            assert (await call("bind", mode="sandbox"))["simulation"]


async def main():
    with tempfile.TemporaryDirectory() as root:
        async with await asyncio.start_server(serve, "127.0.0.1", 0) as server:
            url = "http://127.0.0.1:" + str(server.sockets[0].getsockname()[1])
            await check(url, root, True)
            await check(url, root, False)
            print(
                "PASS headless MCP, DOM workflow, tabs, screenshot, cross-process persistence, profile isolation, sandbox reset"
            )


if __name__ == "__main__":
    asyncio.run(main())
