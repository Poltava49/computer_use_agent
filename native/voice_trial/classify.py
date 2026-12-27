# Copyright 2026 Computer Use Agent contributors

"""Run the bundled local classifier with the isolated interpreter."""

# ruff: noqa: INP001

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from computer_use_agent.voice_trial import main

if __name__ == "__main__":
    main()
