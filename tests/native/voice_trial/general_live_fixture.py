# Copyright 2026 Computer Use Agent contributors
"""Create inert, synthetic interfaces without opening applications."""

import argparse
import json
import sys
import unicodedata
from html import escape
from pathlib import Path
from typing import Never

LABEL_POINTS = 64
LABEL_BYTES = 256
INVALID = "fixture_invalid_input"


def _label(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError(INVALID)  # noqa: TRY004 - The accepted API closes invalid input to ValueError.
    cleaned = value.strip()
    try:
        size = len(cleaned.encode("utf-8"))
    except UnicodeEncodeError:
        raise ValueError(INVALID) from None
    if (
        not cleaned
        or len(cleaned) > LABEL_POINTS
        or size > LABEL_BYTES
        or any(unicodedata.category(char) == "Cc" for char in cleaned)
    ):
        raise ValueError(INVALID)
    return cleaned


def render(first: str, second: str, *, reverse: bool) -> tuple[str, str]:
    """Return HTML and native configuration; labels remain inert data."""
    first, second = _label(first), _label(second)
    if not isinstance(reverse, bool) or first.casefold() == second.casefold():
        raise ValueError(INVALID)
    rows = [("first", first), ("second", second)]
    if reverse:
        rows.reverse()
    controls = "\n".join(
        f'<div><input id="{identifier}" type="checkbox" '
        f'aria-label="{escape(name, quote=True)}">'
        f'<label for="{identifier}">{escape(name)}</label></div>'
        for identifier, name in rows
    )
    page = (
        '<!doctype html>\n<html lang="ru"><head><meta charset="utf-8">\n'
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; form-action 'none'; base-uri 'none'\">\n"
        "<title>Локальная проверка Саманты</title></head><body>\n"
        "<h1>Измените один флажок</h1>\n" + controls + "\n</body></html>\n"
    )
    config = (
        json.dumps(
            {"first": first, "second": second, "reverse": reverse}, ensure_ascii=False
        )
        + "\n"
    )
    return page, config


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        raise ValueError(INVALID)


def _cleanup(files: list[Path], directory: Path) -> None:
    failures: list[OSError] = []
    for path in reversed(files):
        try:
            path.unlink()
        except OSError as error:
            failures.append(error)
    try:
        directory.rmdir()
    except OSError as error:
        failures.append(error)
    if failures:
        # Preserve unexpected paths; the CLI still reports a closed failure.
        raise failures[0]


def _create(directory: Path, page: str, config: str) -> None:
    directory.mkdir(mode=0o700)
    created: list[Path] = []
    try:
        for name, content in (("page.html", page), ("native.json", config)):
            path = directory / name
            with path.open("x", encoding="utf-8") as target:
                created.append(path)
                target.write(content)
    except (OSError, ValueError, KeyboardInterrupt, SystemExit):
        _cleanup(created, directory)
        raise


def main(argv: list[str] | None = None) -> int:
    """Write only a new owned directory and publish no input values."""
    parser = _Parser(add_help=False)
    parser.add_argument("--first", required=True)
    parser.add_argument("--second", required=True)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    try:
        args = parser.parse_args(argv)
        page, config = render(args.first, args.second, reverse=args.reverse)
        _create(args.output, page, config)
    except (OSError, ValueError, KeyboardInterrupt, SystemExit):
        # Catchable operator interruption still closes the owned-write attempt.
        sys.stderr.write(INVALID + "\n")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
