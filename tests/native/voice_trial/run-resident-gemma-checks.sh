#!/bin/sh
# Explicit local synthetic inference only. No UI or action executor.
set -eu
cd "$(dirname "$0")/../../.."
test "${1:-}" = --model || exit 2
shift
case "$#" in
    0) ;;
    2) test "$1" = --holdout && test -f "$2" || exit 2 ;;
    *) exit 2 ;;
esac
mkdir -p build/resident-cache
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src="${TRIAL_PROJECT:-.}/native/voice_trial"
llama=/opt/homebrew/opt/llama.cpp
ggml=/opt/homebrew/opt/ggml
clang++ -std=c++17 -O2 -Wall -Werror -I"$llama/include" -I"$ggml/include" \
    -c "$src/FastModel.cpp" -o "$tmp/model.o"
swiftc -D FAST_RESPONSE -D RESIDENT_MODEL -warnings-as-errors \
    -module-cache-path "$PWD/build/resident-cache" -import-objc-header "$src/FastModel.h" \
    "$tmp/model.o" -L"$llama/lib" -L"$ggml/lib" -lllama -lggml -lc++ \
    "$src/BrowserDiagnostic.swift" "$src/BrowserObservation.swift" "$src/SystemUIContracts.swift" "$src/BrowserPlanner.swift" \
    "$src/TrialPlanner.swift" "$src/TrialPlan.swift" "$src/DraftPlan.swift" \
    "$src/FastResponse.swift" tests/native/voice_trial/BrowserModelChecks.swift -o "$tmp/checks"
"$tmp/checks" --fast-response --diagnose "$@"
