#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/resident-cache
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src=native/voice_trial
compile() {
    swiftc "$@" -warnings-as-errors -module-cache-path "$PWD/build/resident-cache" \
        "$src/BrowserDiagnostic.swift" "$src/BrowserObservation.swift" "$src/SystemUIContracts.swift" "$src/BrowserPlanner.swift" \
        "$src/TrialPlanner.swift" "$src/TrialPlan.swift" "$src/DraftPlan.swift" \
        "$src/FastResponse.swift" "$src/AutoPlanner.swift" tests/native/voice_trial/BrowserPortChecks.swift -o "$tmp/checks"
    "$tmp/checks"
    "$tmp/checks" --fast-response
}
compile
compile -D FAST_RESPONSE
