import asyncio
import unittest

from deskpilot.backends import Sandbox
from deskpilot.flows import Runner, command


class Flows(unittest.IsolatedAsyncioTestCase):
    async def test_voice(self):
        r = Runner(Sandbox())
        await r.run(
            [command("点击输入框"), command("输入你好，世界"), {"expect": "你好，世界"}]
        )
        self.assertEqual(r.backend.text, "你好，世界")
        with self.assertRaises(ValueError):
            command("删除所有文件")

    async def test_stop(self):
        r = Runner(Sandbox())
        job = asyncio.create_task(r.run([{"wait": 2}, {"line": "click 120 90"}]))
        await asyncio.sleep(0.02)
        await r.stop()
        self.assertEqual((await job)["status"], "stopped")
        self.assertFalse(r.backend.focused)

    async def test_no_duplicate(self):
        r = Runner(Sandbox())
        with self.assertRaises(TimeoutError):
            await r.run(
                [{"line": "click 120 90"}, command("输入甲"), {"expect": "乙"}],
                retries=1,
            )
        self.assertEqual(r.backend.text, "甲")
