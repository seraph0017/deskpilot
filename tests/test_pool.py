import unittest

import httpx

from deskpilot.models import advise
from deskpilot.pool import batch, route


class Routing(unittest.IsolatedAsyncioTestCase):
    async def test_readonly(self):
        with self.assertRaises(ValueError):
            await batch(
                [
                    {
                        "url": "https://example.com",
                        "query": {"action": "click", "css": "button"},
                    }
                ]
            )
        self.assertEqual(route("desktop"), "native")
        self.assertEqual(route("write"), "browser")

    async def test_model(self):
        models = [
            {
                "model": m,
                "roles": ["planner"],
                "capabilities": ["zh"],
                "url": "http://localhost/test",
            }
            for m in ["a", "b"]
        ]
        seen = []

        def reply(request):
            seen.append(1)
            if len(seen) == 1:
                return httpx.Response(503)
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "draft"}}]}
            )

        result = await advise(
            "planner", "x", ["zh"], models, httpx.MockTransport(reply)
        )
        self.assertEqual(result["model"], "b")
        with self.assertRaises(ValueError):
            await advise("planner", "x", ["vision"], models)
