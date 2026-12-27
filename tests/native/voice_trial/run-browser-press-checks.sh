#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/swift-cache
cache=$(cd -P build/swift-cache && pwd -P)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src=native/voice_trial
swiftc -warnings-as-errors -module-cache-path "$cache" \
    "$src/BrowserAction.swift" "$src/BrowserObservation.swift" "$src/BrowserPanel.swift" \
    "$src/BrowserPlanner.swift" "$src/TrialPlanner.swift" "$src/TrialPlan.swift" \
    "$src/DraftPlan.swift" "$src/WindowAction.swift" "$src/FastResponse.swift" \
    tests/native/voice_trial/BrowserProviderChecks.swift tests/native/voice_trial/BrowserPressChecks.swift -o "$tmp/checks"
touch "$tmp/local page.html"
"$tmp/checks" "$tmp/local page.html"
python3 tests/native/voice_trial/voice_entry_checks.py
