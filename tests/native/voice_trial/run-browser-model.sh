#!/bin/sh
set -eu
[ "$#" = 1 ] && [ "$1" = --model ] || exit 2
cd "$(dirname "$0")/../../.."
mkdir -p build/swift-cache
cache=$(cd -P build/swift-cache && pwd -P)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src=native/voice_trial
swiftc -warnings-as-errors -module-cache-path "$cache" \
    "$src/BrowserObservation.swift" "$src/BrowserPlanner.swift" "$src/TrialPlanner.swift" \
    "$src/TrialPlan.swift" "$src/DraftPlan.swift" tests/native/voice_trial/BrowserModelChecks.swift \
    -o "$tmp/checks"
"$tmp/checks"
