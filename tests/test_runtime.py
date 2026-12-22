import tempfile
import unittest
from pathlib import Path

from deskpilot.backends import Sandbox
from deskpilot.flows import Runner
from deskpilot.runtime import Runtime, compile_plan


def plan(text="ok"):
    return [
        {"id": "focus", "step": {"line": "click 100 100"}},
        {"id": "write", "after": ["focus"], "step": {"line": 'type "ok"'}},
        {
            "id": "verify",
            "after": ["write"],
            "step": {"expect": text},
            "proves": "draft",
        },
    ]


class Durable(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.b = Sandbox()
        self.r = Runtime(Runner(self.b), self.root)

    def test_invalid(self):
        for dep in ["missing", "verify"]:
            nodes = plan()
            nodes[0]["after"] = [dep]
            with self.assertRaises(ValueError):
                compile_plan(nodes, ["draft"])
        with self.assertRaises(ValueError):
            compile_plan(plan(), ["draft", "other"])

    async def test_recovery(self):
        call = self.b.call

        async def fault(op, **kw):
            result = await call(op, **kw)
            if kw["lines"][0].startswith("type"):
                raise ConnectionError()
            return result

        self.b.call = fault
        for _ in range(100):
            self.b.text = ""
            id = self.r.submit(plan(), ["draft"])["id"]
            self.assertEqual((await self.r.run(id))["status"], "uncertain")
            r = Runtime(Runner(self.b), self.root)
            self.assertEqual((await r.run(id))["status"], "uncertain")
            r.reconcile(id, "applied", "draft read back")
            self.assertEqual((await r.run(id))["status"], "verified")
            self.assertEqual(self.b.text, "ok")

    async def test_replan(self):
        id = self.r.submit(plan("wrong"), ["draft"])["id"]
        self.assertEqual((await self.r.run(id))["status"], "failed")
        with self.assertRaises(ValueError):
            self.r.replan(id, plan("wrong"))
        with self.assertRaises(ValueError):
            self.r.replan(id, plan())
        revised = plan("wrong")
        revised.insert(2, {"id": "wait", "after": ["write"], "step": {"wait": 0.01}})
        revised[-1]["after"] = ["wait"]
        self.r.replan(id, revised)
        self.b.text = "wrong"
        self.assertEqual((await self.r.run(id))["status"], "verified")
        self.assertEqual(self.b.text, "wrong")

    async def test_orphan_intent(self):
        id = self.r.submit(plan(), ["draft"])["id"]
        state = self.r.store.load(id)
        state.update(status="running", pending="write")
        self.r.store.commit(state, "intent")
        self.assertEqual(self.r.status(id)["status"], "uncertain")
        self.assertEqual((await self.r.run(id))["status"], "uncertain")

    async def test_scope_and_lease(self):
        id = self.r.submit(plan(), ["draft"], resource="cart")["id"]
        with self.r.store.lease(["business:cart"]), self.assertRaises(RuntimeError):
            await self.r.run(id)
        self.assertEqual(self.b.text, "")
        self.assertEqual((await self.r.run(id))["status"], "verified")
        self.assertEqual((await self.r.run(id))["status"], "verified")
        self.assertEqual(self.b.text, "ok")

    async def test_unverified_write(self):
        nodes = plan()
        nodes[-1]["after"] = []
        with self.assertRaises(ValueError):
            self.r.submit(nodes, ["draft"])
        self.assertEqual(self.b.text, "")
