# Copyright 2026 Computer Use Agent contributors
"""Check only owned fixture data and mocked commands, never launch UI."""

import contextlib
import importlib.util
import io
import json
import runpy
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Protocol, cast, override
from unittest.mock import patch

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import TextIO

ROOT = Path(__file__).resolve().parents[3]
DIRECTORY = ROOT / "tests/native/voice_trial"
GENERATOR = DIRECTORY / "general_live_fixture.py"
ERROR = "fixture_invalid_input\n"
BUILD_ERROR = "fixture_build_failed\n"
CLI_TIMEOUT = 10
COMPILER_TIMEOUT = 120
COMMAND_TIMEOUT = 15
INVALID_EXIT = 2
CONTROL_COUNT = 2


class Renderer(Protocol):
    def __call__(
        self, first: str, second: str, *, reverse: bool
    ) -> tuple[str, str]: ...


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.inputs: list[dict[str, str | None]] = []
        self.labels: list[tuple[str | None, str]] = []
        self.current: str | None = None
        self.content = ""
        self.tags: set[str] = set()
        self.csp: str | None = None

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.add(tag)
        attributes = dict(attrs)
        assert not {"src", "href", "action", "formaction"}.intersection(attributes)
        if tag == "input":
            self.inputs.append(attributes)
        if tag == "label":
            self.current = attributes.get("for")
            self.content = ""
        if (
            tag == "meta"
            and (attributes.get("http-equiv") or "").lower()
            == "content-security-policy"
        ):
            self.csp = attributes.get("content")

    @override
    def handle_data(self, data: str) -> None:
        if self.current is not None:
            self.content += data

    @override
    def handle_endtag(self, tag: str) -> None:
        if tag == "label":
            self.labels.append((self.current, self.content))
            self.current = None


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def command(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        arguments, capture_output=True, text=True, timeout=CLI_TIMEOUT, check=False
    )


def cli(
    first: str, second: str, output: Path, *, reverse: bool = False
) -> subprocess.CompletedProcess[str]:
    args = [
        sys.executable,
        "-I",
        "-B",
        str(GENERATOR),
        "--first",
        first,
        "--second",
        second,
        "--output",
        str(output),
    ]
    if reverse:
        args.append("--reverse")
    return command(args)


def renderer_checks(render: Renderer) -> None:
    first, second = 'Новая "<script>& подпись', "Второй независимый элемент"
    for reverse in [False, True]:
        page, native = render("  " + first + "  ", second, reverse=reverse)
        assert json.loads(native) == {
            "first": first,
            "second": second,
            "reverse": reverse,
        }
        parsed = Page()
        parsed.feed(page)
        assert not parsed.tags.intersection(
            {"script", "form", "iframe", "link", "a", "img", "object", "embed"}
        )
        assert parsed.csp is not None
        directives = {part.strip() for part in parsed.csp.split(";") if part.strip()}
        assert directives == {
            "default-src 'none'",
            "form-action 'none'",
            "base-uri 'none'",
        }
        assert len(parsed.inputs) == CONTROL_COUNT
        identities = [item.get("id") for item in parsed.inputs]
        assert None not in identities
        assert len(set(identities)) == CONTROL_COUNT
        assert all(
            item.get("type") == "checkbox" and "checked" not in item
            for item in parsed.inputs
        )
        assert [item[0] for item in parsed.labels] == identities
        assert [item[1] for item in parsed.labels] == (
            [second, first] if reverse else [first, second]
        )
    render("🙂" * 64, "другое", reverse=False)
    for bad in ["", " ", "x" * 65, "🙂" * 65, "e" + "\u0301" * 64, "before\x00after"]:
        try:
            render(bad, "другое", reverse=False)
        except ValueError:
            pass
        else:
            msg = "Invalid fixture label accepted"
            raise AssertionError(msg)
    for first_bad, second_bad in [
        ("Straße", "STRASSE"),
        (" \u0422\u0415\u041a\u0421\u0422 ", "текст"),
    ]:
        try:
            render(first_bad, second_bad, reverse=False)
        except ValueError:
            pass
        else:
            msg = "Casefold duplicate accepted"
            raise AssertionError(msg)
    try:
        render("first", "second", reverse=cast("bool", 1))
    except ValueError:
        pass
    else:
        msg = "Non-boolean reverse accepted"
        raise AssertionError(msg)


def cli_checks(folder: Path) -> None:
    output = folder / "new output"
    result = cli("Новая цель", "Новый сосед", output, reverse=True)
    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""
    assert {p.name for p in output.iterdir()} == {"page.html", "native.json"}
    before = {p.name: p.read_bytes() for p in output.iterdir()}
    result = cli("PRIVATE_SYNTHETIC_CANARY", "second", output)
    assert result.returncode == INVALID_EXIT
    assert result.stdout == ""
    assert result.stderr == ERROR
    assert {p.name: p.read_bytes() for p in output.iterdir()} == before
    existing = folder / "existing file"
    existing.write_bytes(b"unchanged")
    link = folder / "own symlink"
    link.symlink_to(output, target_is_directory=True)
    for target in [existing, link, folder / "missing parent" / "new"]:
        result = cli("first", "second", target)
        assert result.returncode == INVALID_EXIT
        assert result.stdout == ""
        assert result.stderr == ERROR
    assert existing.read_bytes() == b"unchanged"
    assert {p.name: p.read_bytes() for p in output.iterdir()} == before
    for first, second in [
        (" ", "second"),
        ("Same", "same"),
        ("bad\x01middle", "second"),
    ]:
        result = cli(first, second, folder / "invalid output")
        assert result.returncode == INVALID_EXIT
        assert result.stdout == ""
        assert result.stderr == ERROR
        assert not (folder / "invalid output").exists()


def partial_write_check(folder: Path) -> None:
    output = folder / "partial"
    original = Path.open

    def opened(path: Path, mode: str = "r", *, encoding: str | None = None) -> "TextIO":
        if path.name == "native.json":
            msg = "PRIVATE_SYNTHETIC_IO_CANARY"
            raise OSError(msg)
        return cast("TextIO", original(path, mode, encoding=encoding))

    stdout, stderr = io.StringIO(), io.StringIO()
    args = [
        str(GENERATOR),
        "--first",
        "first",
        "--second",
        "second",
        "--output",
        str(output),
    ]
    with (
        patch.object(sys, "argv", args),
        patch.object(Path, "open", opened),
        contextlib.redirect_stdout(stdout),
        contextlib.redirect_stderr(stderr),
    ):
        try:
            runpy.run_path(str(GENERATOR), run_name="__main__")
        except SystemExit as error:
            exit_code = error.code
        else:
            msg = "Partial write failure not reported"
            raise AssertionError(msg)
    assert exit_code == INVALID_EXIT
    assert stdout.getvalue() == ""
    assert stderr.getvalue() == ERROR
    assert not output.exists()


def builder_checks(folder: Path) -> None:
    builder = load("owned_general_live_builder", DIRECTORY / "general_live_build.py")
    main = cast("Callable[[list[str]], int]", builder.main)
    for failure in [0, 1, 2, 3]:
        output = folder / f"owned {failure}.app"
        commands: list[tuple[list[str], int]] = []

        def run(
            arguments: list[str],
            *,
            check: bool,
            timeout: int,
            stdout: int,
            stderr: int,
            _commands: list[tuple[list[str], int]] = commands,
            _failure: int = failure,
        ) -> subprocess.CompletedProcess[bytes]:
            assert check
            assert stdout == subprocess.DEVNULL
            assert stderr == subprocess.DEVNULL
            _commands.append((arguments, timeout))
            if len(_commands) == _failure:
                raise subprocess.CalledProcessError(
                    1, arguments, b"PRIVATE_CANARY", b"PRIVATE_CANARY"
                )
            if arguments[0] == "/usr/bin/swiftc":
                Path(arguments[-1]).write_bytes(b"owned fake executable")
            return subprocess.CompletedProcess(arguments, 0, b"", b"")

        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.object(builder.subprocess, "run", run),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            status = main([str(output)])
        assert stdout.getvalue() == ""
        if failure:
            assert status == INVALID_EXIT
            assert stderr.getvalue() == BUILD_ERROR
            assert not output.exists()
            assert len(commands) == failure
        else:
            assert status == 0
            assert stderr.getvalue() == ""
            assert [timeout for _, timeout in commands] == [
                COMPILER_TIMEOUT,
                COMMAND_TIMEOUT,
                COMMAND_TIMEOUT,
            ]
            assert commands[1][0] == [
                "/usr/bin/codesign",
                "--sign",
                "-",
                "--timestamp=none",
                str(output),
            ]
            assert commands[2][0] == [
                "/usr/bin/codesign",
                "--verify",
                "--deep",
                "--strict",
                str(output),
            ]
            before = {
                str(p.relative_to(output)): p.read_bytes()
                for p in output.rglob("*")
                if p.is_file()
            }
            commands.clear()
            with (
                patch.object(builder.subprocess, "run", run),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                assert main([str(output)]) == INVALID_EXIT
            assert not commands
            assert {
                str(p.relative_to(output)): p.read_bytes()
                for p in output.rglob("*")
                if p.is_file()
            } == before


def interrupt_checks(folder: Path) -> None:
    renderer = load("owned_interrupt_renderer", GENERATOR)
    builder = load("owned_interrupt_builder", DIRECTORY / "general_live_build.py")
    sibling = folder / "interrupt sibling"
    sibling.write_bytes(b"unchanged")
    original = Path.open
    observed: list[tuple[int | None, str | None, str, str, bool]] = []
    for kind in ["renderer", "builder"]:
        output = folder / ("interrupt.app" if kind == "builder" else "interrupt data")
        stdout, stderr = io.StringIO(), io.StringIO()
        status: int | None = None
        escaped: str | None = None

        def opened(
            path: Path, mode: str = "r", *, encoding: str | None = None
        ) -> "TextIO":
            if path.name == "native.json":
                raise KeyboardInterrupt
            return cast("TextIO", original(path, mode, encoding=encoding))

        try:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                if kind == "renderer":
                    main = cast("Callable[[list[str]], int]", renderer.main)
                    with patch.object(Path, "open", opened):
                        status = main(
                            [
                                "--first",
                                "first",
                                "--second",
                                "second",
                                "--output",
                                str(output),
                            ]
                        )
                else:
                    main = cast("Callable[[list[str]], int]", builder.main)
                    with patch.object(
                        builder.subprocess, "run", side_effect=KeyboardInterrupt
                    ):
                        status = main([str(output)])
        except (KeyboardInterrupt, SystemExit) as error:
            escaped = type(error).__name__
        observed.append(
            (status, escaped, stdout.getvalue(), stderr.getvalue(), output.exists())
        )
    assert sibling.read_bytes() == b"unchanged"
    assert observed == [
        (INVALID_EXIT, None, "", ERROR, False),
        (INVALID_EXIT, None, "", BUILD_ERROR, False),
    ]


def main() -> None:
    module = load("owned_general_live_renderer", GENERATOR)
    renderer_checks(cast("Renderer", module.render))
    with tempfile.TemporaryDirectory(prefix="general fixture own ") as temporary:
        folder = Path(temporary)
        cli_checks(folder)
        partial_write_check(folder)
        builder_checks(folder)
        interrupt_checks(folder)
    sys.stdout.write("General live fixture synthetic checks OK\n")


if __name__ == "__main__":
    main()
