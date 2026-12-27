#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/swift-cache
cache=$(cd -P build/swift-cache && pwd -P)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
check() {
    name="$1"
    shift
    swiftc -warnings-as-errors -module-cache-path "$cache" "$@" \
        "tests/native/voice_trial/$name.swift" -o "$tmp/$name"
    "$tmp/$name"
    echo "$name OK"
}
src=native/voice_trial
check DraftInputChecks "$src/TrialPlan.swift"
check DraftPreviewChecks "$src/DraftPlan.swift"
check DraftPlanChecks "$src/DraftPlan.swift"
check DraftSessionChecks "$src/DraftPlan.swift" "$src/DraftSession.swift"
check DraftProcessChecks "$src/TrialPlanner.swift" "$src/TrialPlan.swift" "$src/DraftPlan.swift"
check PlannerTimingChecks "$src/TrialPlanner.swift" "$src/TrialPlan.swift" "$src/DraftPlan.swift"
check PlannerStopChecks "$src/TrialPlanner.swift" "$src/TrialPlan.swift" "$src/DraftPlan.swift"
check TrialPlanChecks "$src/TrialPlan.swift"
check WakeChecks "$src/TrialPause.swift"
check TrialLaunchChecks "$src/TrialLaunch.swift" "$src/TrialPause.swift"
check DraftFieldChecks "$src/DraftPlan.swift" "$src/DraftField.swift"
python3 tests/native/voice_trial/retry_busy_checks.py
check FeedbackChecks "$src/TrialFeedback.swift"
python3 tests/native/voice_trial/voice_entry_checks.py
check WakeSessionChecks "$src/TrialPlan.swift" "$src/WakeSession.swift"
check WavePanelChecks "$src/WavePanel.swift"
check AutoChecks "$src/AutoPlanner.swift" "$src/TrialPlanner.swift" "$src/TrialPlan.swift" "$src/DraftPlan.swift"
