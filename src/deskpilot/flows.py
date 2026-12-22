import asyncio
import json
import subprocess
import tempfile
from pathlib import Path


def command(text, target=None):
    text = text.strip().rstrip("。！")
    if text in ("停止", "停下"):
        return {"stop": True}
    if text in ("点击输入框", "點擊輸入框", "点击按钮", "點擊按鈕"):
        if not target and text.endswith(("按钮", "按鈕")):
            raise ValueError("Specify target")
        return {"line": "click #" + target if target else "click 120 90"}
    if text.startswith(("输入", "輸入")) and text[2:].strip():
        return {
            "line": ("set #" + target + " " if target else "type ")
            + json.dumps(text[2:].strip(), ensure_ascii=False)
        }
    if text == "回车":
        return {"line": "press return"}
    raise ValueError("Unrecognized voice command")


def transcribe(model, wav=None, seconds=4):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "voice.wav"
        source = ["-i", str(wav)] if wav else ["-f", "avfoundation", "-i", ":0"]
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-loglevel",
                "error",
                *source,
                "-t",
                str(seconds),
                "-ar",
                "16000",
                "-ac",
                "1",
                str(path),
            ],
            check=True,
            timeout=seconds + 10,
        )
        result = subprocess.run(
            [
                "whisper-cli",
                "-m",
                str(model),
                "-l",
                "zh",
                "-nt",
                "-np",
                "--prompt",
                "界面词汇：输入框，按钮，回车。",
                "-f",
                str(path),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=90,
        )
        return result.stdout.strip()


class Runner:
    def __init__(self, backend):
        self.backend = backend
        self.cancel = asyncio.Event()
        self.busy = False

    async def stop(self):
        self.cancel.set()
        return await self.backend.call("stop")

    async def pause(self, seconds):
        try:
            await asyncio.wait_for(self.cancel.wait(), seconds)
        except TimeoutError:
            pass
        return self.cancel.is_set()

    def validate_steps(self, steps, retries=3, delay=0):
        if self.busy:
            raise RuntimeError("Workflow busy")
        if (
            not 1 <= len(steps) <= 64
            or not 0 <= retries <= 10
            or not 0 <= delay <= 86400
        ):
            raise ValueError("Invalid workflow bounds")
        for step in steps:
            if len(step) != 1:
                raise ValueError("One operation per step")
            key, value = next(iter(step.items()))
            if self.backend.name == "browser" and key != "wait":
                from .browser import validate

                if key != "web" or not isinstance(value, dict):
                    raise ValueError("Expected web step")
                validate(value)
                continue
            if key == "wait" and isinstance(value, (float, int)) and 0 <= value <= 60:
                continue
            if (
                key in ("line", "expect")
                and isinstance(value, str)
                and len(value) <= 4096
            ):
                if key == "line" and (
                    not value.strip() or "\n" in value or "\r" in value
                ):
                    raise ValueError("Expected a single command")
                if key == "expect" and self.backend.name != "sandbox":
                    raise ValueError("Use title verification on native")
                continue
            if (
                key == "title"
                and self.backend.name == "native"
                and isinstance(value, dict)
                and set(value) == {"id", "equals"}
            ):
                continue
            if (
                key in ("click", "check")
                and self.backend.name == "native"
                and isinstance(value, dict)
            ):
                if key == "check" and not isinstance(value.get("selected"), bool):
                    raise ValueError("check requires selected boolean")
                continue
            raise ValueError("Invalid step")

    async def run(self, steps, retries=3, delay=0):
        self.validate_steps(steps, retries, delay)
        self.busy = True
        self.cancel.clear()
        completed = 0
        observations = []
        incomplete = False
        try:
            if not await self.pause(delay):
                for step in steps:
                    if self.cancel.is_set():
                        break
                    if "web" in step:
                        out = await self.backend.call("web", **step["web"])
                        if step["web"]["action"] in (
                            "read",
                            "extract",
                            "snapshot",
                            "tabs",
                        ):
                            observations.append({"step": completed + 1, "data": out})
                            incomplete |= bool(
                                out.get("verification")
                                in ("partial", "unverified", "incomplete")
                                or out.get("truncated")
                                or out.get("count") == 0
                                and not out.get("empty_confirmed")
                            )
                    elif "line" in step:
                        result = await self.backend.call("act", lines=[step["line"]])
                        if not result:
                            raise RuntimeError("Action not confirmed")
                    elif "click" in step:
                        _, item = self.backend.locate(step["click"])
                        self.backend.element(item["id"], "click")
                    elif "wait" in step:
                        if await self.pause(step["wait"]):
                            break
                    else:
                        for attempt in range(retries + 1):
                            if "expect" in step:
                                ok = self.backend.text == step["expect"]
                            elif "check" in step:
                                spec = dict(step["check"])
                                expected = spec.pop("selected")
                                _, item = self.backend.locate(spec)
                                ok = item["selected"] is expected
                            else:
                                spec = step["title"]
                                ok = any(
                                    e["id"] == spec["id"]
                                    and e["title"] == spec["equals"]
                                    for e in await self.backend.call("elements")
                                )
                            if ok:
                                break
                            if attempt == retries:
                                raise TimeoutError(
                                    f"Verification failed at step {completed + 1}"
                                )
                            if await self.pause(0.2):
                                break
                        if self.cancel.is_set():
                            break
                    completed += 1
                    await asyncio.sleep(0)
            return {
                "status": "stopped" if self.cancel.is_set() else "completed",
                "steps": completed,
                "observations": observations,
                "verification": "incomplete" if incomplete else "unchecked",
            }
        finally:
            self.busy = False
