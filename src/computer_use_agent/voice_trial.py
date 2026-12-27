# Copyright 2026 Computer Use Agent contributors

"""Classify a bounded local transcript without logging it."""

import json
import re
import sys
import time

from computer_use_agent.voice_cycle import VoiceCycle

_MAX_BYTES = 4096
_MAX_TEXT = 256
_SAFARI = re.compile(r"\bсафари\b", re.IGNORECASE)  # noqa: RUF001 — spoken Russian.


def _unique(items: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(items)
    if len(result) != len(items):
        message = "Duplicate key"
        raise ValueError(message)
    return result


def classify(data: bytes) -> str:
    """Return one of four closed results from one bounded JSON frame."""
    if len(data) > _MAX_BYTES:
        return "rejected"
    try:
        event = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        return "rejected"
    if type(event) is not dict or set(event) != {"text", "final"}:
        return "rejected"
    text, final = event["text"], event["final"]
    if type(text) is not str or len(text) > _MAX_TEXT or type(final) is not bool:
        return "rejected"
    if final:
        text = _SAFARI.sub("Safari", text.rstrip().removesuffix("."))
    cycle = VoiceCycle(time.monotonic)
    cycle.enable(microphone=True, local=True)
    turn = cycle.turn
    cycle.wake(turn, text)
    if final:
        return "accepted" if cycle.final(turn, text, allowed=True) else "rejected"
    return cycle.wave


def main() -> None:
    """Return a single closed result on stdout."""
    sys.stdout.write(classify(sys.stdin.buffer.read(_MAX_BYTES + 1)) + "\n")


if __name__ == "__main__":
    main()
