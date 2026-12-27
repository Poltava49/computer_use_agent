#!/bin/sh
# Local synthetic inference only. Explicit opt-in; no action executor or UI.
set -eu
cd "$(dirname "$0")/../../.."
test "${1:-}" = --model || exit 2
shift
case "$#" in
    0) ;;
    2)
        case "$1" in
            --holdout)
                digest=$(shasum -a 256 < "$2" | awk '{print $1}')
                test "$digest" = fa28c186f1e92c508229264a53055585d5859ba8bee38f4d42c753f734ccd63f || exit 2 ;;
            --fresh) test -f "$2" || exit 2 ;;
            *) exit 2 ;;
        esac ;;
    *) exit 2 ;;
esac
mkdir -p build/compact-cache
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src=native/voice_trial
llama=/opt/homebrew/opt/llama.cpp
ggml=/opt/homebrew/opt/ggml
clang++ -std=c++17 -O2 -Wall -Werror -I"$llama/include" -I"$ggml/include" \
    -c "$src/FastModel.cpp" -o "$tmp/model.o"
swiftc -D FAST_RESPONSE -D COMPACT_MODEL -warnings-as-errors \
    -module-cache-path "$PWD/build/compact-cache" -import-objc-header "$src/FastModel.h" \
    "$tmp/model.o" -L"$llama/lib" -L"$ggml/lib" -lllama -lggml -lc++ \
    "$src/BrowserDiagnostic.swift" "$src/BrowserObservation.swift" "$src/BrowserPlanner.swift" \
    "$src/TrialPlanner.swift" "$src/TrialPlan.swift" "$src/DraftPlan.swift" \
    "$src/CompactBrowserPrompt.swift" "$src/FastResponse.swift" tests/native/voice_trial/BrowserModelChecks.swift -o "$tmp/checks"
"$tmp/checks" --fast-response --diagnose "$@"
