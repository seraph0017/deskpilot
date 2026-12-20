import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from deskpilot.backends import Freefall, Sandbox


class Platform(unittest.IsolatedAsyncioTestCase):
    async def test_sandbox(self):
        backend = Sandbox()
        frame = await backend.call("observe")
        self.assertEqual(frame["mode"], "sandbox")
        await backend.call("act", lines=['click 120 90', 'type "你好"'])
        after = await backend.call("observe")
        self.assertGreater(after["seq"], frame["seq"])
        self.assertEqual(after["text"], "你好")
        with self.assertRaises(ValueError):
            await backend.call("act", lines=['type "x"', 'open "Notes"'])
        self.assertEqual((await backend.call("observe"))["text"], "你好")

    async def test_socket(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            path = Path(tmp) / "control.sock"
            backend = Freefall(path)
            with self.assertRaises(ConnectionError):
                await backend.call("observe")

            async def handle(reader, writer):
                req = json.loads(await reader.readline())
                reply = {"offline": True} if req["op"] == "observe" else {"value": req}
                writer.write(json.dumps(reply).encode() + b"\n")
                await writer.drain()
                writer.close()

            async with await asyncio.start_unix_server(handle, path):
                with self.assertRaises(ConnectionError):
                    await backend.call("observe")
                self.assertEqual(await backend.call("task_status", id=123),
                                 {"op": "task_status", "id": 123})
