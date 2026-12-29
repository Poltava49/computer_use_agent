#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
python3 - <<'PY'
import os
from pathlib import Path
import signal
import subprocess
import tempfile
root=Path.cwd()
src=root/'native/voice_trial'
cache=root/'build/grant-diagnostics-cache';cache.mkdir(parents=True,exist_ok=True)
names='BrowserAction SystemUIBoundary BrowserObservation SystemUIContracts BrowserPlanner BrowserDiagnostic TrialPlanner TrialPlan DraftPlan WindowAction SystemUIAction ComputerPlanning VoiceComputerController ComputerUseCoordinator ComputerUseOwner ComputerPresentation VoiceLatency TrialLog'.split()
files=[str(src/(n+'.swift')) for n in names]
typed=src/'SystemUIGrantResult.swift'
if typed.exists(): files.append(str(typed))
with tempfile.TemporaryDirectory(prefix='owned-grant-check-') as folder:
    suites=['GrantDiagnosticsChecks.swift']
    if typed.exists(): suites.extend(['GrantDiagnosticsTypedChecks.swift','NativeGrantGuardChecks.swift'])
    for number,suite in enumerate(suites):
        binary=Path(folder)/f'checks-{number}'
        sources=files
        if suite=='NativeGrantGuardChecks.swift':
            sources=[*files,str(src/'SystemUIAXSource.swift'),str(src/'SystemUIObservationPublisher.swift')]
        commands=[(['/usr/bin/swiftc','-warnings-as-errors','-module-cache-path',str(cache),*sources,'tests/native/voice_trial/'+suite,'-o',str(binary)],120),([str(binary)],10)]
        for index,(argv,budget) in enumerate(commands):
            child=subprocess.Popen(argv,start_new_session=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            try:
                out,err=child.communicate(timeout=budget)
            except subprocess.TimeoutExpired:
                if child.poll() is None: os.killpg(child.pid,signal.SIGKILL)
                child.communicate(timeout=5)
                print('phase='+('compile' if index==0 else 'runtime')+' status=TIMEOUT',flush=True)
                raise SystemExit(124)
            if out: print(out[:65536].decode('utf-8','replace'),end='')
            if err: print(err[:65536].decode('utf-8','replace'),end='')
            if child.returncode: raise SystemExit(child.returncode)
PY
