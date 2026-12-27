#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/swift-cache
cache=$(cd -P build/swift-cache && pwd -P)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src=native/voice_trial
case "$*" in
    '') set -- ;;
    --model)
        llama=/opt/homebrew/opt/llama.cpp
        ggml=/opt/homebrew/opt/ggml
        clang++ -std=c++17 -O2 -Wall -Werror -I"$llama/include" -I"$ggml/include" \
            -c "$src/FastModel.cpp" -o "$tmp/model.o"
        set -- -D REAL_GEMMA -import-objc-header "$src/FastModel.h" \
            "$tmp/model.o" -L"$llama/lib" -L"$ggml/lib" -lllama -lggml -lc++
        ;;
    *) exit 2 ;;
esac
swiftc "$@" -D FAST_RESPONSE -warnings-as-errors -module-cache-path "$cache" \
    "$src/FastResponse.swift" tests/native/voice_trial/FastChecks.swift -o "$tmp/checks"
"$tmp/checks"
