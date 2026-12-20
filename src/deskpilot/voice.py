"""Local, one-shot Mandarin audio input; no remote microphone access."""

import argparse
import asyncio
import json
from pathlib import Path

from .backends import Sandbox
from .flows import Runner, command, transcribe


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--audio", type=Path)
    source.add_argument("--mic", action="store_true")
    parser.add_argument("--pid", type=int)
    parser.add_argument("--target")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if bool(args.pid) != bool(args.target):
        parser.error("Specify both --pid and --target for native control")
    text = transcribe(args.model, args.audio)
    step = command(text, args.target)
    print(json.dumps({"transcript": text, "step": step}, ensure_ascii=False))
    if args.execute and "stop" not in step:
        if args.pid:
            from .native import Native

            backend = Native(args.pid)
        else:
            backend = Sandbox()
            backend.focused = True
        print(asyncio.run(Runner(backend).run([step])))


if __name__ == "__main__":
    main()
