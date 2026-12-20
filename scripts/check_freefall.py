"""Use the archived Freefall Hub and Session, without capturing or driving the OS."""
import asyncio
import base64
import tempfile
from pathlib import Path

from freefall.config import Config
from freefall.server import Hub, Session
from freefall.types import Frame
from deskpilot.backends import Freefall, Sandbox


async def check():
    cfg = Config()
    hub = Hub(cfg)
    session = Session(cfg, ws=object())
    fixture = Sandbox().observe()["jpeg"]
    session.ring.push(Frame(base64.b64decode(fixture), 640, 360, session.clock.now()))
    task = session.tasks.add("fixture", activate=True)
    hub.sessions.add(session)
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        backend = Freefall(Path(tmp) / "control.sock")
        async with await asyncio.start_unix_server(hub.control, backend.path):
            frame = await backend.call("observe")
            assert frame["jpeg"] == fixture and frame["mode"] == "dry-run"
            status = await backend.call("task_status", id=task.id)
            assert status["task_id"] == task.id
            hub.sessions.clear()
            try:
                await backend.call("observe")
            except ConnectionError:
                print("Freefall Hub: frame, task and offline checks passed")
            else:
                raise AssertionError("offline session accepted")


if __name__ == "__main__":
    asyncio.run(check())
