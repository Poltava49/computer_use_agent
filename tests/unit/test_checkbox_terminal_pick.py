# Copyright 2026 Computer Use Agent contributors
import os
import select
import sys
import termios
import threading
from typing import cast

import pytest

from computer_use_agent.checkbox_catalog_native import CatalogEntry
from computer_use_agent.checkbox_review import ReviewError, ReviewPreview
from computer_use_agent.checkbox_review_cli import Terminal


def run_exchange(
    reply: bytes, *, queued: bytes = b"", confirm: bool = False
) -> tuple[object, bytes]:
    master, slave = os.openpty()
    original = termios.tcgetattr(slave)
    observed: list[bytes] = []
    if queued:
        os.write(master, queued)

    def respond() -> None:
        ready, _, _ = select.select([master], [], [], 0.3)
        if ready:
            data = os.read(master, 4096)
            observed.append(data)
            if b"> " in data:
                os.write(master, reply)

    thread = threading.Thread(target=respond)
    thread.start()
    try:
        with Terminal(os.dup(slave)) as terminal:
            try:
                if confirm:
                    result: object = terminal.exchange(
                        ReviewPreview(
                            "00000000-0000-4000-8000-000000000000",
                            checked=False,
                            writable=True,
                        ),
                        0.5,
                        require_empty=True,
                    )
                else:
                    result = terminal.pick(
                        (CatalogEntry(0, enabled=True), CatalogEntry(1, None)), 0.5
                    )
            except ReviewError as error:
                result = error
        restored = termios.tcgetattr(slave)
        # Darwin may set PENDIN, a kernel retyping status, after ICANON changes.
        if sys.platform == "darwin":
            restored[3] &= ~termios.PENDIN
            original[3] &= ~termios.PENDIN
        assert restored == original
        thread.join(1)
        assert not thread.is_alive()
        return result, b"".join(observed)
    finally:
        os.close(slave)
        os.close(master)


def test_pick_exact_and_private_prompt() -> None:
    result, prompt = run_exchange(b"PICK 1\n")
    assert result == 1
    assert b"checkbox" in prompt
    assert b"checked" not in prompt


@pytest.mark.parametrize(
    "reply",
    [
        b"PICK 00\n",
        b" PICK 0\n",
        b"PICK +0\n",
        b"PICK 2\n",
        b"PICK 0\nMORE\n",
        b"PICK 0\ntail",
        b"PICK \xff\n",
    ],
)
def test_pick_strict_reply(reply: bytes) -> None:
    result, _ = run_exchange(reply)
    assert isinstance(result, ReviewError)


@pytest.mark.parametrize("confirm", [False, True])
@pytest.mark.parametrize("queued", [b"PICK 0\n", b"tail"])
def test_queued_input_rejected_before_prompt(*, confirm: bool, queued: bytes) -> None:
    result, prompt = run_exchange(b"PICK 0\n", queued=queued, confirm=confirm)
    assert isinstance(result, ReviewError)
    assert b"> " not in prompt


@pytest.mark.parametrize(
    "entries",
    [
        (),
        [CatalogEntry(0, enabled=True)],
        (CatalogEntry(1, enabled=True),),
        (CatalogEntry(0, enabled=True),) * 9,
    ],
)
def test_invalid_catalog_before_io(
    entries: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_io(_fd: int) -> list[object]:
        pytest.fail("TTY accessed before catalog validation")

    monkeypatch.setattr(termios, "tcgetattr", no_io)
    with pytest.raises(ReviewError):
        Terminal(-1).pick(cast("tuple[CatalogEntry, ...]", entries), 1)


@pytest.mark.parametrize("restore_fails", [False, True])
def test_restore_and_deadline_block_return(
    monkeypatch: pytest.MonkeyPatch, *, restore_fails: bool
) -> None:
    import time  # noqa: PLC0415 -- patch the shared standard-library module locally.

    now = [0.0]
    attrs = [0, 0, 0, termios.ICANON | termios.ECHO, 0, 0, [0] * 32]
    restored: list[bool] = []
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    monkeypatch.setattr(termios, "tcgetattr", lambda _fd: attrs)

    def set_attrs(_fd: int, _when: int, value: list[object]) -> None:
        if value is attrs:
            restored.append(True)
            if restore_fails:
                message = "restore failed"
                raise OSError(message)
            now[0] = 1.0

    monkeypatch.setattr(termios, "tcsetattr", set_attrs)
    monkeypatch.setattr(
        os, "read", lambda *_args: (_ for _ in ()).throw(BlockingIOError())
    )
    monkeypatch.setattr(Terminal, "_read_reply", lambda *_args: "PICK 0")
    with pytest.raises(OSError if restore_fails else ReviewError):
        Terminal(-1).pick((CatalogEntry(0, enabled=True),), 1.0)
    assert restored == [True]
