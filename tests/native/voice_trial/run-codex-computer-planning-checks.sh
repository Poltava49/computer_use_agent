#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
CONTRACT_ROOT=${SYSTEM_UI_SOURCE_ROOT:-$ROOT}
PLANNING_ROOT=${COMPUTER_PLANNING_SOURCE_ROOT:-$ROOT}
CHECK_DIR=$(mktemp -d "${TMPDIR:-/tmp}/cua-codex-computer.XXXXXX")
trap 'rm -rf "$CHECK_DIR"' EXIT HUP INT TERM
swiftc -warnings-as-errors -module-cache-path "$CHECK_DIR/module-cache" \
  "$CONTRACT_ROOT/native/voice_trial/BrowserDiagnostic.swift" \
  "$CONTRACT_ROOT/native/voice_trial/BrowserObservation.swift" \
  "$CONTRACT_ROOT/native/voice_trial/SystemUIContracts.swift" \
  "$PLANNING_ROOT/native/voice_trial/ComputerPlanning.swift" \
  "$ROOT/native/voice_trial/TrialPython.swift" \
  "$ROOT/native/voice_trial/CodexComputerPlanningPort.swift" \
  "$ROOT/tests/native/voice_trial/CodexComputerPlanningChecks.swift" \
  -o "$CHECK_DIR/checks"
"$CHECK_DIR/checks" "${TEST_PYTHON:-$(command -v python3)}"
