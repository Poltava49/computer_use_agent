#!/bin/sh
# The caller owns TMP and its cleanup. Never publish captured raw process data.
browser_press_run() {
    browser_press_tmp=$1
    browser_press_reporter=$2
    shift 2
    if { "$@" > "$browser_press_tmp/stdout" 2> "$browser_press_tmp/stderr"; } \
        2> "$browser_press_tmp/shell-stderr"; then
        return 0
    else
        browser_press_status=$?
    fi
    if ! { python3 "$browser_press_reporter" "$browser_press_tmp/phases" \
        "$browser_press_status" > "$browser_press_tmp/report-stdout" \
        2> "$browser_press_tmp/report-stderr"; } \
        2> "$browser_press_tmp/report-shell-stderr"; then
        printf '%s\n' 'reporter=failed' >&2
    else
        cat "$browser_press_tmp/report-stderr" >&2
    fi
    return "$browser_press_status"
}
