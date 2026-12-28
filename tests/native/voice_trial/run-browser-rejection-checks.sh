#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/rejection-cache
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src=native/voice_trial
set --
# On the pre-fix revision collect the same result callbacks without a diagnostic sink.
if test -f "$src/BrowserDiagnostic.swift"; then
    set -- -D REJECTION_DIAGNOSTICS "$src/BrowserDiagnostic.swift" \
        tests/native/voice_trial/BrowserRejectionLifecycle.swift
fi
swiftc "$@" -warnings-as-errors -module-cache-path "$PWD/build/rejection-cache" \
    "$src/BrowserAction.swift" "$src/SystemUIBoundary.swift" "$src/BrowserObservation.swift" "$src/SystemUIContracts.swift" "$src/BrowserPlanner.swift" \
    "$src/TrialPlanner.swift" "$src/TrialPlan.swift" "$src/DraftPlan.swift" \
    "$src/WindowAction.swift" \
    tests/native/voice_trial/BrowserRejectionChecks.swift -o "$tmp/checks"
"$tmp/checks"
