import json
import sys
import unittest
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class Stdio(unittest.IsolatedAsyncioTestCase):
    async def check_backend(self, backend):
        params = StdioServerParameters(
            command=str(Path(sys.executable).with_name("deskpilot")),
            args=["--backend", backend],
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            names = {tool.name for tool in (await client.list_tools()).tools}
            expected = {
                "computer_routine",
                "computer_workflow",
                "computer_voice",
                "computer_info",
                "computer_observe",
                "computer_act",
                "computer_stop",
            }
            if backend == "freefall":
                expected.update({"computer_run_task", "computer_task_status"})
            else:
                expected.add("computer_goal")
            self.assertEqual(names, expected)
            info = await client.call_tool("computer_info", {})
            self.assertEqual(info.structuredContent["backend"], backend)
            if backend == "freefall":
                return  # Never touch the user's live session in tests.
            import io, base64
            from PIL import Image

            region = await client.call_tool(
                "computer_observe", {"crop": [10, 10, 150, 75]}
            )
            self.assertEqual(
                Image.open(io.BytesIO(base64.b64decode(region.content[1].data))).size,
                (150, 75),
            )
            bad = await client.call_tool(
                "computer_act", {"lines": ["click 12 12\npress return"]}
            )
            self.assertTrue(bad.isError)
            act = await client.call_tool(
                "computer_act", {"lines": ["click 120 90", 'type "你好"']}
            )
            self.assertFalse(act.isError)
            frame = await client.call_tool("computer_observe", {})
            self.assertEqual(json.loads(frame.content[0].text)["text"], "你好")
            self.assertEqual(frame.content[1].mimeType, "image/jpeg")
            self.assertTrue(
                (await client.call_tool("computer_stop", {})).structuredContent[
                    "stopped"
                ]
            )

    async def test_sandbox_stdio(self):
        await self.check_backend("sandbox")

    async def test_freefall_stdio(self):
        await self.check_backend("freefall")
