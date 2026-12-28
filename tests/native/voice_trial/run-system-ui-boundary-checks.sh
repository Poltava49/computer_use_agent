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
    tests/native/voice_trial/SystemUIBoundaryChecks.swift -o "$work/checks"
failed=0
for name in red_protected_search red_scroll_reparent_verify red_fresh_claim_expiry; do
    if "$work/checks" "$name"; then
        printf '%s PASS\n' "$name"
    else
        failed=$((failed + 1))
        printf '%s FAIL\n' "$name"
    fi
done
exit "$failed"
