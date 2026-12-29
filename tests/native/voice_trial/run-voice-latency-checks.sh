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
source = root / 'native/voice_trial'
cache = root / 'build/swift-cache'
cache.mkdir(parents=True, exist_ok=True)
names = 'BrowserAction SystemUIBoundary BrowserObservation SystemUIContracts BrowserPlanner BrowserDiagnostic TrialPlanner TrialPlan DraftPlan WindowAction SystemUIAction ComputerPlanning VoiceComputerController ComputerUseCoordinator ComputerUseOwner ComputerPresentation SystemUIGrantResult VoiceLatency TrialLog'.split()
with tempfile.TemporaryDirectory(prefix='owned-voice-latency-') as directory:
    binary = Path(directory) / 'checks'
    commands = [(['/usr/bin/swiftc', '-warnings-as-errors', '-module-cache-path', str(cache),
        *[str(source / (name + '.swift')) for name in names],
        'tests/native/voice_trial/VoiceLatencyChecks.swift', '-o', str(binary)], 120),
        ([str(binary)], 10)]
    for number, (argv, budget) in enumerate(commands):
        child = subprocess.Popen(argv, start_new_session=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            out, err = child.communicate(timeout=budget)
        except subprocess.TimeoutExpired:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)
            child.communicate(timeout=5)
            raise SystemExit('phase=' + ('compile' if number == 0 else 'runtime') + ' status=TIMEOUT')
        for value in [out, err]:
            if value:
                print(value[:65536].decode('utf-8', 'replace'), end='')
        if child.returncode:
            raise SystemExit(child.returncode)
PY
