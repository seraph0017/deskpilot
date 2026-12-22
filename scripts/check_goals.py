"""Loopback-only acceptance via stdio. No signed-in profile or real orders."""

import asyncio
import os
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HTML = """<!doctype html><meta charset=utf-8><title>Draft</title>
<table><tr><td>74046</td><td><span hidden>旧价</span>蓝色</td><td><input value="1"></td></tr>
<tr><td>74047</td><td>绿色</td><td><input value="1"></td></tr></table>
<output>未提交</output>""".encode()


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


async def check(url, home):
    port = os.getenv("DESKPILOT_SHADOW_PORT")
    params = StdioServerParameters(
        command=str(Path(".venv/bin/deskpilot").absolute()),
        args=["--switchable"],
        env={"HOME": home, "DESKPILOT_SHADOW_PORT": port or ""},
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as c:
        await c.initialize()

        async def call(tool, **kw):
            result = await c.call_tool("computer_" + tool, kw)
            assert not result.isError, result.content
            return result.structuredContent

        jobs = [{"url": url, "query": {"action": "read", "css": "td:nth-child(2)"}}] * 2
        batch = await call("batch", jobs=jobs, shadow=bool(port))
        for r in batch["results"]:
            assert r["data"]["texts"] == ["蓝色", "绿色"], r
            if port:
                print("shadow", r["shadow"])
        from deskpilot.worker import delegate

        remote = await delegate(
            "fixture", jobs, 2, {"fixture": [params.command, "--backend", "browser"]}
        )
        assert all(r["data"]["count"] == 2 for r in remote["results"])
        print("PASS independent worker")
        await call("bind", mode="browser", profile="goaltest")
        await call("browser", action="goto", url=url)
        data = await call(
            "browser",
            action="extract",
            css="tr",
            fields={"sku": "td:first-child", "spec": "td:nth-child(2)"},
            expected_count=2,
        )
        assert data["items"][0] == {"sku": "74046", "spec": "蓝色"}, data
        empty = await call(
            "workflow", steps=[{"web": {"action": "read", "css": ".missing"}}]
        )
        assert empty["verification"] == "incomplete", empty

        def node(key, web, deps, proof=None):
            return {
                "id": key,
                "step": {"web": web},
                "after": deps,
                **({"proves": proof} if proof else {}),
            }

        specs = [
            node(
                "fill",
                {"action": "fill", "css": "tr:first-child input", "value": "2"},
                [],
            ),
            node(
                "read1",
                {"action": "verify_value", "css": "tr:first-child input", "value": "2"},
                ["fill"],
                "qty",
            ),
            node(
                "read2",
                {"action": "verify_value", "css": "tr:last-child input", "value": "1"},
                ["fill"],
                "neighbor",
            ),
            node(
                "check",
                {"action": "verify", "css": "output", "value": "未提交"},
                ["fill"],
                "draft",
            ),
        ]
        run = await call(
            "goal",
            action="submit",
            nodes=specs,
            requirements=["qty", "neighbor", "draft"],
            resource="fixture",
        )
        done = await call("goal", action="run", run_id=run["id"])
        assert done["status"] == "verified", done
        events = await call("goal", action="evidence", run_id=run["id"])
        assert sum(e["kind"] == "asserted" for e in events["events"]) == 3
        print(
            "PASS two isolated reads, draft, neighbor, no-submit indicator, SQLite evidence"
        )


async def main():
    with tempfile.TemporaryDirectory() as home:
        async with await asyncio.start_server(serve, "127.0.0.1", 0) as server:
            await check(
                "http://127.0.0.1:" + str(server.sockets[0].getsockname()[1]), home
            )


if __name__ == "__main__":
    asyncio.run(main())
