"""Playwright with a dedicated profile, never attaching to the user's Chrome."""

import asyncio
import base64
import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, expect

LOCATORS = {"css", "text", "label", "role"}
FIELDS = {
    "goto": {"url"},
    "new": {"url"},
    "tabs": set(),
    "switch": {"index"},
    "close": set(),
    "snapshot": set(),
    "read": set(),
    "click": set(),
    "fill": {"value"},
    "press": {"value"},
    "select": {"value"},
    "check": {"checked"},
    "verify": {"value"},
    "verify_checked": {"checked"},
    "scroll": set(),
    "wait": set(),
}
PAGE_ACTIONS = {"goto", "new", "tabs", "switch", "close", "snapshot"}


def validate(spec):
    op = spec.get("action")
    if not isinstance(op, str) or op not in FIELDS:
        raise ValueError("Unknown browser action")
    required = FIELDS[op] | {"action"}
    if op not in PAGE_ACTIONS:
        matches = LOCATORS & spec.keys()
        if len(matches) != 1:
            raise ValueError("Use exactly one locator: css, label, text or role+name")
        required |= matches
        if "role" in matches:
            required.add("name")
        if "within" in spec:
            required.add("within")
    if set(spec) != required:
        raise ValueError(f"Expected fields: {sorted(required)}")
    for k, v in spec.items():
        if k == "checked":
            if type(v) is not bool:
                raise ValueError("Expected boolean checked")
        elif k == "index":
            if type(v) is not int or v < 0:
                raise ValueError("Expected zero-based tab index")
        elif (
            not isinstance(v, str) or len(v) > 4096 or (not v.strip() and k != "value")
        ):
            raise ValueError(f"Invalid {k}")
    if "url" in spec:
        u = urlsplit(spec["url"])
        if (
            u.scheme not in ("http", "https")
            or not u.hostname
            or u.username is not None
        ):
            raise ValueError("Use HTTP(S) URL without credentials")


class Browser:
    name = "browser"

    def __init__(self, profile="default", headed=False, root=None):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", profile):
            raise ValueError("Use a short profile name, not a filesystem path")
        self.profile = profile
        self.headed = headed
        self.path = (root or Path.home() / ".deskpilot" / "browser") / profile
        self.driver = self.context = self.page = None
        self.seq = 0
        self.lock = asyncio.Lock()

    async def start(self):
        if self.context is not None:
            return
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError("Expected private profile directory")
        self.path.chmod(0o700)
        self.driver = await async_playwright().start()
        try:
            self.context = await self.driver.chromium.launch_persistent_context(
                str(self.path),
                channel="chrome",
                headless=not self.headed,
                viewport={"width": 1280, "height": 800},
                accept_downloads=False,
                timeout=20000,
            )
            self.context.set_default_timeout(5000)
            self.page = (
                self.context.pages[0]
                if self.context.pages
                else await self.context.new_page()
            )
        except BaseException:
            await self.close()
            raise

    async def close(self):
        try:
            if self.context:
                await self.context.close()
        finally:
            if self.driver:
                await self.driver.stop()
            self.driver = self.context = self.page = None

    async def call(self, op, **args):
        if op == "stop":
            return {"stopped": True}
        if op == "act":
            raise ValueError("Use computer_browser or workflow web steps")
        if op == "web":
            validate(args)
        if self.lock.locked():
            raise RuntimeError("Browser busy")
        async with self.lock:
            await self.start()
            if op == "observe":
                jpg = await self.page.screenshot(type="jpeg", quality=85, scale="css")
                self.seq += 1
                return {
                    "mode": "browser",
                    "seq": self.seq,
                    "jpeg": base64.b64encode(jpg).decode(),
                }
            if op != "web":
                raise ValueError(op)
            return await self.execute(args)

    async def execute(self, s):
        op = s["action"]
        pages = self.context.pages
        if op == "tabs":
            return {
                "tabs": [
                    {"index": i, "title": await p.title(), "active": p == self.page}
                    for i, p in enumerate(pages)
                ]
            }
        if op == "switch":
            self.page = pages[s["index"]]
            if self.headed:
                await self.page.bring_to_front()
        elif op == "close":
            if len(pages) < 2:
                raise ValueError("Use sandbox binding to end the session")
            await self.page.close()
            self.page = self.context.pages[0]
        elif op in ("goto", "new"):
            if op == "new":
                self.page = await self.context.new_page()
            response = await self.page.goto(
                s["url"], wait_until="domcontentloaded", timeout=20000
            )
            if response and response.status >= 400:
                raise RuntimeError(f"HTTP {response.status}")
        elif op == "snapshot":
            tree = await self.page.locator("body").aria_snapshot()
            return {"snapshot": tree[:12000], "truncated": len(tree) > 12000}
        else:
            scope = self.page
            if "within" in s:
                scope = self.page.locator("css=" + s["within"])
                await expect(scope).to_have_count(1)
            if "role" in s:
                loc = scope.get_by_role(s["role"], name=s["name"], exact=True)
            elif "label" in s:
                loc = scope.get_by_label(s["label"], exact=True)
            elif "text" in s:
                loc = scope.get_by_text(s["text"], exact=True)
            else:
                loc = scope.locator("css=" + s["css"])
            if op == "read":
                count = await loc.count()
                return {
                    "count": count,
                    "texts": await loc.evaluate_all(
                        "els => els.slice(0,100).map(e => (e.innerText || '').slice(0,500))"
                    ),
                }
            if op == "click":
                await loc.click()
            elif op == "fill":
                await loc.fill(s["value"])
                await expect(loc).to_have_value(s["value"])
            elif op == "press":
                await loc.press(s["value"])
            elif op == "select":
                await loc.select_option(value=s["value"])
            elif op == "check":
                await loc.set_checked(s["checked"])
            elif op == "verify":
                await expect(loc).to_have_text(s["value"])
            elif op == "verify_checked":
                await expect(loc).to_be_checked(checked=s["checked"])
            elif op == "scroll":
                await loc.scroll_into_view_if_needed()
            elif op == "wait":
                await loc.wait_for(state="visible")
        return {"action": op, "title": await self.page.title()}
