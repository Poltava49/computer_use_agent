#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
python3 - <<'PY'
import os
from pathlib import Path
import signal
import subprocess
import tempfile
root = Path.cwd()
cache = root / 'build/swift-cache'
cache.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory(prefix='owned-voice-start-') as directory:
    binary = Path(directory) / 'checks'
    sources = [root / 'native/voice_trial' / name for name in ('VoiceStart.swift', 'SystemVoiceHotKey.swift')]
    commands = [(['/usr/bin/swiftc', '-warnings-as-errors', '-module-cache-path', str(cache),
                 *map(str, sources), 'tests/native/voice_trial/VoiceStartChecks.swift', '-o', str(binary)], 120),
                ([str(binary)], 10)]
    for number, (argv, budget) in enumerate(commands):
        child = subprocess.Popen(argv, start_new_session=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            out, err = child.communicate(timeout=budget)
        except subprocess.TimeoutExpired:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)
            child.communicate(timeout=5)
            print('phase=' + ('compile' if number == 0 else 'runtime') + ' status=TIMEOUT', flush=True)
            raise SystemExit(124)
        if out:
            print(out[:65536].decode('utf-8', 'replace'), end='')
        if err:
            print(err[:65536].decode('utf-8', 'replace'), end='')
        if child.returncode:
            raise SystemExit(child.returncode)
PY
