#!/bin/sh
set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)
source_dir="$root/native/voice_trial"
app="$root/build/Samantha Voice Trial.app"
if [ ! -x "$root/.venv/bin/python" ]; then
    printf '%s\n' 'Сначала выполните uv sync --locked.' >&2
    exit 1
fi

mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources/computer_use_agent"
mkdir -p "$root/build/swift-cache"
cache=$(CDPATH= cd -P "$root/build/swift-cache" && pwd -P)
set --
if [ "${FAST_RESPONSE:-0}" = 1 ]; then
    llama=/opt/homebrew/opt/llama.cpp
    ggml=/opt/homebrew/opt/ggml
    clang++ -std=c++17 -O2 -Wall -Werror -I"$llama/include" -I"$ggml/include" \
        -c "$source_dir/FastModel.cpp" -o "$root/build/FastModel.o"
    set -- -D FAST_RESPONSE -import-objc-header "$source_dir/FastModel.h" \
        "$root/build/FastModel.o" -L"$llama/lib" -L"$ggml/lib" -lllama -lggml -lc++
fi
swiftc "$@" -warnings-as-errors -module-cache-path "$cache" \
    "$source_dir"/*.swift -o "$app/Contents/MacOS/SamanthaVoiceTrial"
cp "$source_dir/Info.plist" "$app/Contents/Info.plist"
cp "$source_dir/classify.py" "$app/Contents/Resources/classify.py"
for module in __init__ voice_cycle voice_trial; do
    cp "$root/src/computer_use_agent/$module.py" \
        "$app/Contents/Resources/computer_use_agent/$module.py"
done
printf '%s' "$root/.venv/bin/python" > "$app/Contents/Resources/python-path"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
printf '%s\n' "$app"
