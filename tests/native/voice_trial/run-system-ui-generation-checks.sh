#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
printf '%s  %s\n' 73d0fc4ed8b550d7aa7bc8d37cec3399e4a33f124f6d29100dd75e8cdfff3de9 \
    tests/fixtures/system_ui_cases.json | shasum -a 256 -c -
mkdir -p build/system-cache
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src=native/voice_trial
swiftc -warnings-as-errors -module-cache-path "$PWD/build/system-cache" \
    "$src/BrowserAction.swift" "$src/SystemUIBoundary.swift" "$src/BrowserObservation.swift" "$src/SystemUIContracts.swift" "$src/SystemUIObservationPublisher.swift" "$src/BrowserPlanner.swift" \
    "$src/BrowserDiagnostic.swift" "$src/TrialPlanner.swift" "$src/TrialPlan.swift" \
    "$src/DraftPlan.swift" "$src/WindowAction.swift" "$src/SystemUIGrantResult.swift" "$src/SystemUIAction.swift" \
    "$src/ComputerPlanning.swift" "$src/VoiceComputerController.swift" \
    "$src/ComputerUseCoordinator.swift" "$src/VoiceLatency.swift" "$src/TrialLog.swift" "$src/ComputerUseOwner.swift" "$src/ComputerPresentation.swift" \
    tests/native/voice_trial/SystemUIObservationGenerationChecks.swift \
    -o "$tmp/checks"
"$tmp/checks"
