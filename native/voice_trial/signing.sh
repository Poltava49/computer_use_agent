#!/bin/sh
# This file is sourced by build.sh before it touches the output bundle.
trial_signing_error() {
    printf '%s\n' "$1" >&2
    return 1
}

trial_signing_preflight() {
    case "${TRIAL_ADHOC-}" in
        1)
            if [ "${TRIAL_SIGNING_IDENTITY+x}" = x ] || [ "${TRIAL_SIGNING_KEYCHAIN+x}" = x ]; then
                trial_signing_error 'Choose either a certificate or explicit ad hoc signing.'
                return 1
            fi
            return 0
            ;;
        '')
            if [ "${TRIAL_ADHOC+x}" = x ]; then
                trial_signing_error 'TRIAL_ADHOC must be unset or exactly 1.'
                return 1
            fi
            ;;
        *) trial_signing_error 'TRIAL_ADHOC must be unset or exactly 1.'; return 1 ;;
    esac
    case "${TRIAL_SIGNING_IDENTITY-}" in
        ''|*[!0123456789abcdefABCDEF]*)
            trial_signing_error 'Set a 40-hex TRIAL_SIGNING_IDENTITY; ad hoc requires explicit TRIAL_ADHOC=1.'
            return 1 ;;
    esac
    if [ "${#TRIAL_SIGNING_IDENTITY}" -ne 40 ]; then
        trial_signing_error 'TRIAL_SIGNING_IDENTITY must contain exactly 40 hex characters.'
        return 1
    fi
    set -- find-identity -p codesigning
    if [ "${TRIAL_SIGNING_KEYCHAIN+x}" = x ]; then
        if [ -z "$TRIAL_SIGNING_KEYCHAIN" ] || [ ! -f "$TRIAL_SIGNING_KEYCHAIN" ] || [ ! -r "$TRIAL_SIGNING_KEYCHAIN" ]; then
            trial_signing_error 'The configured signing keychain is not a readable file.'
            return 1
        fi
        case "$TRIAL_SIGNING_KEYCHAIN" in
            /*) ;;
            *) TRIAL_SIGNING_KEYCHAIN="$PWD/$TRIAL_SIGNING_KEYCHAIN" ;;
        esac
        set -- "$@" "$TRIAL_SIGNING_KEYCHAIN"
    fi
    if ! trial_identities=$(security "$@" 2>/dev/null); then
        trial_signing_error 'Could not query the configured signing identities.'
        return 1
    fi
    if ! printf '%s\n' "$trial_identities" | awk -v expected="$TRIAL_SIGNING_IDENTITY" '
        $1 ~ /^[0-9]+\)$/ && length($2) == 40 && toupper($2) == toupper(expected) { found = 1 }
        END { exit !found }
    '; then
        unset trial_identities
        trial_signing_error 'The requested signing identity was not found. No ad hoc fallback.'
        return 1
    fi
    unset trial_identities
}

trial_sign_app() (
    trial_app=$1
    set -- --force --sign "${TRIAL_SIGNING_IDENTITY--}"
    if [ "${TRIAL_SIGNING_KEYCHAIN+x}" = x ]; then
        set -- "$@" --keychain "$TRIAL_SIGNING_KEYCHAIN"
    fi
    codesign "$@" "$trial_app" >&2 || exit 1
    codesign --verify --deep --strict "$trial_app" >&2 || exit 1
    if [ "${TRIAL_ADHOC-}" != 1 ]; then
        trial_cert_dir=$(mktemp -d "${TMPDIR:-/tmp}/samantha-signature.XXXXXX") || exit 1
        trap 'rm -rf "$trial_cert_dir"' EXIT
        trap 'exit 1' HUP INT TERM
        codesign --display --extract-certificates "$trial_cert_dir/leaf" "$trial_app" >&2 || exit 1
        test -s "$trial_cert_dir/leaf0" || exit 1
        trial_leaf=$(shasum -a 1 "$trial_cert_dir/leaf0") || exit 1
        trial_leaf=${trial_leaf%% *}
        trial_leaf_upper=$(printf '%s' "$trial_leaf" | tr '[:lower:]' '[:upper:]') || exit 1
        trial_expected_upper=$(printf '%s' "$TRIAL_SIGNING_IDENTITY" | tr '[:lower:]' '[:upper:]') || exit 1
        if [ "${#trial_leaf_upper}" -ne 40 ] || [ "${#trial_expected_upper}" -ne 40 ] || \
           [ "$trial_leaf_upper" != "$trial_expected_upper" ]; then
            trial_signing_error 'The signed leaf certificate does not match the selected identity.'
            exit 1
        fi
    fi
)
