#!/bin/sh
set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)
source_dir="$root/native/voice_trial"
. "$source_dir/signing.sh"
trial_signing_preflight
app="$root/build/Samantha Voice Trial.app"
if [ ! -x "$root/.venv/bin/python" ]; then
    printf '%s\n' 'Сначала выполните uv sync --locked.' >&2
    exit 1
fi

# Resolve uv's base interpreter while the disposable build environment exists.
python=$("$root/.venv/bin/python" -I -S -B - "$root" <<'PYTHON'
import os
from pathlib import Path
import sys
import tempfile

base = Path(sys._base_executable).resolve(strict=True)
excluded = [sys.argv[1], tempfile.gettempdir(), "/tmp", "/var/tmp", "/var/folders"]
if (not base.is_file() or not os.access(base, os.X_OK)
        or any(Path(folder).resolve() in base.parents for folder in excluded)
        or any((folder / "pyvenv.cfg").exists() for folder in base.parents)):
    sys.exit("A stable base Python outside the build environment is required.")
print(base)
PYTHON
)
"$python" -I -S -B -c '
import sys
if sys.version_info < (3, 12) or sys.prefix != sys.base_prefix:
    sys.exit("Base Python 3.12+ is required.")
'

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
cp "$source_dir/codex_plan.py" "$app/Contents/Resources/codex_plan.py"
for module in __init__ voice_cycle voice_trial codex_events codex_transport codex_runner; do
    cp "$root/src/computer_use_agent/$module.py" \
        "$app/Contents/Resources/computer_use_agent/$module.py"
done
printf '%s' "$python" > "$app/Contents/Resources/python-path"
trial_sign_app "$app"
printf '%s\n' "$app"
