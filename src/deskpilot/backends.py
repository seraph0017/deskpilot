"""Replaceable desktop transports. The sandbox never imports desktop APIs."""
import asyncio
import base64
import io
import json
import os
import re
import stat
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


class Sandbox:
    name = "sandbox"

    def __init__(self):
        self.seq = 1
        self.text = ""
        self.pointer = (0, 0)
        self.focused = False

    def observe(self):
        canvas = Image.new("RGB", (640, 360), "#152435")
        draw = ImageDraw.Draw(canvas)
        try:
            font = ImageFont.truetype("/System/Library/Fonts/STHeiti Light.ttc", 18)
        except OSError:
            font = ImageFont.load_default(size=18)
        draw.text((24, 20), "DeskPilot  /  SANDBOX", font=font)
        draw.rounded_rectangle((24, 64, 616, 320), 8, fill="white",
                               outline="#00ccaa" if self.focused else "#8291aa", width=3)
        draw.multiline_text((40, 80), self.text, font=font, fill="#152435")
        x, y = self.pointer
        draw.ellipse((x-4, y-4, x+4, y+4), fill="#e35a30")
        buffer = io.BytesIO()
        canvas.save(buffer, "JPEG", quality=90)
        return dict(mode=self.name, seq=self.seq, text=self.text, focused=self.focused,
                    pointer=self.pointer, jpeg=base64.b64encode(buffer.getvalue()).decode())

    async def call(self, op, **args):
        if op == "observe":
            return self.observe()
        if op == "stop":
            return {"stopped": True, "mode": self.name}
        if op != "act":
            raise ValueError("This operation requires the Freefall backend")
        text, pointer, focused = self.text, self.pointer, self.focused
        for line in args["lines"]:
            if match := re.fullmatch(r"(click|move) (\d+) (\d+)", line):
                x, y = int(match[2]), int(match[3])
                if not (0 <= x < 640 and 0 <= y < 360):
                    raise ValueError("Outside the 640x360 sandbox")
                pointer = (x, y)
                if match[1] == "click":
                    focused = 24 <= x <= 616 and 64 <= y <= 320
            elif focused and line.startswith('type "'):
                value = json.loads(line[5:])
                value.encode("utf-8")
                text += value
            elif focused and line == "press return":
                text += "\n"
            elif focused and line == "press backspace":
                text = text[:-1]
            else:
                raise ValueError("Unsupported command or editor not focused")
            if len(text) > 2048:
                raise ValueError("Sandbox text limit exceeded")
        self.text, self.pointer, self.focused = text, pointer, focused
        self.seq += 1
        return args["lines"]


class Freefall:
    """Talk to the optional Freefall app via its local control protocol."""
    name = "freefall"

    def __init__(self, path: Path):
        self.path = path

    async def call(self, op, **args):
        try:
            directory = self.path.parent.lstat()
            if (not stat.S_ISDIR(directory.st_mode) or directory.st_uid != os.getuid()
                    or directory.st_mode & 0o077):
                raise PermissionError("Expected private socket directory (0700)")
            endpoint = self.path.lstat()
            if not stat.S_ISSOCK(endpoint.st_mode) or endpoint.st_uid != os.getuid():
                raise PermissionError("Expected a user-owned Unix socket")
            async with asyncio.timeout(90):
                reader, writer = await asyncio.open_unix_connection(self.path, limit=16 << 20)
                try:
                    writer.write(json.dumps(dict(op=op, **args)).encode() + b"\n")
                    await writer.drain()
                    response = json.loads(await reader.readline())
                finally:
                    writer.close()
                    await writer.wait_closed()
        except (FileNotFoundError, ConnectionRefusedError) as exc:
            raise ConnectionError("Start Freefall Brain and connect one app") from exc
        except (TimeoutError, ConnectionResetError, json.JSONDecodeError) as exc:
            raise RuntimeError("Outcome unknown; observe before retrying") from exc
        if response.get("offline"):
            raise ConnectionError("No Freefall app connected")
        if "error" in response:
            raise ValueError(response["error"])
        return response["value"]
