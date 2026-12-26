#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/swift-cache
cache=$(cd -P build/swift-cache && pwd -P)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
check() {
    swiftc -warnings-as-errors -module-cache-path "$cache" \
        "native/voice_trial/$2.swift" "tests/native/voice_trial/$1.swift" -o "$tmp/$1"
    "$tmp/$1"
    echo "$1 OK"
}
check WindowInputChecks TrialPlan
check WindowPlanChecks WindowAction
check WindowActionChecks WindowAction
