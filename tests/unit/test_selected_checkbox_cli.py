# Copyright 2026 Computer Use Agent contributors
import sys

import pytest

from computer_use_agent import selected_checkbox_cli


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["--pid", "0", "--window-index", "0", "--allow-checkbox-write"],
        ["--pid", "2", "--window-index", "64", "--allow-checkbox-write"],
        ["--pid", "2", "--window-index", "0", "--checkbox-path", "0"],
        [
            "--pid",
            "2147483648",
            "--window-index",
            "0",
            "--checkbox-path",
            "0",
            "--allow-checkbox-write",
        ],
        [
            "--pid",
            "2",
            "--window-index",
            "0",
            "--checkbox-path",
            "0/16",
            "--allow-checkbox-write",
        ],
        [
            "--pid",
            "2",
            "--window-index",
            "0",
            "--checkbox-path",
            "0/0/0/0/0",
            "--allow-checkbox-write",
        ],
    ],
)
def test_invalid_selection_before_io(
    arguments: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "argv", ["selected_checkbox_cli", *arguments])
    with pytest.raises(SystemExit) as stopped:
        selected_checkbox_cli.main()
    assert stopped.value.code == 2  # noqa: PLR2004 -- argparse usage-error status.
    assert "Traceback" not in capsys.readouterr().err


def test_unsupported_platform_before_native_import(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio  # noqa: PLC0415 -- local execution fixture.

    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(OSError, match=r"^$"):
        asyncio.run(selected_checkbox_cli.launch(42, 0, (0,)))


def test_cli_closes_reader_without_terminating_app(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio  # noqa: PLC0415 -- local execution fixture.
    from types import ModuleType  # noqa: PLC0415 -- native module fixture.

    calls: list[str] = []

    class Reader:
        def __init__(
            self, pid: int, index: int, path: tuple[int, ...], *, consent: bool
        ) -> None:
            assert pid == 42  # noqa: PLR2004 -- selected fake pid.
            assert index == 0
            assert path == (0,)
            assert consent
            calls.append("initialize")

        def close(self) -> None:
            calls.append("close")

    class Selection:
        def __init__(self, reader: Reader, *, consent: bool) -> None:
            assert consent
            self.reader = reader

    class Session:
        def __init__(self, selection: Selection) -> None:
            self.reader = selection.reader
            self.session = object()

        async def close(self) -> None:
            self.reader.close()

    async def serve(_session: object) -> None:
        calls.append("serve")

    native = ModuleType("computer_use_agent.selected_checkbox_native")
    monkeypatch.setattr(native, "SelectedCheckboxNative", Reader, raising=False)
    monkeypatch.setitem(
        sys.modules, "computer_use_agent.selected_checkbox_native", native
    )
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(selected_checkbox_cli, "SelectedCheckboxSelection", Selection)
    monkeypatch.setattr(selected_checkbox_cli, "SelectedCheckboxSession", Session)
    monkeypatch.setattr(selected_checkbox_cli, "serve", serve)
    asyncio.run(selected_checkbox_cli.launch(42, 0, (0,)))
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
        def __init__(
            self, _pid: int, _index: int, _path: tuple[int, ...], *, consent: bool
        ) -> None:
            assert consent
            started.set()
            assert release.wait(5)

        def close(self) -> None:
            closed.append(True)

    native = ModuleType("computer_use_agent.selected_checkbox_native")
    monkeypatch.setattr(native, "SelectedCheckboxNative", Reader, raising=False)
    monkeypatch.setitem(
        sys.modules, "computer_use_agent.selected_checkbox_native", native
    )
    monkeypatch.setattr(sys, "platform", "darwin")

    async def run() -> None:
        pending = asyncio.create_task(selected_checkbox_cli.launch(42, 0, (0,)))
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


@pytest.mark.parametrize("path", ["", "/0", "0/", "-1", "0//1", "\uff10", "x"])
def test_invalid_path_never_launches(
    path: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "selected_checkbox_cli",
            "--pid",
            "1",
            "--window-index",
            "0",
            "--checkbox-path",
            path,
            "--allow-checkbox-write",
        ],
    )
    with pytest.raises(SystemExit) as stopped:
        selected_checkbox_cli.main()
    assert stopped.value.code == 2  # noqa: PLR2004 -- argparse usage-error status.
    assert capsys.readouterr().err == "invalid_local_arguments\n"


def test_valid_local_boundaries_and_safe_failure(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls: list[tuple[int, int, tuple[int, ...]]] = []

    async def launch(pid: int, index: int, path: tuple[int, ...]) -> None:
        calls.append((pid, index, path))
        message = "SECRET pid path title"
        raise OSError(message)

    monkeypatch.setattr(selected_checkbox_cli, "launch", launch)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "selected_checkbox_cli",
            "--pid",
            "2147483647",
            "--window-index",
            "63",
            "--checkbox-path",
            "0/15/0/15",
            "--allow-checkbox-write",
        ],
    )
    with pytest.raises(SystemExit) as stopped:
        selected_checkbox_cli.main()
    assert stopped.value.code == 1
    assert calls == [(2147483647, 63, (0, 15, 0, 15))]
    assert capsys.readouterr().err == "checkbox_session_unavailable\n"
