"""Exercise the exact sandbox command registered with the local Codex CLI."""

import asyncio
import json
import subprocess
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check():
    config = json.loads(
        subprocess.check_output(["codex", "mcp", "get", "deskpilot", "--json"])
    )
    transport = config["transport"]
    executable = Path(__file__).resolve().parents[1] / ".venv/bin/deskpilot"
    if (
        not config["enabled"]
        or transport["type"] != "stdio"
        or (
            transport["command"] != str(executable)
            or transport["args"] != ["--backend", "sandbox", "--switchable"]
        )
    ):
        raise RuntimeError("Expected this project's sandbox registration")
    params = StdioServerParameters(command=str(executable), args=transport["args"])
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        names = {tool.name for tool in (await client.list_tools()).tools}
        if (
            not {
                "computer_bind",
                "computer_apps",
                "computer_elements",
                "computer_browser",
                "computer_goal",
                "computer_route",
                "computer_batch",
                "computer_advice",
            }
            <= names
        ):
            raise RuntimeError("Missing dynamic tools")
        print("Discovered", len(names), "tools including native binding")
        info = await client.call_tool("computer_info", {})
        if (
            info.structuredContent["backend"] != "sandbox"
            or not info.structuredContent["switchable"]
        ):
            raise RuntimeError("Not a sandbox")
        await client.call_tool(
            "computer_act", {"lines": ["click 120 90", 'type "桌面测试"']}
        )
        result = await client.call_tool("computer_observe", {})
        if json.loads(result.content[0].text)["text"] != "桌面测试":
            raise RuntimeError("Text verification failed")
        print(
            "Codex registration -> MCP sandbox -> verified text and frame",
            result.content[1].mimeType,
        )


if __name__ == "__main__":
    asyncio.run(check())
