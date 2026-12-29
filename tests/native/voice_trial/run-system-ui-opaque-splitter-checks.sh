#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
python3 - <<'PY'
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile

root = Path.cwd()
source = root / 'native/voice_trial'
tests = root / 'tests/native/voice_trial'
cache = Path(os.environ.get('SAMANTHA_SWIFT_MODULE_CACHE', root / 'build/swift-cache'))
cache.mkdir(parents=True, exist_ok=True)
common = 'BrowserAction SystemUIBoundary BrowserObservation SystemUIContracts BrowserPlanner BrowserDiagnostic TrialPlanner TrialPlan DraftPlan WindowAction SystemUIAction ComputerPlanning VoiceComputerController ComputerUseCoordinator ComputerUseOwner ComputerPresentation SystemUIGrantResult'.split()
native = [*common, 'SystemUIObservationPublisher', 'SystemUIAXSource']
expected = set('AXIsProcessTrusted AXUIElementCreateApplication AXUIElementGetTypeID AXUIElementSetMessagingTimeout AXUIElementCopyAttributeValue AXUIElementCopyAttributeNames AXUIElementGetAttributeValueCount AXUIElementCopyAttributeValues AXUIElementCopyActionNames AXUIElementIsAttributeSettable AXUIElementSetAttributeValue AXUIElementPerformAction'.split())
actual = set(re.findall(r'\b(AX[A-Za-z]+)\(', (source / 'SystemUIAXSource.swift').read_text()))
if actual != expected:
    raise SystemExit('Native shadow audit mismatch')
for name in ['SystemUIOpaqueSplitterCausalChecks.swift', 'SystemUIOpaqueSplitterMatrixChecks.swift']:
    text = (tests / name).read_text()
    stubs = set(re.findall(r'^func (AX[A-Za-z]+)\(', text, re.M))
    if not expected.issubset(stubs) or 'AXUIElementGetPid' not in stubs:
        raise SystemExit('Native shadow coverage mismatch')
    if 'ApplicationServices.AX' in text or 'AppKit.NS' in text:
        raise SystemExit('Native shadow forwarding prohibited')


def run(argv, budget):
    child = subprocess.Popen(argv, start_new_session=True, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE)
    try:
        out, err = child.communicate(timeout=budget)
    except subprocess.TimeoutExpired:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGKILL)
        child.communicate(timeout=5)
        raise SystemExit('Owned native check timed out')
    for value in [out, err]:
        if value:
            print(value[:65536].decode('utf-8', 'replace'), end='')
    if child.returncode:
        raise SystemExit(child.returncode)


with tempfile.TemporaryDirectory(prefix='owned-opaque-splitter-check-') as directory:
    folder = Path(directory)
    for name in ['Causal', 'Matrix', 'State']:
        binary = folder / name.lower()
        modules = native if name != 'State' else common
        sources = [str(source / (module + '.swift')) for module in modules]
        if name == 'State':
            sources.extend(str(source / name) for name in ['VoiceLatency.swift', 'TrialLog.swift'])
        test = tests / ('SystemUIOpaqueSplitter' + name + 'Checks.swift')
        run(['/usr/bin/swiftc', '-warnings-as-errors', '-module-cache-path', str(cache),
             *sources, str(test), '-o', str(binary)], 120)
        run([str(binary)], 10)
print('All mandatory native opaque splitter checks PASS')
PY
