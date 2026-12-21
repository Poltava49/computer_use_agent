# Copyright 2026 Computer Use Agent contributors
import sys

import pytest

from computer_use_agent import window_cli


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["--pid", "0", "--window-index", "0", "--allow-selected-window"],
        ["--pid", "2", "--window-index", "64", "--allow-selected-window"],
        ["--pid", "2", "--window-index", "0"],
    ],
)
def test_invalid_selection_before_io(
    arguments: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "argv", ["window_cli", *arguments])
    with pytest.raises(SystemExit) as stopped:
        window_cli.main()
    assert stopped.value.code == 2  # noqa: PLR2004 -- argparse usage-error status.
    assert "Traceback" not in capsys.readouterr().err


def test_unsupported_platform_before_native_import(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio  # noqa: PLC0415 -- local execution fixture.

    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(OSError, match=r"^$"):
        asyncio.run(window_cli.launch(42, 0))


def test_cli_closes_reader_without_terminating_app(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio  # noqa: PLC0415 -- local execution fixture.
    from types import ModuleType  # noqa: PLC0415 -- native module fixture.

    calls: list[str] = []

    class Reader:
        def __init__(self, pid: int, index: int, *, consent: bool) -> None:
            assert pid == 42  # noqa: PLR2004 -- selected fake pid.
            assert index == 0
            assert consent
            calls.append("initialize")

        def close(self) -> None:
            calls.append("close")

    class Session:
        def __init__(self, reader: Reader) -> None:
            self.reader = reader

        async def close(self) -> None:
            self.reader.close()

    async def serve(_session: object) -> None:
        calls.append("serve")

    native = ModuleType("computer_use_agent.window_native")
    monkeypatch.setattr(native, "NativeWindowReader", Reader, raising=False)
    monkeypatch.setitem(sys.modules, "computer_use_agent.window_native", native)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(window_cli, "WindowSession", Session)
    monkeypatch.setattr(window_cli, "serve", serve)
    asyncio.run(window_cli.launch(42, 0))
    assert calls == ["initialize", "serve", "close"]


def test_cancelled_initialization_is_retained_and_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio  # noqa: PLC0415 -- local execution fixture.
    import threading  # noqa: PLC0415 -- deterministic worker gates.
    from types import ModuleType  # noqa: PLC0415 -- native module fixture.

    started, release = threading.Event(), threading.Event()
    closed: list[bool] = []

    class Reader:
        def __init__(self, _pid: int, _index: int, *, consent: bool) -> None:
            assert consent
            started.set()
            assert release.wait(5)

        def close(self) -> None:
            closed.append(True)

    native = ModuleType("computer_use_agent.window_native")
    monkeypatch.setattr(native, "NativeWindowReader", Reader, raising=False)
    monkeypatch.setitem(sys.modules, "computer_use_agent.window_native", native)
    monkeypatch.setattr(sys, "platform", "darwin")

    async def run() -> None:
        pending = asyncio.create_task(window_cli.launch(42, 0))
        assert await asyncio.to_thread(started.wait, 5)
        pending.cancel()
        await asyncio.sleep(0)
        pending.cancel()
        assert not pending.done()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await pending
        assert closed == [True]

    try:
        asyncio.run(run())
    finally:
        release.set()
