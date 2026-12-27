#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/swift-cache
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
swiftc -warnings-as-errors -module-cache-path "$PWD/build/swift-cache" \
    native/voice_trial/BrowserDiagnostic.swift \
    native/voice_trial/BrowserObservation.swift native/voice_trial/SystemUIContracts.swift \
    native/voice_trial/SystemBrowserPort.swift \
    tests/native/voice_trial/BrowserObservationChecks.swift -o "$tmp/test"
"$tmp/test"
