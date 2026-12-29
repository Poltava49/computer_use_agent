#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
python3 tests/native/voice_trial/scroll_live_fixture_checks.py
