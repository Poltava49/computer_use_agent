# Copyright 2026 Computer Use Agent contributors

"""One fixed synthetic child: explicit readiness and release, never sleeps."""

import os
import sys

_EARLY_EXIT = 7
_ARGUMENTS = 4
_MIN_FD = 3
_MAX_FD = 2**31 - 1


def descriptor(value: str) -> int:
    if not value.isascii() or not value.isdecimal() or value != str(int(value)):
        raise ValueError
    result = int(value)
    if not _MIN_FD <= result <= _MAX_FD:
        raise ValueError
    return result


def execute() -> tuple[int, int, int]:
    if len(sys.argv) != _ARGUMENTS or sys.argv[1] not in {
        "early_exit",
        "hold_no_prompt",
    }:
        raise ValueError
    control, status = descriptor(sys.argv[2]), descriptor(sys.argv[3])
    if control == status:
        raise ValueError
    return control, status, _EARLY_EXIT if sys.argv[1] == "early_exit" else 0


def main() -> None:
    control = status = None
    code = 2
    try:
        control, status, code = execute()
        valid = os.write(status, b"R") == 1 and os.read(control, 1) == b"G"
        if valid and code == _EARLY_EXIT:
            valid = os.write(2, b"startup_fixture\n") == len(b"startup_fixture\n")
        if not valid:
            code = 2
    except (OSError, ValueError):
        code = 2
    finally:
        for fd in (control, status):
            if fd is not None:
                os.close(fd)
    raise SystemExit(code)


if __name__ == "__main__":
    main()
