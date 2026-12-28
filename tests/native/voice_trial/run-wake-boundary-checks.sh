#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
python3 - <<'PY'
import os
from pathlib import Path
import signal
import subprocess
import tempfile
root=Path.cwd();src=root/'native/voice_trial'
cache=root/'build/wake-boundary-cache';cache.mkdir(parents=True,exist_ok=True)
suites=[
    ('WakeBoundaryChecks.swift',['TrialPlan.swift']),
    ('WakeGateConsistencyChecks.swift',['TrialPlan.swift','WakeSession.swift','TrialPause.swift']),
    ('WhisperArgumentsChecks.swift',['TrialPlan.swift','TrialWAV.swift','TrialWhisper.swift']),
    ('TrialWhisperChecks.swift',['TrialWAV.swift','TrialWhisper.swift']),
]
with tempfile.TemporaryDirectory(prefix='owned-wake-check-') as folder:
    for number,(suite,names) in enumerate(suites):
        binary=Path(folder)/f'checks-{number}'
        commands=[(['/usr/bin/swiftc','-warnings-as-errors','-module-cache-path',str(cache),*[str(src/n) for n in names],str(root/'tests/native/voice_trial'/suite),'-o',str(binary)],120),([str(binary)],10)]
        for index,(argv,budget) in enumerate(commands):
            child=subprocess.Popen(argv,start_new_session=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            try:
                out,err=child.communicate(timeout=budget)
            except subprocess.TimeoutExpired:
                if child.poll() is None:os.killpg(child.pid,signal.SIGKILL)
                child.communicate(timeout=5)
                print('phase='+('compile' if index==0 else 'runtime')+' status=TIMEOUT',flush=True)
                raise SystemExit(124)
            if out:print(out[:65536].decode('utf-8','replace'),end='')
            if err:print(err[:65536].decode('utf-8','replace'),end='')
            if child.returncode:raise SystemExit(child.returncode)
        print('suite='+suite+' status=PASS',flush=True)
PY
