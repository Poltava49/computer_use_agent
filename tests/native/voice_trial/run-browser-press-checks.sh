#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/swift-cache
cache=$(cd -P build/swift-cache && pwd -P)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src=native/voice_trial
swiftc -D DIAGNOSTIC_CHECKS -warnings-as-errors -module-cache-path "$cache" \
    "$src/BrowserDiagnostic.swift" \
    "$src/BrowserAction.swift" "$src/SystemUIBoundary.swift" "$src/BrowserObservation.swift" "$src/SystemUIContracts.swift" "$src/BrowserPanel.swift" \
    "$src/BrowserPlanner.swift" "$src/TrialPlanner.swift" "$src/TrialPlan.swift" \
    "$src/DraftPlan.swift" "$src/WindowAction.swift" "$src/FastResponse.swift" \
    tests/native/voice_trial/BrowserDiagnosticChecks.swift tests/native/voice_trial/BrowserModelChecks.swift \
    tests/native/voice_trial/BrowserProviderChecks.swift tests/native/voice_trial/BrowserPressChecks.swift -o "$tmp/checks"
touch "$tmp/local page.html"
. tests/native/voice_trial/browser_press_run.sh
browser_press_run "$tmp" tests/native/voice_trial/browser_press_diagnostics.py \
    "$tmp/checks" "$tmp/local page.html" --phase-trace "$tmp/phases"
test ! -s "$tmp/stderr"
printf '%s\n' 'BrowserPressChecks OK' | cmp - "$tmp/stdout"
cat "$tmp/stdout"
python3 tests/native/voice_trial/voice_entry_checks.py
python3 tests/native/voice_trial/browser_watchdog_checks.py
python3 tests/native/voice_trial/browser_trace_checks.py
