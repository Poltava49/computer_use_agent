#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
c++ -std=c++17 -Wall -Wextra -Werror -Itests/native/voice_trial/fake_llama \
    tests/native/voice_trial/FastModelChecks.cpp -o "$tmp/checks"
"$tmp/checks"
