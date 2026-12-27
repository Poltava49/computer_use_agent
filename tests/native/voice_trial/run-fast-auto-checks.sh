#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/swift-cache
cache=$(cd -P build/swift-cache && pwd -P)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src=native/voice_trial
swiftc -D FAST_RESPONSE -warnings-as-errors -module-cache-path "$cache" \
    "$src/TrialPlanner.swift" "$src/TrialPlan.swift" "$src/DraftPlan.swift" \
    "$src/AutoPlanner.swift" "$src/FastResponse.swift" \
    tests/native/voice_trial/FastAutoChecks.swift -o "$tmp/checks"
"$tmp/checks"
"$tmp/checks" --fast-response
