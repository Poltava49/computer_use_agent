#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
dir=tests/native/voice_trial
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p build/swift-cache
swiftc -warnings-as-errors -module-cache-path "$PWD/build/swift-cache" \
    "$dir/BrowserFixtureChecks.swift" -o "$tmp/check"
generate() {
    python3 -I -B "$dir/browser_fixture.py" "$@"
}
reject() {
    if generate "$@" 2>/dev/null; then
        echo "Unexpectedly accepted invalid input" >&2
        exit 1
    fi
}
page="$tmp/Two sections.html"
generate --first '  Полярный свет  ' --second 'Синий камень' --output "$page"
grep -Fq '>Полярный свет</button>' "$page"
grep -Fq '>Синий камень</button>' "$page"
"$tmp/check" "$page" normal
cp "$page" "$tmp/original"
reject --first 'Другой' --second 'Текст' --output "$page"
cmp "$page" "$tmp/original"
reject --first ' ' --second 'Текст' --output "$tmp/invalid"
reject --first ' Текст ' --second 'текст' --output "$tmp/invalid"
test ! -e "$tmp/invalid"
other="$tmp/reversed.html"
generate --first 'Речной порт' --second '"</button><script>&' --reverse --output "$other"
grep -Fq '>&quot;&lt;/button&gt;&lt;script&gt;&amp;</button>' "$other"
grep -Fq '>Речной порт</button>' "$other"
"$tmp/check" "$other" reverse
for file in "$page" "$other"; do
    grep -Fq "default-src 'none'; script-src 'unsafe-inline'; form-action 'none'" "$file"
    if grep -Ei '(<form|href=|src=|fetch\(|XMLHttpRequest|sendBeacon|localStorage|https?:)' "$file"; then
        exit 1
    fi
done
echo "Fixture and isolated DOM checks OK"
case "$*" in
    '') echo "Not run: #122 and #123 integration (use --combined), live Safari" ;;
    --combined)
        sh "$dir/run-browser-observation-checks.sh"
        sh "$dir/run-browser-press-checks.sh"
        echo "Not run: live Safari"
        ;;
    *) exit 2 ;;
esac
