#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/action-cache
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src=native/voice_trial
swiftc -warnings-as-errors -module-cache-path "$PWD/build/action-cache" \
    "$src/BrowserAction.swift" "$src/SystemUIBoundary.swift" "$src/BrowserObservation.swift" "$src/SystemUIContracts.swift" "$src/BrowserPlanner.swift" \
    "$src/BrowserDiagnostic.swift" "$src/TrialPlanner.swift" "$src/TrialPlan.swift" \
    "$src/DraftPlan.swift" "$src/WindowAction.swift" tests/native/voice_trial/UIActionChecks.swift \
    -o "$tmp/checks"
"$tmp/checks"
