#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/swift-cache
cache=$(cd -P build/swift-cache && pwd -P)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src=native/voice_trial
for mode in normal fast; do
    set --
    if [ "$mode" = fast ]; then set -- -D FAST_RESPONSE; fi
    swiftc "$@" -warnings-as-errors -module-cache-path "$cache" \
        "$src/FastResponse.swift" "$src/TrialPause.swift" "$src/TrialPlan.swift" \
        tests/native/voice_trial/GeneralEndpointChecks.swift -o "$tmp/checks"
    "$tmp/checks"
    printf '%s endpoint checks OK\n' "$mode"
done
