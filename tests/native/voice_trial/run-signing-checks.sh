#!/bin/sh
# Copyright 2026 Computer Use Agent contributors
set -eu
cd "$(dirname "$0")/../../.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
project="$tmp/source tree"
app="$project/build/Samantha Voice Trial.app"
bin="$tmp/tools"
mkdir -p "$bin" "$project/.venv/bin" "$project/native" "$project/src/computer_use_agent"
cp -R native/voice_trial "$project/native/"
for module in __init__ voice_cycle voice_trial; do
    cp "src/computer_use_agent/$module.py" "$project/src/computer_use_agent/"
done

# Isolate signing from the installed Python and compiler toolchains.
cat >"$project/.venv/bin/python" <<'STUB'
#!/bin/sh
cat >/dev/null
printf '%s\n' "$TOOLS/base"
STUB
printf '%s\n' '#!/bin/sh' 'exit 0' >"$bin/base"
cat >"$bin/tool" <<'STUB'
#!/bin/sh
set -eu
tool=${0##*/}
printf '%s\n' "$tool" >>"$TRACE"
STUB
chmod +x "$project/.venv/bin/python" "$bin/base" "$bin/tool"
for tool in security codesign swiftc clang++; do
    ln -s tool "$bin/$tool"
done

fail() { echo "Signing check failed: $1" >&2; exit 1; }
build() {
    : >"$tmp/trace"
    (cd "$project" && env -i PATH="$bin:/usr/bin:/bin" TOOLS="$bin" TRACE="$tmp/trace" \
        "$@" /bin/sh native/voice_trial/build.sh) >"$tmp/output" 2>"$tmp/errors"
}

# Previously the missing mode silently selected ad hoc and replaced existing outputs.
mkdir -p "$app/Contents"
echo previous >"$app/Contents/Info.plist"
cp -R "$app" "$tmp/original"
if build; then fail "build succeeded without an explicit signing mode"; fi
test ! -s "$tmp/trace" && test ! -s "$tmp/output" || fail "tools called without a mode"
diff -r "$tmp/original" "$app" || fail "previous application changed"
