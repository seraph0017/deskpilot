"""Optional named worker transport. Only locally configured stdio commands."""

import asyncio
import json
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def delegate(name, jobs, parallel, registry=None):
    from .pool import validate_jobs

    validate_jobs(jobs, parallel)
    if registry is None:
        registry = json.loads((Path.home() / ".deskpilot" / "workers.json").read_text())
    if name not in registry:
        raise ValueError("Unknown worker")
    argv = registry[name]
    if not isinstance(argv, list) or not argv or not Path(argv[0]).is_absolute():
        raise ValueError("Require fixed absolute worker executable")
    params = StdioServerParameters(command=argv[0], args=argv[1:])
    async with (
        asyncio.timeout(120),
        stdio_client(params) as streams,
        ClientSession(*streams) as c,
    ):
        await c.initialize()
        result = await c.call_tool(
            "computer_batch", {"jobs": jobs, "parallel": parallel}
        )
        if result.isError or not result.structuredContent:
            raise RuntimeError("Worker failed")
        rows = result.structuredContent["results"]
        if len(rows) != len(jobs):
            raise RuntimeError("Incomplete worker response")
        return {"worker": name, "results": rows}
