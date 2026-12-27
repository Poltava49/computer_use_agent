#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/active-cache
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src="${1:-.}/native/voice_trial"
swiftc -warnings-as-errors -module-cache-path "$PWD/build/active-cache" \
    "$src/BrowserAction.swift" "$src/SystemUIBoundary.swift" "$src/BrowserObservation.swift" "$src/SystemUIContracts.swift" "$src/BrowserPlanner.swift" \
    "$src/BrowserDocumentConsent.swift" "$src/BrowserDiagnostic.swift" \
    "$src/TrialPlanner.swift" "$src/TrialPlan.swift" "$src/DraftPlan.swift" \
    "$src/WindowAction.swift" tests/native/voice_trial/ActiveBrowserChecks.swift -o "$tmp/checks"
touch "$tmp/fixture.html"
"$tmp/checks" "$tmp/fixture.html"
