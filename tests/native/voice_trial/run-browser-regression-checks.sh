#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/resident-cache
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src=native/voice_trial
swiftc -D FAST_RESPONSE -warnings-as-errors -module-cache-path "$PWD/build/resident-cache" \
    "$src/BrowserDiagnostic.swift" "$src/BrowserObservation.swift" "$src/SystemUIContracts.swift" "$src/BrowserPlanner.swift" \
    "$src/TrialPlanner.swift" "$src/TrialPlan.swift" "$src/DraftPlan.swift" \
    "$src/FastResponse.swift" tests/native/voice_trial/BrowserRegressionChecks.swift -o "$tmp/checks"
# Run both independent assertions even if the first one fails.
deadline=0
foreign=0
"$tmp/checks" || deadline=$?
"$tmp/checks" --fast-response || foreign=$?
echo "BrowserDeadlineChecks exit=$deadline BrowserPortStopChecks exit=$foreign"
test "$deadline" = 0 && test "$foreign" = 0
