# Copyright 2026 Computer Use Agent contributors
import asyncio
import importlib
import signal
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING

import pytest

from computer_use_agent.checkbox_review import ReviewError
from computer_use_agent.window_contracts import WindowReadError

if TYPE_CHECKING:
    from collections.abc import Callable


_TWO_ATTEMPTS = 2


def fixture(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "fixtures"))
    return importlib.import_module("picker_stand")


def test_normal_eof_removes_handler(monkeypatch: pytest.MonkeyPatch) -> None:
    module = fixture(monkeypatch)
    calls: list[object] = []

    async def run() -> None:
        calls.append("EOF")

    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        monkeypatch.setattr(
            loop, "add_signal_handler", lambda sig, _fn: calls.append(sig)
        )
        monkeypatch.setattr(loop, "remove_signal_handler", calls.append)
        await module.supervised()

    monkeypatch.setattr(module, "run", run)
    asyncio.run(scenario())
    assert calls == [signal.SIGTERM, "EOF", signal.SIGTERM]


def test_repeated_signal_retains_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    module = fixture(monkeypatch)
    callbacks: list[Callable[[], None]] = []

    async def scenario() -> None:
        entered, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        finished: list[bool] = []

        async def run() -> None:
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                cleaning.set()
                await release.wait()
                finished.append(True)

        loop = asyncio.get_running_loop()
        monkeypatch.setattr(module, "run", run)
        monkeypatch.setattr(
            loop, "add_signal_handler", lambda _sig, fn: callbacks.append(fn)
        )
        monkeypatch.setattr(loop, "remove_signal_handler", lambda _sig: True)
        owner = asyncio.create_task(module.supervised())
        await entered.wait()
        callbacks[0]()
        await cleaning.wait()
        callbacks[0]()
        await asyncio.sleep(0)
        assert not owner.done()
        release.set()
        await owner
        assert finished == [True]

    asyncio.run(scenario())


def test_cleanup_failure_does_not_create_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = fixture(monkeypatch)
    marker = tmp_path / "picker.marker"

    async def fail(_pid: int, _index: int) -> None:
        message = "SECRET cleanup"
        raise RuntimeError(message)

    monkeypatch.setattr(
        module.sys, "argv", ["stand", "unused", str(marker), "fake", "42", "normal"]
    )
    monkeypatch.setattr(module.cli, "launch", fail)
    with pytest.raises(RuntimeError, match="SECRET cleanup"):
        asyncio.run(module.run())
    assert not marker.with_suffix(".closed").exists()


def test_expected_refusal_still_records_verified_closure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = fixture(monkeypatch)
    marker = tmp_path / "picker.marker"

    async def decline(_pid: int, _index: int) -> None:
        reason = "declined"
        await module.cli._close_current(None, [], [], [])  # noqa: SLF001 -- cleanup seam
        raise ReviewError(reason)

    monkeypatch.setattr(
        module.sys,
        "argv",
        ["stand", "unused", str(marker), "fake", "42", "normal"],
    )
    monkeypatch.setattr(module.cli, "launch", decline)
    with pytest.raises(ReviewError, match="declined"):
        asyncio.run(module.run())
    assert marker.with_suffix(".closed").is_file()


@pytest.mark.parametrize("error_type", [ReviewError, WindowReadError])
@pytest.mark.parametrize("mode", ["fake", "real"])
def test_typed_owner_cleanup_failure_never_marks_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error_type: type[Exception],
    mode: str,
) -> None:
    module = fixture(monkeypatch)
    marker = tmp_path / "picker.marker"

    async def close(*_args: object) -> None:
        # Failure after effect: refs are already zero, fd already closed.
        read_fd, write_fd = module.os.pipe()
        module.os.close(read_fd)
        module.os.close(write_fd)
        reason = "unsupported"
        raise error_type(reason)

    async def launch(_pid: int, _index: int) -> None:
        await module.cli._close_current(None, [], [], [])  # noqa: SLF001 -- cleanup seam

    monkeypatch.setattr(module.cli, "_close_current", close)
    monkeypatch.setattr(module.cli, "launch", launch)
    monkeypatch.setattr(
        module.sys,
        "argv",
        ["stand", "unused", str(marker), mode, "42", "normal"],
    )
    with pytest.raises(error_type, match="unsupported"):
        asyncio.run(module.run())
    assert not marker.with_suffix(".closed").exists()


@pytest.mark.parametrize("mode", ["fake", "real"])
@pytest.mark.parametrize("error_type", [ReviewError, WindowReadError])
def test_catalog_first_failure_cannot_be_erased_by_idempotent_close(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    error_type: type[Exception],
) -> None:
    module = fixture(monkeypatch)
    marker = tmp_path / "picker.marker"
    attempts: list[bool] = []

    def close(_self: object) -> None:
        attempts.append(True)
        if len(attempts) == 1:
            reason = "unsupported"
            raise error_type(reason)

    async def launch(_pid: int, _index: int) -> None:
        catalog = module.cli._catalog(42, 0)  # noqa: SLF001 -- fixture factory seam
        with pytest.raises(error_type, match="unsupported"):
            catalog.close()
        catalog.close()
        await module.cli._close_current(None, [], [], [])  # noqa: SLF001 -- cleanup seam

    monkeypatch.setattr(module.Catalog, "__init__", lambda *_args: None)
    monkeypatch.setattr(module.Catalog, "close", close)
    monkeypatch.setattr(module.cli, "launch", launch)
    monkeypatch.setattr(
        module.sys,
        "argv",
        ["stand", "unused", str(marker), mode, "42", "normal"],
    )
    asyncio.run(module.run())
    assert len(attempts) == _TWO_ATTEMPTS
    assert not marker.with_suffix(".closed").exists()
