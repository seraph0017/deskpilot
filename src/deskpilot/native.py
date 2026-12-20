"""Single-process macOS Accessibility adapter."""

import base64
import json
import re
import uuid
from collections import deque

import ApplicationServices as ax
import Quartz as q
from AppKit import (
    NSBitmapImageFileTypeJPEG,
    NSBitmapImageRep,
    NSRunningApplication,
    NSWorkspace,
)


def attr(node, key):
    err, value = ax.AXUIElementCopyAttributeValue(node, "AX" + key, None)
    return None if err else value


def applications():
    return [
        {
            "pid": a.processIdentifier(),
            "name": str(a.localizedName() or ""),
            "bundle": str(a.bundleIdentifier() or ""),
        }
        for a in NSWorkspace.sharedWorkspace().runningApplications()
        if a.activationPolicy() != 2 and not a.isTerminated()
    ]


def resolve(target, apps=None):
    hits = [
        a["pid"]
        for a in (applications() if apps is None else apps)
        if target and target in (a["name"], a["bundle"])
    ]
    if len(hits) != 1:
        raise ValueError(f"Expected one running app; matches: {hits}. Specify PID.")
    return hits[0]


def point(bounds, size, xy):
    x, y = xy
    w, h = size
    if not (0 <= x < w and 0 <= y < h):
        raise ValueError("Outside screenshot")
    return bounds["X"] + x * bounds["Width"] / w, bounds["Y"] + y * bounds["Height"] / h


class Native:
    name = "native"

    def __init__(self, pid):
        self.pid = pid
        self.app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if not self.app or not ax.AXIsProcessTrusted():
            raise PermissionError("Need a running PID and Accessibility permission")
        self.root = ax.AXUIElementCreateApplication(pid)
        ax.AXUIElementSetMessagingTimeout(self.root, 1.0)
        self.seq = self.generation = 0
        self.refs = {}
        self.tree = {}
        self.frame = None
        self.session = uuid.uuid4().hex[:10]

    def windows(self):
        if self.app.isTerminated():
            raise RuntimeError("Target exited")
        return list(attr(self.root, "Windows") or [])

    def scan(self):
        windows = self.windows()
        pinned = getattr(self, "pinned", None)
        if pinned is not None:
            if pinned not in windows:
                raise RuntimeError("Bound window closed")
            windows = [pinned]
        queue = deque((w, None) for w in windows)
        self.refs = {}
        self.tree = {}
        self.generation += 1
        records = []
        names = {}
        seen = set()
        for i in range(8000):
            if not queue:
                break
            node, parent = queue.popleft()
            if not isinstance(node, dict):
                if node in seen:
                    continue
                seen.add(node)
            role = attr(node, "Role")
            sub = attr(node, "Subrole")
            if sub == "AXSecureTextField":
                continue
            if role:
                name = str(attr(node, "Identifier") or "")
                names[name] = names.get(name, 0) + 1
                title = attr(node, "Title") or attr(node, "Description")
                if not title and role == "AXStaticText":
                    title = attr(node, "Value")
                selected = attr(node, "Selected")
                if (
                    role in ("AXCheckBox", "AXRadioButton", "AXSwitch")
                    or sub == "AXTabButton"
                ):
                    selected = attr(node, "Value")
                elif selected is None and role == "AXButton":
                    selected = attr(node, "Pressed")
                item = {
                    "role": role,
                    "title": str(title or "")[:300],
                    "enabled": bool(attr(node, "Enabled")),
                    "selected": bool(selected) if selected in (0, 1) else None,
                    "subrole": str(sub or ""),
                }
                records.append((node, name, item, parent))
                parent = len(records) - 1
            queue.extend(
                (child, parent) for child in list(attr(node, "Children") or [])[:8000]
            )
        self.truncated = bool(queue)
        ids = []
        for i, (node, name, item, parent) in enumerate(records):
            if not re.fullmatch(r"[A-Za-z_][\w.-]*", name) or names[name] != 1:
                name = f"@{self.session}:{self.generation}:{i}"
                self.refs[name] = node
            ids.append(name)
            item.update(id=name, parent=ids[parent] if parent is not None else None)
            self.tree[name] = (node, item)
        return self.tree

    def related(self, id, relation):
        tree = self.tree
        if id not in tree:
            raise ValueError("Stale control; scan again")
        parent = tree[id][1]["parent"]
        if relation == "ancestors":
            out = []
            while parent is not None:
                item = tree[parent][1]
                out.append(item)
                parent = item["parent"]
            return out
        if relation not in ("children", "siblings", "descendants"):
            raise ValueError("Unknown relation")
        roots = {parent if relation == "siblings" else id}
        out = []
        for _, item in tree.values():
            if item["parent"] in roots and item["id"] != id:
                out.append(item)
                if relation == "descendants":
                    roots.add(item["id"])
        return out

    def locate(self, spec):
        if not spec.get("title") or set(spec) - {"anchor", "title", "role", "scope"}:
            raise ValueError("Expected exact title and optional role, anchor, scope")
        tree = self.scan()
        if self.truncated:
            raise ValueError("Incomplete scan")
        items = [item for _, item in tree.values()]
        if "anchor" in spec:
            anchors = [e for e in items if e["title"] == spec["anchor"]]

            roles = {spec["scope"]} if "scope" in spec else {"AXRow", "AXListItem"}
            rows = set()
            for anchor in anchors:
                row = next(
                    (
                        e
                        for e in self.related(anchor["id"], "ancestors")
                        if e["role"] in roles
                    ),
                    None,
                )
                if row:
                    rows.add(row["id"])
            if len(rows) != 1:
                raise ValueError(f"Enclosing row matches: {len(rows)}")
            items = self.related(rows.pop(), "descendants")
        matches = [
            e
            for e in items
            if e["title"] == spec["title"]
            and ("role" not in spec or e["role"] == spec["role"])
        ]
        if len(matches) != 1:
            raise ValueError(f"Target matches: {len(matches)}")
        return tree[matches[0]["id"]]

    def context(self, window=None, tab=None):
        windows = self.windows()
        if window is not None:
            if window < 0 or window >= len(windows):
                raise ValueError("Invalid window")
            self.frame = None
            self.pinned = windows[window]
            if ax.AXUIElementPerformAction(self.pinned, "AXRaise"):
                self.pinned = None
                raise RuntimeError("Window raise failed")
        controls = self.scan()
        tabs = [
            e
            for _, e in controls.values()
            if e["subrole"] == "AXTabButton"
            or e["role"] == "AXTab"
            or (
                e["role"] == "AXRadioButton"
                and e["parent"]
                and controls[e["parent"]][1]["role"] == "AXTabGroup"
            )
        ]
        for t in tabs:
            t["title"] = re.sub(
                r" - (?:内存用量|Memory usage) - [0-9.,]+ [KMG]B$", "", t["title"]
            )
        if tab is not None:
            matches = [e for e in tabs if e["title"] == tab]
            if len(matches) != 1:
                raise ValueError("Select one unique tab in bound window")
            self.frame = None
            self.press_node(controls[matches[0]["id"]][0])
            return {"requested": tab, "verify": "query context again"}
        return {
            "windows": [
                {
                    "index": i,
                    "title": str(attr(w, "Title") or ""),
                    "bound": w == getattr(self, "pinned", None),
                }
                for i, w in enumerate(windows)
            ],
            "tabs": tabs,
            "truncated": self.truncated,
        }

    def press_node(self, node):
        for _ in range(5):
            if not node or attr(node, "Role") in ("AXWindow", "AXApplication"):
                break
            error, actions = ax.AXUIElementCopyActionNames(node, None)
            if not error and "AXPress" in actions:
                if ax.AXUIElementPerformAction(node, "AXPress"):
                    raise RuntimeError("AXPress failed; inspect before retry")
                return
            node = attr(node, "Parent")
        raise ValueError("No pressable AX target")

    def window(self):
        if (
            getattr(self, "pinned", None) is not None
            and attr(self.root, "MainWindow") != self.pinned
        ):
            raise RuntimeError("Selected window is no longer main")

        for win in q.CGWindowListCopyWindowInfo(q.kCGWindowListOptionOnScreenOnly, 0):
            if win["kCGWindowOwnerPID"] == self.pid and win["kCGWindowLayer"] == 0:
                return win["kCGWindowNumber"], dict(win["kCGWindowBounds"])
        raise ValueError("No visible target window")

    def input(self, line):
        if self.app.isTerminated():
            raise RuntimeError("Target exited")
        if m := re.fullmatch(r"click (\d+) (\d+)", line):
            if not self.frame or self.frame[:2] != self.window():
                raise ValueError("Observe again: missing or moved window")
            xy = point(self.frame[1], self.frame[2], tuple(map(int, m.groups())))
            err, node = ax.AXUIElementCopyElementAtPosition(self.root, *xy, None)
            if err or not node:
                raise ValueError("No AX target here")
            self.frame = None
            return self.press_node(node)
        self.frame = None
        if m := re.fullmatch(r"press ((?:(?:cmd|shift|alt|ctrl)\+)*)([a-z]+)", line):
            keys = dict(zip("asdfhgzxcv", range(10)))
            keys.update(
                b=11, q=12, e=14, y=16, o=31, u=32, i=34, p=35, j=38, k=40, n=45, m=46
            )
            keys.update(
                return_=36,
                tab=48,
                pageup=116,
                pagedown=121,
                escape=53,
                backspace=51,
                left=123,
                right=124,
                down=125,
                up=126,
                l=37,
                t=17,
                r=15,
                w=13,
            )
            keys["return"] = keys.pop("return_")
            if m[2] not in keys:
                raise ValueError("Unsupported key")
            code = keys[m[2]]
            flags = 0
            for mod in m[1].split("+")[:-1]:
                flags |= {
                    "cmd": q.kCGEventFlagMaskCommand,
                    "shift": q.kCGEventFlagMaskShift,
                    "alt": q.kCGEventFlagMaskAlternate,
                    "ctrl": q.kCGEventFlagMaskControl,
                }[mod]
            self.window()
            for down in (True, False):
                event = q.CGEventCreateKeyboardEvent(None, code, down)
                q.CGEventSetFlags(event, flags)
                q.CGEventPostToPid(self.pid, event)
            return
        if m := re.fullmatch(r"scroll (-?\d+)", line):
            delta = int(m[1])
            if not 0 < abs(delta) <= 2000:
                raise ValueError("Expected ±1..2000 pixels")
            _, b = self.window()
            event = q.CGEventCreateScrollWheelEvent(
                None, q.kCGScrollEventUnitPixel, 1, delta
            )
            q.CGEventSetLocation(
                event, (b["X"] + b["Width"] / 2, b["Y"] + b["Height"] / 2)
            )
            q.CGEventPostToPid(self.pid, event)
            return
        raise ValueError("Expected click X Y, press cmd+a or scroll -400")

    def element(self, id, action, value=""):
        if self.app.isTerminated():
            raise RuntimeError("Target exited")
        if id.startswith("@"):
            node = self.refs[id]
            item = {"enabled": attr(node, "Enabled"), "role": attr(node, "Role")}
        else:
            node, item = self.scan()[id]
        if action == "read":
            return str(attr(node, "Value") or "")
        if action == "reveal":
            self.frame = None
            if ax.AXUIElementPerformAction(node, "AXScrollToVisible"):
                raise ValueError(
                    "AXScrollToVisible unsupported; observe before continuing"
                )
            return "accepted"
        if not item["enabled"]:
            raise ValueError("Disabled control")
        self.frame = None
        if action == "click" and item["role"] not in (
            "AXTextField",
            "AXTextArea",
            "AXComboBox",
        ):
            self.press_node(node)
            return "accepted"
        elif item["role"] in ("AXTextField", "AXTextArea", "AXComboBox") and action in (
            "click",
            "set",
        ):
            err = ax.AXUIElementSetAttributeValue(
                node,
                "AXFocused" if action == "click" else "AXValue",
                True if action == "click" else value,
            )
        else:
            raise ValueError("Unsupported control action")
        if err:
            raise RuntimeError(f"AX error {err}; check the result before retrying")
        if action == "set" and attr(node, "Value") != value:
            raise RuntimeError("Text readback mismatch")
        return "verified" if action == "set" else "accepted"

    async def call(self, op, **args):
        if op == "stop":
            return {"stopped": True}
        if op == "elements":
            return [item for _, item in self.scan().values()]
        if op == "observe":
            if self.app.isTerminated() or not q.CGPreflightScreenCaptureAccess():
                raise PermissionError("Target exited or screen capture unavailable")
            number, bounds = self.window()
            self.frame = None
            image = q.CGWindowListCreateImage(
                q.CGRectNull,
                q.kCGWindowListOptionIncludingWindow,
                number,
                q.kCGWindowImageBoundsIgnoreFraming,
            )
            if not image:
                import subprocess
                import tempfile
                from pathlib import Path
                from Foundation import NSData

                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "target.png"
                    subprocess.run(
                        ["/usr/sbin/screencapture", "-x", "-o", f"-l{number}", str(path)],
                        check=True, timeout=6,
                    )
                    if self.window() != (number, bounds):
                        raise RuntimeError("Target changed during capture")
                    data = NSData.dataWithContentsOfFile_(str(path))
                    bitmap = NSBitmapImageRep.imageRepWithData_(data)
                    if not bitmap:
                        raise RuntimeError("Target window capture failed")
                    image = bitmap.CGImage()
            rep = NSBitmapImageRep.alloc().initWithCGImage_(image)
            jpg = rep.representationUsingType_properties_(NSBitmapImageFileTypeJPEG, {})
            self.frame = (number, bounds, (rep.pixelsWide(), rep.pixelsHigh()))
            self.seq += 1
            return {
                "jpeg": base64.b64encode(bytes(jpg)).decode(),
                "seq": self.seq,
                "mode": "background",
                "pid": self.pid,
            }
        if op == "act":
            for line in args["lines"]:
                match = re.fullmatch(r'(click|set|reveal) #(\S+)(?: (".*"))?', line)
                if not match or (match[1] == "set") != bool(match[3]):
                    self.input(line)
                    continue
                self.frame = None
                self.element(match[2], match[1], json.loads(match[3] or '""'))
            return args["lines"]
        raise ValueError(op)
