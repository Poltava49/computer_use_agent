# Copyright 2026 Computer Use Agent contributors

"""Track a single voice interaction without retaining speech or transcripts."""

import re
from collections.abc import Callable

_WAKE = re.compile(r"^\s*саманта(?=[,.:]|\s|$)")
_COMMAND = re.compile(r"\s*саманта(?:[,.:]\s*|\s+)открой\s+safari\s*")
_MAX_LENGTH = 256
_DURATION = 30.0


class VoiceCycle:
    """Process serialized events from the local voice controller."""

    def __init__(self, clock: Callable[[], float]) -> None:
        """Use the owner's monotonic clock for all phases of a turn."""
        self._clock = clock
        self._phase = "off"
        self._turn = 0
        self._deadline: float | None = None

    @property
    def phase(self) -> str:
        """Return the current phase."""
        return self._phase

    @property
    def turn(self) -> int:
        """Return the generation to attach to new adapter operations."""
        return self._turn

    @property
    def wave(self) -> str:
        """Expose visible waves only during capture and actual playback."""
        return {"listening": "listen", "speaking": "speak"}.get(self._phase, "hidden")

    def enable(self, *, microphone: bool, local: bool) -> bool:
        """Enter local wake detection only with both permissions."""
        self.tick()
        if self._phase != "off" or microphone is not True or local is not True:
            return False
        self._phase = "idle"
        return True

    def _reset(self, phase: str) -> None:
        self._turn += 1
        self._phase = phase
        self._deadline = None

    def disable(self) -> None:
        """Invalidate outstanding events including wake detections."""
        self._reset("off")

    def tick(self) -> None:
        """Expire a turn even when an adapter sends no further events."""
        if self._deadline is not None and self._clock() >= self._deadline:
            self._reset("idle")

    def _current(self, turn: int) -> bool:
        if type(turn) is not int or turn != self._turn:
            return False
        self.tick()
        return turn == self._turn

    def wake(self, turn: int, text: str) -> None:
        """Start capture after a standalone opening wake word."""
        if self._current(turn) and self._phase == "idle" and _WAKE.match(text.lower()):
            self._deadline = self._clock() + _DURATION
            self._phase = "listening"

    def end_capture(self, turn: int) -> None:
        """Hide waves while the recognizer finishes processing."""
        if self._current(turn) and self._phase == "listening":
            self._phase = "recognizing"

    def final(self, turn: int, text: str, *, allowed: bool) -> str | None:
        """Consume a complete utterance once and release only the approved command."""
        if not self._current(turn) or self._phase not in {"listening", "recognizing"}:
            return None
        if (
            allowed is True
            and 0 < len(text) <= _MAX_LENGTH
            and _COMMAND.fullmatch(text.lower())
        ):
            self._phase = "planning"
            return "открой Safari"
        self._reset("idle")
        return None

    def reply(self, turn: int) -> None:
        """Stage a reply without implying playback has begun."""
        if self._current(turn) and self._phase == "planning":
            self._phase = "pending"

    def play(self, turn: int) -> None:
        """Mark actual playback of a staged reply."""
        if self._current(turn) and self._phase == "pending":
            self._phase = "speaking"

    def finish(self, turn: int) -> None:
        """End the active turn on completion, cancellation or error."""
        if self._current(turn) and self._deadline is not None:
            self._reset("idle")
