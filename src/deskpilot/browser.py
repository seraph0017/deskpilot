"""Playwright browser backend with isolated profiles and DOM read/extract helpers."""

import asyncio
import base64
import hashlib
import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from playwright.async_api import async_playwright, expect

LOCATORS = {"css", "text", "label", "role"}
_PAGE_ACTIONS = {"goto", "new", "tabs", "switch", "close", "snapshot"}
_READ_OPTIONS = {"offset", "limit", "ready", "empty", "expected_count", "revision"}
_EXTRACT_OPTIONS = _READ_OPTIONS | {"within"}
_DEFAULT_READ_LIMIT = 100
_MAX_LIMIT = 10_000
_MAX_TEXT = 500

# Kept as a compact browser-side helper so row and field visibility use the same
# rules.  This deliberately excludes display:none, visibility:hidden, opacity:0,
# aria-hidden and zero-size elements; hidden old prices therefore never win a
# field selection over the visible current price.
_VISIBILITY_JS = r"""
(el) => {
  if (!el || el.nodeType !== 1) return false;
  if (el.hidden || el.getAttribute('aria-hidden') === 'true') return false;
  if (typeof el.checkVisibility === 'function') {
    try {
      if (!el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) {
        return false;
      }
    } catch (_) {}
  }
  for (let node = el; node && node.nodeType === 1; node = node.parentElement) {
    const style = getComputedStyle(node);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') {
      return false;
    }
  }
  const rect = el.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
}
"""

_FIELDS = {
    "goto": {"url"},
    "new": {"url"},
    "tabs": set(),
    "switch": {"index"},
    "close": set(),
    "snapshot": set(),
    "read": set(),
    "extract": {"css", "fields"},
    "click": set(),
    "fill": {"value"},
    "press": {"value"},
    "select": {"value"},
    "check": {"checked"},
    "verify": {"value"},
    "verify_value": {"value"},
    "verify_checked": {"checked"},
    "scroll": set(),
    "wait": set(),
}
# Public for callers which used the old module constant.
FIELDS = _FIELDS
PAGE_ACTIONS = _PAGE_ACTIONS


def _validate_string(name, value, *, allow_empty=False, max_length=4096):
    if not isinstance(value, str) or len(value) > max_length:
        raise ValueError(f"Invalid {name}")
    if not allow_empty and not value.strip():
        raise ValueError(f"Invalid {name}")


def _validate_page_url(value):
    _validate_string("url", value)
    u = urlsplit(value)
    if (
        u.scheme not in ("http", "https")
        or not u.hostname
        or u.username is not None
    ):
        raise ValueError("Use HTTP(S) URL without credentials")


def _validate_fields(value):
    if not isinstance(value, dict) or not value or len(value) > 64:
        raise ValueError("fields must be a non-empty object")
    for name, selector in value.items():
        _validate_string("field name", name, max_length=128)
        _validate_string("field selector", selector)


def _validate_page_options(spec, allowed):
    for key in spec:
        if key not in allowed:
            raise ValueError(f"Unexpected field: {key}")
    if "offset" in spec and (type(spec["offset"]) is not int or spec["offset"] < 0):
        raise ValueError("Expected non-negative offset")
    if "limit" in spec and (
        type(spec["limit"]) is not int or not 1 <= spec["limit"] <= _MAX_LIMIT
    ):
        raise ValueError(f"Expected limit between 1 and {_MAX_LIMIT}")
    if "expected_count" in spec and (
        type(spec["expected_count"]) is not int or spec["expected_count"] < 0
    ):
        raise ValueError("Expected non-negative expected_count")
    for key in ("ready", "empty", "revision"):
        if key in spec:
            _validate_string(key, spec[key], max_length=4096 if key != "revision" else 128)


def validate(spec):
    """Validate one browser action without touching a page.

    Existing P7 actions retain their exact fields.  ``read`` adds pagination,
    sentinels and revision checks; ``extract`` uses a CSS row selector and a
    field-name-to-child-CSS mapping; ``verify_value`` validates an input value.
    """
    if not isinstance(spec, dict):
        raise ValueError("Expected browser action object")
    op = spec.get("action")
    if not isinstance(op, str) or op not in _FIELDS:
        raise ValueError("Unknown browser action")

    required = set(_FIELDS[op]) | {"action"}
    allowed = set(required)
    if op in _PAGE_ACTIONS:
        if op in ("goto", "new"):
            allowed |= {"url"}
        if set(spec) != required:
            raise ValueError(f"Expected fields: {sorted(required)}")
    elif op == "extract":
        allowed |= _EXTRACT_OPTIONS
        if "within" in spec:
            required.add("within")
        if not required.issubset(spec) or not set(spec) <= allowed:
            raise ValueError(f"Expected fields: {sorted(required)}")
        _validate_page_options(spec, allowed)
        _validate_string("css", spec["css"])
        _validate_fields(spec["fields"])
        if "within" in spec:
            _validate_string("within", spec["within"])
    else:
        allowed |= _READ_OPTIONS if op == "read" else set()
        if "within" in spec:
            required.add("within")
            allowed.add("within")
        if op in ("read", "click", "fill", "press", "select", "check", "verify", "verify_value", "verify_checked", "scroll", "wait"):
            allowed |= LOCATORS
            matches = LOCATORS & spec.keys()
            if len(matches) != 1:
                raise ValueError("Use exactly one locator: css, label, text or role+name")
            required |= matches
            if "role" in matches:
                required.add("name")
                allowed.add("name")
                if "name" not in spec:
                    raise ValueError("role requires name")
                _validate_string("role", spec["role"])
                _validate_string("name", spec["name"])
            for locator in matches - {"role"}:
                _validate_string(locator, spec[locator])
            if "within" in spec:
                _validate_string("within", spec["within"])
        if not required.issubset(spec) or not set(spec) <= allowed:
            raise ValueError(f"Expected fields: {sorted(required)}")
        if op == "read":
            _validate_page_options(spec, allowed)

    for key, value in spec.items():
        if key in {"action", "url", "css", "text", "label", "role", "name", "within", "ready", "empty", "revision"}:
            if key == "url":
                _validate_page_url(value)
            elif key in {"action", "checked", "index", "offset", "limit", "expected_count", "fields"}:
                continue
            elif key not in {"ready", "empty", "revision"}:
                _validate_string(key, value)
        elif key == "value":
            _validate_string("value", value, allow_empty=True)
        elif key == "checked":
            if type(value) is not bool:
                raise ValueError("Expected boolean checked")
        elif key == "index":
            if type(value) is not int or value < 0:
                raise ValueError("Expected zero-based tab index")
        elif key in {"offset", "limit", "expected_count"}:
            continue
        elif key == "fields":
            continue
        else:
            raise ValueError(f"Invalid {key}")

    if op == "extract":
        _validate_page_options(spec, allowed)
    return None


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

    @staticmethod
    def _validate_crop(crop):
        if (
            not isinstance(crop, (list, tuple))
            or len(crop) != 4
            or any(type(part) is not int for part in crop)
        ):
            raise ValueError("Invalid crop [x,y,width,height]")
        x, y, width, height = crop
        if x < 0 or y < 0 or width <= 0 or height <= 0:
            raise ValueError("Invalid crop [x,y,width,height]")
        return [x, y, width, height]

    async def _screenshot(self, crop=None):
        if crop is None:
            jpg = await self.page.screenshot(type="jpeg", quality=85, scale="css")
            return jpg, None
        crop = self._validate_crop(crop)
        viewport = await self.page.evaluate("() => ({width: innerWidth, height: innerHeight})")
        x, y, width, height = crop
        if x + width > viewport["width"] or y + height > viewport["height"]:
            raise ValueError("Invalid crop [x,y,width,height]")
        jpg = await self.page.screenshot(
            type="jpeg", quality=90, scale="css", clip={"x": x, "y": y, "width": width, "height": height}
        )
        return jpg, crop

    async def _revision(self):
        # page.content() captures the current serialized DOM, not a screenshot or
        # a locator value.  It is stable across pagination and changes when rows,
        # prices or sentinel state changes.
        content = await self.page.content()
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    async def _wait_ready(self, selector):
        if not selector:
            return True
        try:
            locator = self.page.locator("css=" + selector)
            await locator.first.wait_for(state="visible", timeout=5000)
            return True
        except PlaywrightTimeoutError:
            return False

    async def _selector_visible(self, selector):
        try:
            locator = self.page.locator("css=" + selector)
            return bool(
                await locator.evaluate_all(
                    f"""(els) => els.some({_VISIBILITY_JS[1:-1]})"""
                )
            )
        except Exception as exc:
            raise ValueError(f"Invalid CSS selector: {selector}") from exc

    @staticmethod
    def _locator(scope, spec):
        if "role" in spec:
            return scope.get_by_role(spec["role"], name=spec["name"], exact=True)
        if "label" in spec:
            return scope.get_by_label(spec["label"], exact=True)
        if "text" in spec:
            return scope.get_by_text(spec["text"], exact=True)
        return scope.locator("css=" + spec["css"])

    async def _scope(self, spec):
        scope = self.page
        if "within" in spec:
            scope = self.page.locator("css=" + spec["within"])
            await expect(scope).to_have_count(1)
        return scope

    async def _read(self, spec, *, extract=False):
        ready_confirmed = await self._wait_ready(spec.get("ready"))
        current_revision = await self._revision()
        expected_revision = spec.get("revision")
        if expected_revision is not None and expected_revision != current_revision:
            raise ValueError("Page revision mismatch")

        offset = spec.get("offset", 0)
        limit = spec.get("limit", _DEFAULT_READ_LIMIT)
        scope = await self._scope(spec)
        issues = []

        if extract:
            locator = scope.locator("css=" + spec["css"])
            fields = spec["fields"]
            try:
                result = await locator.evaluate_all(
                    """
                    (els, args) => {
                      const visible = (el) => {
                        if (!el || el.nodeType !== 1) return false;
                        if (el.hidden || el.getAttribute('aria-hidden') === 'true') return false;
                        if (typeof el.checkVisibility === 'function') {
                          try {
                            if (!el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) return false;
                          } catch (_) {}
                        }
                        for (let node = el; node && node.nodeType === 1; node = node.parentElement) {
                          const style = getComputedStyle(node);
                          if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
                        }
                        const rect = el.getBoundingClientRect();
                        return rect.width > 0 && rect.height > 0;
                      };
                      const valueOf = (el) => {
                        if (el instanceof HTMLInputElement && el.type === 'password') return '[REDACTED]';
                        if (el instanceof HTMLTextAreaElement || el instanceof HTMLSelectElement) return el.value ?? '';
                        if (el instanceof HTMLInputElement && !['checkbox', 'radio', 'file', 'button', 'submit', 'reset'].includes(el.type)) return el.value ?? '';
                        return (el.innerText ?? el.textContent ?? '').trim();
                      };
                      const rows = els.filter(visible);
                      const selected = rows.slice(args.offset, args.offset + args.limit);
                      const output = [];
                      for (let i = 0; i < selected.length; i++) {
                        const row = selected[i];
                        const item = {};
                        const rowIssues = [];
                        for (const [name, selector] of Object.entries(args.fields)) {
                          let matches;
                          try { matches = Array.from(row.querySelectorAll(selector)); }
                          catch (_) { matches = []; rowIssues.push({row: args.offset + i, field: name, reason: 'invalid_selector'}); item[name] = null; continue; }
                          const visibleMatches = matches.filter(visible);
                          if (visibleMatches.length === 0) {
                            item[name] = null;
                            rowIssues.push({row: args.offset + i, field: name, reason: 'missing'});
                          } else if (visibleMatches.length > 1) {
                            item[name] = null;
                            rowIssues.push({row: args.offset + i, field: name, reason: 'ambiguous'});
                          } else {
                            item[name] = valueOf(visibleMatches[0]);
                          }
                        }
                        output.push({item, issues: rowIssues});
                      }
                      return {count: rows.length, output};
                    }
                    """,
                    {"offset": offset, "limit": limit, "fields": fields},
                )
            except Exception as exc:
                raise ValueError("Invalid CSS selector or extraction fields") from exc
            items = [entry["item"] for entry in result["output"]]
            for entry in result["output"]:
                issues.extend(entry["issues"])
            count = result["count"]
        else:
            locator = self._locator(scope, spec)
            try:
                result = await locator.evaluate_all(
                    """
                    (els, args) => {
                      const visible = (el) => {
                        if (!el || el.nodeType !== 1) return false;
                        if (el.hidden || el.getAttribute('aria-hidden') === 'true') return false;
                        if (typeof el.checkVisibility === 'function') {
                          try {
                            if (!el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) return false;
                          } catch (_) {}
                        }
                        for (let node = el; node && node.nodeType === 1; node = node.parentElement) {
                          const style = getComputedStyle(node);
                          if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
                        }
                        const rect = el.getBoundingClientRect();
                        return rect.width > 0 && rect.height > 0;
                      };
                      const valueOf = (el) => {
                        if (el instanceof HTMLInputElement && el.type === 'password') return '[REDACTED]';
                        if (el instanceof HTMLTextAreaElement || el instanceof HTMLSelectElement) return el.value ?? '';
                        if (el instanceof HTMLInputElement && !['checkbox', 'radio', 'file', 'button', 'submit', 'reset'].includes(el.type)) return el.value ?? '';
                        return (el.innerText ?? el.textContent ?? '').trim();
                      };
                      const visibleEls = els.filter(visible);
                      const clipText = (value) => {
                        const text = String(value);
                        if (text.length <= args.maxText) return text;
                        const marker = '…[truncated]';
                        return text.slice(0, args.maxText - marker.length) + marker;
                      };
                      return {
                        count: visibleEls.length,
                        texts: visibleEls.slice(args.offset, args.offset + args.limit).map((el) => clipText(valueOf(el)))
                      };
                    }
                    """,
                    {"offset": offset, "limit": limit, "maxText": _MAX_TEXT},
                )
            except Exception as exc:
                raise ValueError("Invalid CSS selector or locator") from exc
            count = result["count"]
            texts = result["texts"]

        returned = len(items) if extract else len(texts)
        more = offset + returned < count
        at_limit = not extract and any(len(t)>=_MAX_TEXT for t in texts)
        truncated = more or at_limit
        empty_confirmed = count == 0 and bool(spec.get("empty")) and await self._selector_visible(spec["empty"])
        expected_ok = spec.get("expected_count") is None or count == spec["expected_count"]
        if not ready_confirmed or not expected_ok:
            verification = "unverified"
        elif count == 0:
            verification = "verified" if empty_confirmed else "unverified"
        elif issues:
            verification = "partial"
        elif truncated:
            verification = "partial"
        else:
            verification = "verified"

        new_revision = await self._revision()
        if new_revision != current_revision:
            raise ValueError("Page revision changed during read")

        out = {
            "verification": verification,
            "count": count,
            "returned": returned,
            "truncated": truncated,
            "truncated_reason": "possible_text_limit" if at_limit else ("limit" if more else None),
            "next_offset": offset + returned if more else None,
            "revision": current_revision,
            "empty_confirmed": empty_confirmed,
            "ready_confirmed": ready_confirmed,
        }
        if extract:
            out["items"] = items
            if issues:
                out["issues"] = issues
        else:
            out["texts"] = texts
        return out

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
                jpg, crop = await self._screenshot(args.get("crop"))
                self.seq += 1
                result = {
                    "mode": "browser",
                    "seq": self.seq,
                    "jpeg": base64.b64encode(jpg).decode(),
                }
                if crop is not None:
                    result["crop"] = crop
                return result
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
        elif op == "read":
            return await self._read(s)
        elif op == "extract":
            return await self._read(s, extract=True)
        else:
            scope = await self._scope(s)
            loc = self._locator(scope, s)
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
            elif op == "verify_value":
                await expect(loc).to_have_value(s["value"])
            elif op == "verify_checked":
                await expect(loc).to_be_checked(checked=s["checked"])
            elif op == "scroll":
                await loc.scroll_into_view_if_needed()
            elif op == "wait":
                await loc.wait_for(state="visible")
            else:
                raise ValueError(op)
        return {"action": op, "title": await self.page.title()}
