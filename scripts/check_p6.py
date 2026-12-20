"""Two same-name controls in a disposable Chrome profile; all queries use MCP."""

import asyncio
import subprocess
import tempfile
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check(pid):
    params = StdioServerParameters(
        command=str(Path(".venv/bin/deskpilot").absolute()), args=["--switchable"]
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as c:
        await c.initialize()

        async def call(name, **args):
            result = await c.call_tool("computer_" + name, args)
            assert not result.isError, result.content
            return result.structuredContent

        await call("bind", mode="native", pid=pid)
        ctx = await call("context")
        assert len(ctx["tabs"]) == 2, ctx
        await call("context", window=0)
        for title in ["OtherProbe", "CartProbe"]:
            await call("context", tab=title)
            await asyncio.sleep(0.4)
            ctx = await call("context")
            assert any(t["title"] == title and t["selected"] for t in ctx["tabs"]), ctx
        print("PASS two tabs", flush=True)

        spec = dict(anchor="74046", title="Blue", role="AXCheckBox")
        found = await call("find", **spec)
        assert found["selected"] is False, found
        assert any(
            i["role"] == "AXRow"
            for i in (await call("tree", id=found["id"], relation="ancestors"))["items"]
        )
        await call(
            "workflow", steps=[{"click": spec}, {"check": dict(spec, selected=True)}]
        )
        assert (await call("find", **dict(spec, anchor="74047")))["selected"] is False
        print("PASS row selection")
        await call("bind", mode="sandbox")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        page = Path(d) / "cart.html"
        page.write_text(
            "<title>CartProbe</title><table role='grid'>"
            + "".join(
                f'<tr><td>{sku}</td><td><input type="checkbox" aria-label="Blue"></td></tr>'
                for sku in ("74046", "74047")
            )
            + "</table>"
        )
        other = Path(d) / "other.html"
        other.write_text("<title>OtherProbe</title>test")
        p = subprocess.Popen(
            [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "--user-data-dir=" + d + "/profile",
                "--force-renderer-accessibility",
                "--no-first-run",
                "--no-default-browser-check",
                page.as_uri(),
                other.as_uri(),
            ],
            stderr=subprocess.DEVNULL,
        )
        try:
            import time

            time.sleep(2)
            asyncio.run(check(p.pid))
        finally:
            p.terminate()
            p.wait(timeout=10)
