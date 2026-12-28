#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/system-cache
work=$(mktemp -d /private/tmp/cua164-boundary.XXXXXXXX)
trap 'rm -rf "$work"' EXIT
src=native/voice_trial
swiftc -warnings-as-errors -module-cache-path "$PWD/build/system-cache" \
    "$src/BrowserAction.swift" "$src/SystemUIBoundary.swift" \
    "$src/BrowserObservation.swift" "$src/SystemUIContracts.swift" \
    "$src/BrowserPlanner.swift" "$src/BrowserDiagnostic.swift" \
    "$src/TrialPlanner.swift" "$src/TrialPlan.swift" "$src/DraftPlan.swift" \
    "$src/WindowAction.swift" "$src/SystemUIGrantResult.swift" "$src/SystemUIAction.swift" \
    tests/native/voice_trial/SystemUIBoundaryExtendedChecks.swift -o "$work/checks"
"$work/checks"
