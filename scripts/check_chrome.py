"""Read actual key/scroll effects in an isolated, disposable Chrome profile."""

import asyncio
import tempfile
import time
import subprocess
from pathlib import Path

from deskpilot.native import Native, NSWorkspace

PAGE = """<!doctype html><meta charset=utf-8><title>DeskPilot Probe</title>
<style>body{height:5000px}button{position:fixed;top:50px}</style>
<button>DP_READY</button><button style="position:absolute;top:4300px">DP_END</button>
<script>
const statusButton=document.querySelector("button");
let key=false, scrolled=false;
function report(){
 statusButton.textContent="DP_READY"+(key?"_KEY":"")+(scrolled?"_SCROLLED":"");
}
addEventListener("keydown",e=>{
 if(e.metaKey && e.code==="KeyA"){e.preventDefault();key=true;report()}
});
addEventListener("scroll",()=>{scrolled=scrollY>0; report()});
</script>"""


def check(pid):
    target = Native(pid)

    def status():
        return next(
            (
                e["title"]
                for _, e in target.scan().values()
                if e["role"] == "AXButton" and e["title"].startswith("DP_READY")
            ),
            "",
        )

    for _ in range(25):
        if status():
            break
        time.sleep(0.3)
    if not status():
        raise RuntimeError("Test page not accessible")

    def front():
        return NSWorkspace.sharedWorkspace().frontmostApplication().processIdentifier()

    before = front()
    if before == pid:
        raise RuntimeError("Expected background Chrome")
    target.input("press cmd+a")
    time.sleep(0.5)
    import ApplicationServices as ax
    from deskpilot.native import attr

    node, item = next(
        (n, e)
        for n, e in target.scan().values()
        if e["title"] == "DP_END" and e["role"] == "AXButton"
    )

    def position():
        ok, xy = ax.AXValueGetValue(
            attr(node, "Position"), ax.kAXValueCGPointType, None
        )
        assert ok
        return xy.y

    initial = position()
    asyncio.run(target.call("act", lines=["reveal #" + item["id"]]))
    for _ in range(12):
        time.sleep(0.25)
        if position() < initial and status() == "DP_READY_KEY_SCROLLED":
            break
    result = status()
    print("target Y:", initial, "->", position())
    print(
        "page:",
        result,
        "background:",
        before != pid,
        "foreground unchanged:",
        front() == before,
    )
    if result != "DP_READY_KEY_SCROLLED" or position() >= initial or front() != before:
        raise RuntimeError("Chrome did not move the target or foreground changed")


if __name__ == "__main__":
    previous = NSWorkspace.sharedWorkspace().frontmostApplication()
    with tempfile.TemporaryDirectory(prefix="dp-chrome-") as tmp:
        page = Path(tmp) / "probe.html"
        page.write_text(PAGE)
        proc = subprocess.Popen(
            [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "--user-data-dir=" + tmp + "/profile",
                "--no-first-run",
                "--window-size=800,600",
                "--window-position=40,50",
                "--no-default-browser-check",
                "--disable-background-networking",
                "--force-renderer-accessibility",
                page.as_uri(),
            ],
            stderr=subprocess.DEVNULL,
        )
        try:
            time.sleep(2)
            previous.activateWithOptions_(2)
            time.sleep(0.5)
            check(proc.pid)
        finally:
            proc.terminate()
            proc.wait(timeout=10)
