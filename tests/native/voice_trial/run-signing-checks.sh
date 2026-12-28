#!/bin/sh
# Copyright 2026 Computer Use Agent contributors
set -eu
cd "$(dirname "$0")/../../.."
tmp=$(mktemp -d)
tmp=$(cd "$tmp" && pwd -P)
trap 'rm -rf "$tmp"' EXIT
project="$tmp/source tree"
app="$project/build/Samantha Voice Trial.app"
bin="$tmp/tools"
mkdir -p "$bin" "$project/.venv/bin" "$project/native" "$project/src/computer_use_agent"
cp -R native/voice_trial "$project/native/"
modules='__init__ voice_cycle voice_trial codex_events codex_transport codex_runner'
for module in $modules; do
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
mode=${FAKE_FAILURE:-ok}
case "$tool" in
    mktemp)
        # Some runners choose /tmp unless the caller provides an explicit template.
        if [ "$#" = 1 ] && [ "$1" = -d ]; then
            exec /usr/bin/mktemp -d /tmp/samantha-test.XXXXXX
        fi
        exec /usr/bin/mktemp "$@" ;;
    tr)
        if [ "$mode" = broken_tr ] && grep -Fxq extract "$TRACE"; then exit 88; fi
        exec /usr/bin/tr "$@" ;;
    security)
        echo security >>"$TRACE"
        [ "$1" = find-identity ] && [ "$2" = -p ] && [ "$3" = codesigning ] || exit 70
        if [ -n "$EXPECTED_KEYCHAIN" ]; then
            case "$4" in /*) ;; *) exit 71 ;; esac
            [ "$#" = 4 ] && [ "$4" = "$EXPECTED_KEYCHAIN" ] || exit 71
        else
            [ "$#" = 3 ] || exit 72
        fi
        case "$mode" in
            missing) echo "  1) $OTHER \"PRIVATE-LIST\"" ;;
            description) echo "  1) $OTHER \"PRIVATE-LIST $HASH\"" ;;
            suffix) echo "  1) ${HASH}0 \"PRIVATE-LIST\"" ;;
            malformed) echo "  X) $HASH \"PRIVATE-LIST\"" ;;
            *) echo "  1) $HASH \"PRIVATE-LIST\"" ;;
        esac
        if [ "$mode" = lookup ]; then exit 73; fi
        ;;
    clang++|swiftc)
        echo "$tool" >>"$TRACE"
        [ "$mode" != "$tool" ] || exit 74
        while [ "$1" != -o ]; do shift; done
        : >"$2"
        ;;
    codesign)
        operation= label= keychain= deep= strict= prefix= last= targets=0
        while [ "$#" -gt 0 ]; do
            case "$1" in
                --sign) operation=sign; shift; label=$1 ;;
                --verify) operation=verify ;;
                --keychain) shift; keychain=$1 ;;
                --deep) deep=1 ;;
                --strict) strict=1 ;;
                --extract-certificates=*) operation=extract; prefix=${1#*=} ;;
                --extract-certificates) operation=extract; prefix=codesign ;;
                --force|--display) ;;
                -r*|--requirements*) exit 75 ;;
                -*) exit 75 ;;
                *) targets=$((targets + 1)); last=$1 ;;
            esac
            shift
        done
        [ "$targets" = 1 ] && [ "$last" = "$APP" ] || exit 76
        echo "${operation:-other}" >>"$TRACE"
        case "$operation" in
            sign)
                if [ "${TRIAL_ADHOC:-}" = 1 ]; then
                    [ "$label" = - ] && [ -z "$keychain" ] || exit 77
                else
                    upper=$(printf '%s' "$label" | tr '[:lower:]' '[:upper:]')
                    [ "$upper" = "$HASH" ] && [ "$keychain" = "$EXPECTED_KEYCHAIN" ] || exit 78
                fi
                [ "$mode" != sign ] || exit 79 ;;
            verify)
                [ "$deep" = 1 ] && [ "$strict" = 1 ] || exit 80
                [ "$mode" != verify ] || exit 81 ;;
            extract)
                [ -n "$prefix" ] || exit 82
                case "$prefix" in codesign|"$TMPDIR"/*) ;; *) exit 83 ;; esac
                case "$mode" in
                    missing_leaf) exit 0 ;;
                    wrong_leaf|broken_tr) echo different >"${prefix}0" ;;
                    *) cp "$LEAF" "${prefix}0" ;;
                esac
                if [ "$mode" = interrupt ]; then kill -TERM "$BUILD_PID"; exit 84; fi
                [ "$mode" != extract ] || exit 85 ;;
            *) exit 86 ;;
        esac ;;
    *) exit 87 ;;
esac

STUB
chmod +x "$project/.venv/bin/python" "$bin/base" "$bin/tool"
for tool in security codesign swiftc clang++ tr mktemp; do
    ln -s tool "$bin/$tool"
done

mkdir "$tmp/public data"
keychain="$tmp/Fixture keychain.db"
: >"$keychain"
: >"$project/-leading"
echo "public synthetic bytes" >"$tmp/leaf"
hash=$(shasum -a 1 "$tmp/leaf" | awk '{ print toupper($1) }')
lower=$(printf '%s' "$hash" | tr '[:upper:]' '[:lower:]')
other=0000000000000000000000000000000000000000
fail() {
    echo "Signing check failed: $1" >&2
    for log in errors trace; do
        echo "Synthetic build $log" >&2
        cat "$tmp/$log" >&2
    done
    exit 1
}
build() {
    expected=
    for item in "$@"; do
        case "$item" in
            TRIAL_SIGNING_KEYCHAIN=-leading) expected="$project/-leading" ;;
            TRIAL_SIGNING_KEYCHAIN=*) expected=${item#*=} ;;
        esac
    done
    : >"$tmp/trace"
    if (cd "$project" && env -i PATH="$bin:/usr/bin:/bin" TOOLS="$bin" TRACE="$tmp/trace" \
        EXPECTED_KEYCHAIN="$expected" APP="$app" TMPDIR="$tmp/public data" LEAF="$tmp/leaf" HASH="$hash" OTHER="$other" \
        "$@" /bin/sh -c 'export BUILD_PID=$$; exec /bin/sh native/voice_trial/build.sh') >"$tmp/output" 2>"$tmp/errors"; then
        for module in $modules; do
            cmp -s "$project/src/computer_use_agent/$module.py" \
                "$app/Contents/Resources/computer_use_agent/$module.py" || return 1
        done
    else
        return "$?"
    fi
}

# The optional prefix is attached; a bare flag does not consume the next target.
: >"$tmp/errors"
: >"$tmp/trace"
mock_extract() {
    (cd "$project" && env -i PATH="$bin:/usr/bin:/bin" TRACE="$tmp/trace" \
        APP="$app" TMPDIR="$tmp/public data" LEAF="$tmp/leaf" \
        "$bin/codesign" --display "$@")
}
prefix="$tmp/public data/-leaf prefix=fixture"
mock_extract "--extract-certificates=$prefix" "$app" || fail "attached extraction prefix rejected"
cmp -s "$tmp/leaf" "${prefix}0" || fail "attached extraction prefix changed"
rm "${prefix}0"
if mock_extract --extract-certificates "$prefix" "$app"; then
    fail "separated optional prefix accepted as a second target"
else
    test "$?" = 76 || fail "separated prefix failed for an unrelated reason"
fi
test ! -e "${prefix}0" && test ! -e "$project/codesign0" || fail "invalid target wrote a certificate"
mock_extract --extract-certificates "$app" || fail "bare extraction flag rejected"
cmp -s "$tmp/leaf" "$project/codesign0" || fail "bare extraction default prefix changed"
rm "$project/codesign0"

# Previously the missing mode silently selected ad hoc and replaced existing outputs.
mkdir -p "$app/Contents"
echo previous >"$app/Contents/Info.plist"
cp -R "$app" "$tmp/original"
if build; then fail "build succeeded without an explicit signing mode"; fi
test ! -s "$tmp/trace" && test ! -s "$tmp/output" || fail "tools called without a mode"
diff -r "$tmp/original" "$app" || fail "previous application changed"

check_output() {
    if grep -Fq 'PRIVATE-LIST' "$tmp/errors" "$tmp/output"; then fail "identity list leaked"; fi
    [ -z "$(ls -A "$tmp/public data")" ] || fail "public data left behind"
    test ! -e "$project/codesign0" || fail "default certificate output left behind"
}
reject_input() {
    if build "$@"; then fail "invalid input accepted"; fi
    test ! -s "$tmp/output" || fail "printed success on bad input"
    if grep -Evq '^security$' "$tmp/trace"; then fail "compiled or signed with invalid input"; fi
    diff -r "$tmp/original" "$app" || fail "previous application changed"
    check_output
}
identity="TRIAL_SIGNING_IDENTITY=$lower"
chain="TRIAL_SIGNING_KEYCHAIN=$keychain"
for invalid in "" "${hash%?}" "${hash}0" "${hash%?}G" "${hash%?}а" " $hash" "$hash " "$hash
" "-"; do
    reject_input "TRIAL_SIGNING_IDENTITY=$invalid"
done
for invalid in "" 0 2 yes; do
    reject_input "TRIAL_ADHOC=$invalid"
    reject_input "TRIAL_ADHOC=$invalid" "$identity"
done
reject_input "$chain"
reject_input "$identity" TRIAL_ADHOC=1
reject_input TRIAL_SIGNING_IDENTITY= TRIAL_ADHOC=1
reject_input TRIAL_SIGNING_KEYCHAIN= TRIAL_ADHOC=1
reject_input TRIAL_ADHOC=1 "$chain"
for path in "" "$tmp" "$tmp/absent"; do
    reject_input "$identity" "TRIAL_SIGNING_KEYCHAIN=$path"
done
for failure in lookup missing suffix description malformed; do
    reject_input "$identity" "$chain" "FAKE_FAILURE=$failure" FAST_RESPONSE=1
    test "$(cat "$tmp/trace")" = security || fail "unexpected lookup count"
done

assert_trace() {
    printf '%s\n' "$@" | cmp - "$tmp/trace" || fail "unexpected tool sequence"
    check_output
}
# A leading dash must be part of a path argument, not an option.
build "$identity" TRIAL_SIGNING_KEYCHAIN=-leading || fail "unsafe relative keychain"
assert_trace security swiftc sign verify extract
for fast in 0 1; do
    if [ "$fast" = 1 ]; then set -- clang++ swiftc; else set -- swiftc; fi
    build TRIAL_ADHOC=1 "FAST_RESPONSE=$fast" || fail "explicit ad hoc refused"
    printf '%s\n' "$app" | cmp - "$tmp/output" || fail "ad hoc output"
    assert_trace "$@" sign verify
    for use_chain in 0 1; do
        if [ "$use_chain" = 1 ]; then
            build "$identity" "$chain" "FAST_RESPONSE=$fast" || fail "keychain path"
        else
            build "$identity" "FAST_RESPONSE=$fast" || fail "identity"
        fi
        printf '%s\n' "$app" | cmp - "$tmp/output" || fail "signed output"
        assert_trace security "$@" sign verify extract
    done
done
for failure in clang++ swiftc sign verify extract missing_leaf wrong_leaf broken_tr interrupt; do
    if build "$identity" "$chain" FAST_RESPONSE=1 "FAKE_FAILURE=$failure"; then
        fail "unexpected success on $failure"
    fi
    test ! -s "$tmp/output" || fail "printed success on $failure"
    case "$failure" in
        clang++) assert_trace security clang++ ;;
        swiftc) assert_trace security clang++ swiftc ;;
        sign) assert_trace security clang++ swiftc sign ;;
        verify) assert_trace security clang++ swiftc sign verify ;;
        *) assert_trace security clang++ swiftc sign verify extract ;;
    esac
done
# Omit files only in this private source tree; no source module is executed.
for module in $modules; do
    source_file="$project/src/computer_use_agent/$module.py"
    mv "$source_file" "$source_file.omitted"
    if build TRIAL_ADHOC=1; then fail "missing packaged module accepted"; fi
    mv "$source_file.omitted" "$source_file"
    test ! -s "$tmp/output" || fail "printed success with a missing module"
    assert_trace swiftc
done
echo "Signing checks OK"
