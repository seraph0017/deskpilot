import unittest
from unittest.mock import Mock, patch
from deskpilot.native import Native


def row(model, checked):
    return dict(
        Role="AXRow",
        Children=[
            dict(Role="AXStaticText", Value=model),
            dict(Role="AXCheckBox", Title="蓝色", Enabled=True, Value=checked),
            dict(Role="AXButton", Title="删除", Enabled=True),
        ],
    )


class Cart(unittest.TestCase):
    def setUp(self):
        self.app = Native.__new__(Native)
        self.app.app = Mock()
        self.app.app.isTerminated.return_value = False
        self.app.session = "test"
        self.app.generation = 0
        self.rows = [row("74046", 1), row("74047", 0)]
        self.app.root = {"Windows": [{"Role": "AXWindow", "Children": self.rows}]}
        attr = patch("deskpilot.native.attr", lambda node, key: node.get(key))
        attr.start()
        self.addCleanup(attr.stop)

    def test_row(self):
        a = self.app
        _, item = a.locate({"anchor": "74046", "title": "蓝色", "role": "AXCheckBox"})
        self.assertIs(item["selected"], True)
        self.assertEqual(len(a.related(item["parent"], "children")), 3)
        self.rows.reverse()
        node, _ = a.locate({"anchor": "74046", "title": "删除"})
        self.assertIs(node, self.rows[1]["Children"][2])
        self.rows.pop()
        with self.assertRaises(ValueError):
            a.locate({"anchor": "74046", "title": "删除"})

    def test_ambiguous(self):
        with self.assertRaises(ValueError):
            self.app.locate({"title": "删除"})
        self.rows[0]["Children"].pop()
        with self.assertRaises(ValueError):
            self.app.locate({"anchor": "74046", "title": "删除"})


class Resume(unittest.IsolatedAsyncioTestCase):
    async def test_checkpoint(self):
        import tempfile
        from pathlib import Path
        from deskpilot.backends import Sandbox
        from deskpilot.flows import Runner
        from deskpilot.routines import Routines

        with tempfile.TemporaryDirectory() as tmp:
            backend = Sandbox()

            def new():
                return Routines(Runner(backend), Path(tmp))

            r = new()
            await r.manage("start")
            r.record([{"line": "click 120 90"}, {"line": 'type "a"'}, {"expect": "ab"}])
            await r.manage("finish", "fixture")
            with self.assertRaises(TimeoutError):
                await r.manage("run", "fixture")
            self.assertEqual((await new().manage("inspect", "fixture"))["next"], 2)
            backend.text += "b"
            self.assertEqual(
                (await new().manage("resume", "fixture"))["status"], "completed"
            )
            self.assertEqual(backend.text, "ab")
            await r.manage("save", "unknown", [{"line": "invalid"}])
            with self.assertRaises(ValueError):
                await r.manage("run", "unknown")
            with self.assertRaises(RuntimeError):
                await new().manage("resume", "unknown")
