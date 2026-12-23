# Copyright 2026 Computer Use Agent contributors
"""Local prompt and receipt parsing must not authorize an ambiguous target."""

import json
import runpy
from pathlib import Path
from uuid import uuid4

import pytest

_BUFFER_LIMIT = 4097
_SCRIPT = Path(__file__).parents[1] / "manual/window_picker_smoke.py"


def encoded(value: object, command: str) -> bytes:
    return (
        json.dumps(value, ensure_ascii=True) + "\r\nReply " + command + "\r\n> "
    ).encode()


def test_ordinal_uses_control_receipt_not_ambiguous_label() -> None:
    reply = runpy.run_path(str(_SCRIPT))["reply"]
    value = [{"index": 0, "label": "Same"}, {"index": 1, "label": "Same"}]
    assert reply(encoded(value, "APP N"), "APP", 1) == b"APP 1\n"


@pytest.mark.parametrize(
    ("value", "phase", "index"),
    [
        ([{"index": 0, "label": "A"}], "APP", 1),
        ([{"index": True, "label": "A"}], "APP", 0),
        ([{"index": 1, "label": "A"}], "APP", 0),
        ([{"index": 0, "label": "A", "pid": 1}], "APP", 0),
        ([{"index": 0, "label": ""}], "APP", 0),
        ([{"index": 0, "label": "A"}, {"index": 1, "label": "B"}], "WINDOW", 0),
        ([], "APP", 0),
    ],
)
def test_ambiguous_or_malformed_entries_refused(
    value: object, phase: str, index: int
) -> None:
    reply = runpy.run_path(str(_SCRIPT))["reply"]
    with pytest.raises(ValueError, match="native_picker_validation_failed"):
        reply(encoded(value, phase + " N"), phase, index)


def test_confirm_requires_current_canonical_uuid() -> None:
    reply = runpy.run_path(str(_SCRIPT))["reply"]
    challenge = str(uuid4())
    value = {"label": "Window", "challenge": challenge}
    assert (
        reply(encoded(value, "CONFIRM " + challenge), "CONFIRM")
        == ("CONFIRM " + challenge + "\n").encode()
    )
    for wrong in (str(uuid4()), challenge.upper(), "bad"):
        with pytest.raises(ValueError, match="native_picker_validation_failed"):
            reply(encoded(value, "CONFIRM " + wrong), "CONFIRM")


@pytest.mark.parametrize(
    "raw",
    [
        b'[{"index":0,"index":1,"label":"A"}]\nReply APP N\n> ',
        b"[]\nReply WINDOW N\n> ",
        b"[]\x1b\nReply APP N\n> ",
        b"x" * 32769,
        b"not json\nReply APP N\n> ",
    ],
)
def test_untrusted_prompt_framing_refused(raw: bytes) -> None:
    with pytest.raises(ValueError, match="native_picker_validation_failed"):
        runpy.run_path(str(_SCRIPT))["reply"](raw, "APP", 0)


def test_negative_or_bool_control_ordinal_refused(tmp_path: Path) -> None:
    own = runpy.run_path(str(_SCRIPT))["own_index"]
    path = tmp_path / "receipt"
    for index in (-1, 32, True):
        path.with_suffix(".app").write_text(json.dumps({"index": index}))
        with pytest.raises(ValueError, match="native_picker_validation_failed"):
            own(path)


def test_cleanup_receipt_requires_strict_scalars_and_closed_marker(
    tmp_path: Path,
) -> None:
    receipt = runpy.run_path(str(_SCRIPT))["receipt"]
    path = tmp_path / "receipt"
    value = {
        "own_app_guard": True,
        "create_calls": 1,
        "forbidden_calls": 0,
        "owners_closed": True,
        "tty_closed": True,
        "fds_closed": True,
        "fd_count": 2,
        "exit_code": 0,
    }
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError, match="native_picker_validation_failed"):
        receipt(path, serving=True, code=0)
    path.with_suffix(".closed").touch()
    receipt(path, serving=True, code=0)
    for key, bad in (
        ("owners_closed", False),
        ("create_calls", True),
        ("fds_closed", False),
    ):
        changed = dict(value)
        changed[key] = bad
        path.write_text(json.dumps(changed))
        with pytest.raises(ValueError, match="native_picker_validation_failed"):
            receipt(path, serving=True, code=0)


def test_error_pipe_keeps_only_memory_and_drains() -> None:
    error_pipe = runpy.run_path(str(_SCRIPT))["error_pipe"]
    with error_pipe() as (writer, output):
        writer.write("safe_code\n")
        writer.flush()
    assert output == b"safe_code\n"


def test_error_pipe_overflow_is_failure() -> None:
    error_pipe = runpy.run_path(str(_SCRIPT))["error_pipe"]
    captured: list[bytearray] = []

    def overflow() -> None:
        with error_pipe() as (writer, output):
            captured.append(output)
            writer.write("x" * 8192)
            writer.flush()

    with pytest.raises(ValueError, match="native_picker_validation_failed"):
        overflow()
    assert len(captured[0]) == _BUFFER_LIMIT
