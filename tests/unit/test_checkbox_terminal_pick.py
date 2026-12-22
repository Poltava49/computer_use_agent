# Copyright 2026 Computer Use Agent contributors
import os
import select
import termios
import threading
from typing import cast

import pytest

from computer_use_agent.checkbox_catalog_native import CatalogEntry
from computer_use_agent.checkbox_review import ReviewError, ReviewPreview
from computer_use_agent.checkbox_review_cli import Terminal


def run_exchange(reply: bytes, *, queued: bytes = b'', confirm: bool = False) -> tuple[object, bytes]:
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
            if b'> ' in data:
                os.write(master, reply)

    thread = threading.Thread(target=respond)
    thread.start()
    try:
        with Terminal(os.dup(slave)) as terminal:
            try:
                if confirm:
                    result: object = terminal.exchange(
                        ReviewPreview('00000000-0000-4000-8000-000000000000', False, True),
                        0.5,
                        require_empty=True,
                    )
                else:
                    result = terminal.pick((CatalogEntry(0, True), CatalogEntry(1, None)), 0.5)
            except ReviewError as error:
                result = error
        assert termios.tcgetattr(slave) == original
        thread.join(1)
        assert not thread.is_alive()
        return result, b''.join(observed)
    finally:
        os.close(slave)
        os.close(master)


def test_pick_exact_and_private_prompt() -> None:
    result, prompt = run_exchange(b'PICK 1\n')
    assert result == 1
    assert b'checkbox' in prompt
    assert b'checked' not in prompt


@pytest.mark.parametrize('reply', [b'PICK 00\n', b' PICK 0\n', b'PICK +0\n', b'PICK 2\n', b'PICK 0\nMORE\n', b'PICK 0\ntail', b'PICK \xff\n'])
def test_pick_strict_reply(reply: bytes) -> None:
    result, _ = run_exchange(reply)
    assert isinstance(result, ReviewError)


@pytest.mark.parametrize('confirm', [False, True])
@pytest.mark.parametrize('queued', [b'PICK 0\n', b'tail'])
def test_queued_input_rejected_before_prompt(confirm: bool, queued: bytes) -> None:
    result, prompt = run_exchange(b'PICK 0\n', queued=queued, confirm=confirm)
    assert isinstance(result, ReviewError)
    assert b'> ' not in prompt


@pytest.mark.parametrize('entries', [(), [CatalogEntry(0, True)], (CatalogEntry(1, True),), (CatalogEntry(0, True),) * 9])
def test_invalid_catalog_before_io(entries: object, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_io(_fd: int) -> list[object]:
        pytest.fail('TTY accessed before catalog validation')
    monkeypatch.setattr(termios, 'tcgetattr', no_io)
    with pytest.raises(ReviewError):
        Terminal(-1).pick(cast(tuple[CatalogEntry, ...], entries), 1)
