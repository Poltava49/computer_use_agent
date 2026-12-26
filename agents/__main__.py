# Copyright 2026 Computer Use Agent contributors

"""Read one JSON evidence file and emit a machine-readable verdict."""

import json
import sys
from pathlib import Path

from agents import evaluate


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        message = "Duplicate field"
        raise ValueError(message)
    return result


def main(args: list[str] | None = None) -> int:
    """Fail closed without echoing paths or submitted data."""
    try:
        role, filename = sys.argv[1:] if args is None else args
        contents = Path(filename).read_text(encoding="utf-8")
        data = json.loads(contents, object_pairs_hook=_unique)
    except (OSError, ValueError, RecursionError, KeyboardInterrupt):
        result: dict[str, object] = {"ok": False, "error": "Invalid arguments or input"}
    else:
        try:
            result = evaluate(role, data)
        except ValueError as exc:
            result = {"ok": False, "error": str(exc)}
    sys.stdout.write(json.dumps(result) + "\n")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
