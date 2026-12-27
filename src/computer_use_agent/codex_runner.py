# Copyright 2026 Computer Use Agent contributors
"""Bounded private stdin/stdout IPC for the bundled Codex provider."""

import argparse
import json
import os
import selectors
import signal
import sys
import threading
import time
from pathlib import Path
from types import FrameType

from computer_use_agent.codex_events import CodexEventDecoder, strict_json
from computer_use_agent.codex_transport import MAX_FRAME, CodexRequest, run_codex


def _read_frame(cancel: threading.Event) -> bytes:
    data = bytearray()
    descriptor = sys.stdin.fileno()
    os.set_blocking(descriptor, False)
    deadline = time.monotonic() + 10
    with selectors.DefaultSelector() as selector:
        selector.register(descriptor, selectors.EVENT_READ)
        while not cancel.is_set() and time.monotonic() < deadline:
            if not selector.select(0.05):
                continue
            chunk = os.read(descriptor, 4096)
            if not chunk:
                return bytes(data)
            data.extend(chunk)
            if len(data) > MAX_FRAME:
                break
    message = "Invalid frame"
    raise ValueError(message)


def _write_reply(reply: dict[str, object]) -> bool:
    data = (json.dumps(reply, ensure_ascii=False) + "\n").encode()
    descriptor = sys.stdout.fileno()
    os.set_blocking(descriptor, False)
    position = 0
    deadline = time.monotonic() + 1
    with selectors.DefaultSelector() as selector:
        selector.register(descriptor, selectors.EVENT_WRITE)
        while position < len(data) and time.monotonic() < deadline:
            if selector.select(0.05):
                try:
                    position += os.write(descriptor, data[position : position + 4096])
                except BlockingIOError:
                    continue
    return position == len(data)


def main() -> int:
    """Handle exactly one request without logging private input."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--codex", type=Path, required=True)
    args = parser.parse_args()
    cancelled = threading.Event()

    def stop(_signal: int, _frame: FrameType | None) -> None:
        cancelled.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        frame = strict_json(_read_frame(cancelled))
        request = CodexRequest.from_dict(frame)
        reply = run_codex(request, codex=args.codex, cancel=cancelled.is_set)
    except (OSError, ValueError, RecursionError):
        decoder = CodexEventDecoder()
        decoder.abort("cancelled" if cancelled.is_set() else "invalid_input")
        reply = decoder.finish(1)
    try:
        return 0 if _write_reply(reply) else 1
    except OSError:
        return 1
