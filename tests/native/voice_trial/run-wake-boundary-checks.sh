#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
python3 - <<'PY'
from pathlib import Path
import sys
import tempfile
root=Path.cwd();src=root/'native/voice_trial'
sys.path.insert(0,str(root/'tests/native/voice_trial'))
from wake_boundary_runner import run_step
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
            code=run_step(argv,budget,'compile' if index==0 else 'runtime')
            if code:raise SystemExit(code)
        print('suite='+suite+' status=PASS',flush=True)
PY
