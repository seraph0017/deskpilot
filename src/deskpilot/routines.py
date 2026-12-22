"""Opt-in local routines. Persist a pending marker before issuing any write."""

import json
import os
import re
import tempfile
from pathlib import Path
import fcntl


class Routines:
    def __init__(self, runner, root=None):
        self.runner = runner
        self.root = root or Path.home() / ".deskpilot" / "routines"
        self.recording = None

    def record(self, steps):
        if self.recording is not None:
            self.recording.extend(steps)

    def scope(self):
        b = self.runner.backend
        if b.name == "browser":
            return [b.name, b.profile]
        if b.name == "native":
            return [
                b.name,
                b.pid,
                str(b.app.launchDate()),
                str(b.app.bundleIdentifier()),
            ]
        return [b.name]

    def save(self, path, data):
        with tempfile.NamedTemporaryFile(dir=self.root, mode="w", delete=False) as f:
            json.dump(data, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name, path)

    async def manage(self, action, name="", steps=None):
        if self.runner.busy:
            raise RuntimeError("Busy")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if action == "list":
            return {"names": sorted(p.stem for p in self.root.glob("*.json"))}
        if action == "start":
            if self.recording is not None:
                raise ValueError("Already recording")
            self.recording = []
            return {"recording": True}
        if action == "cancel":
            self.recording = None
            return {"recording": False}
        if not re.fullmatch(r"[\w-]{1,60}", name):
            raise ValueError("Invalid routine name")
        path = self.root / (name + ".json")
        with path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if action in ("save", "finish"):
                if path.exists():
                    raise ValueError("Use a new name")
                if action == "finish":
                    steps = self.recording
                if not steps or len(steps) > 64:
                    raise ValueError("Expected 1-64 steps")
                if any("#@" in s.get("line", "") for s in steps):
                    raise ValueError("Use selectors instead of temporary IDs")
                data = {
                    "steps": steps,
                    "scope": self.scope(),
                    "next": 0,
                    "pending": False,
                }
                self.save(path, data)
                if action == "finish":
                    self.recording = None
                return {"saved": name, "count": len(steps)}
            data = json.loads(path.read_text())
            if action == "inspect":
                return data
            if action not in ("run", "resume"):
                raise ValueError("Unknown action")
            if data["scope"] != self.scope():
                raise ValueError("Rebind original process")
            if data["pending"]:
                raise RuntimeError(
                    "Uncertain write: verify externally before creating a new run"
                )
            if action == "run":
                if 0 < data["next"] < len(data["steps"]):
                    raise ValueError("Resume unfinished routine")
                data["next"] = 0
            for i in range(data["next"], len(data["steps"])):
                step = data["steps"][i]
                data["pending"] = (
                    "line" in step
                    or "click" in step
                    or (
                        "web" in step
                        and step["web"]["action"]
                        not in (
                            "verify",
                            "verify_checked",
                            "read",
                            "extract",
                            "verify_value",
                            "snapshot",
                            "wait",
                            "tabs",
                        )
                    )
                )
                self.save(path, data)
                result = await self.runner.run([step])
                if result["status"] == "stopped" and not result["steps"]:
                    return result
                data.update(next=i + 1, pending=False)
                self.save(path, data)
                if result["status"] == "stopped":
                    return result
            return {"status": "completed", "steps": data["next"]}
