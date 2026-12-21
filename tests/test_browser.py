import unittest

from deskpilot.browser import Browser, validate


class BrowserTests(unittest.TestCase):
    def test_profile(self):
        for name in ("../default", "/tmp/a", ".", "a/b", ""):
            with self.assertRaises(ValueError):
                Browser(name)

    def test_invalid(self):
        for spec in (
            {"action": "goto", "url": "file:///tmp/test"},
            {"action": "click"},
            {"action": "fill", "css": "input"},
            {"action": "click", "css": "input", "text": "x"},
            {"action": "goto", "url": "javascript:alert(1)"},
        ):
            with self.assertRaises(ValueError):
                validate(spec)
