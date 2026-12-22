# Copyright 2026 Computer Use Agent contributors
"""Owned idle process double; no native windows or model access."""

import json
import os
import signal
import sys
from pathlib import Path

if __name__ == "__main__":
    state = Path(sys.argv[2])
    temporary = state.with_suffix(".initial")
    temporary.write_text(
        json.dumps(
            {
                "selected_checked": False,
                "sibling_checked": False,
                "selected_writes": 0,
                "sibling_writes": 0,
                "forbidden_actions": 0,
            }
        )
    )
    temporary.replace(state)
    state.with_suffix(".pid").write_text(str(os.getpid()))
    while True:
        signal.pause()
