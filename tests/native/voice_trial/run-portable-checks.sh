#!/bin/sh
set -eu
unset TRIAL_SIGNING_IDENTITY TRIAL_SIGNING_KEYCHAIN
export TRIAL_ADHOC=1
cd "$(dirname "$0")/../../.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
project="$tmp/source tree"
mkdir -p "$project/native" "$project/src/computer_use_agent"
cp -R native/voice_trial "$project/native/"
modules='__init__ voice_cycle voice_trial codex_events codex_transport codex_runner'
for module in $modules; do
    cp "src/computer_use_agent/$module.py" "$project/src/computer_use_agent/"
done
"${1:-.venv/bin/python}" -I -m venv --without-pip "$project/.venv"
app="$tmp/Moved Trial.app"
built=$(sh "$project/native/voice_trial/build.sh")
mv "$built" "$app"
mv "$project" "$tmp/offline"
codesign --verify --deep --strict "$app"
resources="$app/Contents/Resources"
for module in $modules; do
    cmp "src/computer_use_agent/$module.py" \
        "$resources/computer_use_agent/$module.py"
done
python=$(cat "$resources/python-path")
if [ ! -x "$python" ]; then
    echo "Missing Python after moving the build tree" >&2
    exit 1
fi
"$python" -I -S -B -c 'import sys; assert sys.version_info >= (3, 12)'
check() {
    reply=$(printf '%s' "$1" | PATH='' "$python" -I -S -B "$resources/classify.py")
    test "$reply" = "$2"
}
check '{"text":"Привет","final":false}' hidden
check '{"text":"Саманта","final":false}' listen
check '{"text":"Саманта, открой Safari","final":true}' accepted
check '{"text":"Samantha, открой Safari","final":true}' rejected
mv "$tmp/offline" "$project"
cache=$(cd -P "$project/build/swift-cache" && pwd -P)
swiftc -warnings-as-errors -module-cache-path "$cache" \
    native/voice_trial/TrialPython.swift tests/native/voice_trial/TrialPythonChecks.swift \
    -o "$tmp/runtime-checks"
"$tmp/runtime-checks" "$resources" "$tmp"
# Simulate a venv reporting a disposable base interpreter.
mv "$project/.venv" "$project/disabled"
mkdir -p "$project/.venv/bin"
cat > "$project/.venv/bin/python" <<'STUB'
#!/bin/sh
exec "$(dirname "$0")/../../disabled/bin/python" -I -S -B -c \
    'import sys; sys._base_executable = sys.argv[2]; exec(sys.stdin.read())' "$5" "$0"
STUB
chmod +x "$project/.venv/bin/python"
if sh "$project/native/voice_trial/build.sh" >"$tmp/build-log" 2>&1; then
    echo "Temporary base runtime accepted" >&2
    exit 1
fi
grep -q "A stable base Python" "$tmp/build-log"
echo "Portable trial checks OK"
