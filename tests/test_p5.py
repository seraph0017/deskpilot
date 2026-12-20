import sys
import unittest


@unittest.skipUnless(sys.platform == "darwin", "macOS")
class Desktop(unittest.TestCase):
    def test_binding(self):
        from deskpilot.native import resolve

        apps = [{"pid": 10, "name": "Browser", "bundle": "app.web"}]
        self.assertEqual(resolve("app.web", apps), 10)
        with self.assertRaises(ValueError):
            resolve("Browser", apps + [dict(apps[0], pid=12)])
        with self.assertRaises(ValueError):
            resolve("", apps)

    def test_retina(self):
        from deskpilot.native import point

        rect = {"X": -100, "Y": 20, "Width": 500, "Height": 300}
        self.assertEqual(point(rect, (1000, 600), (200, 40)), (0, 40))
        for xy in [(-1, 0), (1000, 0), (0, 600)]:
            with self.assertRaises(ValueError):
                point(rect, (1000, 600), xy)

    def test_ambiguity_and_stale_ids(self):
        from unittest.mock import Mock, patch

        from deskpilot.native import Native

        target = Native.__new__(Native)
        target.app = Mock()
        target.app.isTerminated.return_value = False
        target.session = "test"
        target.generation = 0
        button = {"Role": "AXButton", "Identifier": "same", "Enabled": True}
        target.root = {
            "Windows": [
                button,
                button.copy(),
                {"Role": "AXTextField", "Subrole": "AXSecureTextField"},
            ]
        }
        with patch("deskpilot.native.attr", lambda o, k: o.get(k)):
            controls = target.scan()
            self.assertEqual(len(controls), 2)
            self.assertNotIn("same", controls)
            target.scan()
            with self.assertRaises(KeyError):
                target.element(next(iter(controls)), "click")

    def test_element_action_invalidates_older_screenshot(self):
        import asyncio
        from unittest.mock import Mock
        from deskpilot.native import Native

        target = Native.__new__(Native)
        target.frame = object()
        target.element = Mock()
        asyncio.run(target.call("act", lines=["click #editor"]))
        self.assertIsNone(target.frame)
