#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/observation-cache
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src=native/voice_trial
swiftc -warnings-as-errors -module-cache-path "$PWD/build/observation-cache" \
    "$src/BrowserDiagnostic.swift" "$src/BrowserObservation.swift" "$src/SystemUIContracts.swift" "$src/BrowserPlanner.swift" \
    "$src/TrialPlanner.swift" "$src/TrialPlan.swift" "$src/DraftPlan.swift" \
    tests/native/voice_trial/UIObservationChecks.swift -o "$tmp/checks"
"$tmp/checks"
