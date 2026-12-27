# Copyright 2026 Computer Use Agent contributors

import json

import pytest

from computer_use_agent.voice_trial import classify

PHRASE = "Саманта, открой Safari"


def frame(text: str, *, final: bool = True) -> bytes:
    return json.dumps({"text": text, "final": final}, ensure_ascii=False).encode()


@pytest.mark.parametrize(
    ("text", "final", "expected"),
    [
        (PHRASE, False, "listen"),
        ("привет", False, "hidden"),
        (PHRASE, True, "accepted"),
        ("Саманта, открой САФАРИ.", True, "accepted"),
        (PHRASE + "..", True, "rejected"),
        ("Саманта", True, "rejected"),
        ("", True, "rejected"),
        (PHRASE.ljust(256), True, "accepted"),
        (PHRASE.ljust(257), True, "rejected"),
    ],
)
def test_transcripts(text: str, *, final: bool, expected: str) -> None:
    assert classify(frame(text, final=final)) == expected


@pytest.mark.parametrize(
    "bad",
    [
        b'{"text":"","text":"x","final":true}',
        b'{"text":"","final":1}',
        b'{"text":"","final":true,"extra":null}',
        b'{"text":"","final":true}{}',
        b"\xff",
        b"[" * 4096,
    ],
)
def test_malformed_input(bad: bytes) -> None:
    assert classify(bad) == "rejected"


def test_byte_limit() -> None:
    assert classify(frame(PHRASE).ljust(4096)) == "accepted"
    assert classify(frame(PHRASE).ljust(4097)) == "rejected"
