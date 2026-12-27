#!/bin/sh
set -eu
[ "${1:-}" = --model ] || exit 2
shift
diagnose=0
if [ "${1:-}" = --diagnose ]; then diagnose=1; shift; fi
if [ "$#" -ne 0 ]; then
    [ "$#" -eq 2 ] && [ "$1" = --holdout ] && [ -f "$2" ] || exit 2
    case "$2" in /*) ;; *) set -- --holdout "$PWD/$2" ;; esac
fi
if [ "$diagnose" = 1 ]; then set -- --diagnose "$@"; fi
cd "$(dirname "$0")/../../.."
mkdir -p build/swift-cache
cache=$(cd -P build/swift-cache && pwd -P)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src=native/voice_trial
swiftc -warnings-as-errors -module-cache-path "$cache" \
    "$src/BrowserDiagnostic.swift" \
    "$src/BrowserObservation.swift" "$src/SystemUIContracts.swift" "$src/BrowserPlanner.swift" "$src/TrialPlanner.swift" \
    "$src/TrialPlan.swift" "$src/DraftPlan.swift" tests/native/voice_trial/BrowserModelChecks.swift \
    -o "$tmp/checks"
"$tmp/checks" "$@"
