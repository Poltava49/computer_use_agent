#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
python3 - <<'PY'
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile

root = Path.cwd()
source = root / 'native/voice_trial'
tests = root / 'tests/native/voice_trial'
cache = root / 'build/swift-cache'
cache.mkdir(parents=True, exist_ok=True)
common = 'BrowserAction SystemUIBoundary BrowserObservation SystemUIContracts BrowserPlanner BrowserDiagnostic TrialPlanner TrialPlan DraftPlan WindowAction SystemUIAction ComputerPlanning VoiceComputerController ComputerUseCoordinator ComputerUseOwner ComputerPresentation SystemUIGrantResult'.split()
native = [*common, 'SystemUIObservationPublisher', 'SystemUIAXSource']
expected = set('AXIsProcessTrusted AXUIElementCreateApplication AXUIElementGetTypeID AXUIElementSetMessagingTimeout AXUIElementCopyAttributeValue AXUIElementCopyAttributeNames AXUIElementGetAttributeValueCount AXUIElementCopyAttributeValues AXUIElementCopyActionNames AXUIElementIsAttributeSettable AXUIElementSetAttributeValue AXUIElementPerformAction'.split())
actual = set(re.findall(r'\b(AX[A-Za-z]+)\(', (source / 'SystemUIAXSource.swift').read_text()))
if actual != expected:
    raise SystemExit('Native shadow audit mismatch')
for name in ['SystemUIReadAndTaskCausalChecks.swift', 'SystemUIReadDiagnosticChecks.swift', 'SystemUIReadOrderingChecks.swift']:
    stubs = set(re.findall(r'^func (AX[A-Za-z]+)\(', (tests / name).read_text(), re.M))
    if not expected.issubset(stubs) or 'AXUIElementGetPid' not in stubs:
        raise SystemExit('Native shadow coverage mismatch')

cases = 'missing_grant window_error tree_names_error tree_count_error tree_count_negative tree_count_overflow tree_values_error child_type duplicate depth_success depth_limit nodes_success nodes_limit missing_role node_actions_error checkbox_invalid invalid_name scroll_foreign_child optional_missing_success web_document_fallback_success verify_true verify_false verify_unknown verify_goal_missing verify_revoked verify_role_changed reset_sequence nontraced_after_failure'.split()
baseline = json.loads((tests / 'SystemUIReadBaseline.json').read_text())
if set(baseline['matrix']) != set(cases):
    raise SystemExit('Baseline cases mismatch')
ordering = ['first_failure_expiry', 'logging_clock']
if set(baseline['ordering']) != set(ordering):
    raise SystemExit('Ordering baseline cases mismatch')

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
    if out:
        print(out[:65536].decode('utf-8', 'replace'), end='')
    if err:
        print(err[:65536].decode('utf-8', 'replace'), end='')
    if child.returncode:
        raise SystemExit(child.returncode)
    return out.decode('utf-8', 'strict')

def trace(text):
    values = [json.loads(line) for line in text.splitlines() if line.startswith('{')]
    if len(values) != 1:
        raise SystemExit('Expected one closed trace')
    return values[0]

with tempfile.TemporaryDirectory(prefix='owned-system-ui-read-check-') as directory:
    folder = Path(directory)
    suites = [
        ('causal', native, 'SystemUIReadAndTaskCausalChecks.swift'),
        ('matrix', native, 'SystemUIReadDiagnosticChecks.swift'),
        ('ordering', native, 'SystemUIReadOrderingChecks.swift'),
        ('formatter', [*common, 'VoiceLatency', 'TrialLog'], 'ComputerTaskDiagnosticChecks.swift'),
    ]
    for name, modules, check in suites:
        binary = folder / name
        sources = [str(source / (module + '.swift')) for module in modules]
        run(['/usr/bin/swiftc', '-warnings-as-errors', '-module-cache-path', str(cache),
             *sources, str(tests / check), '-o', str(binary)], 120)
        if name == 'causal':
            value = trace(run([str(binary), 'read'], 10))
            if value != baseline['causal_read']:
                raise SystemExit('Causal baseline AX/clock trace changed')
            run([str(binary), 'task'], 10)
        elif name == 'matrix':
            for case in cases:
                value = trace(run([str(binary), case], 10))
                if value != baseline['matrix'][case]:
                    raise SystemExit('Matrix baseline AX/clock trace changed: ' + case)
        elif name == 'ordering':
            for case in ordering:
                value = trace(run([str(binary), case], 10))
                if value != baseline['ordering'][case]:
                    raise SystemExit('Ordering baseline AX/clock trace changed: ' + case)
        else:
            run([str(binary)], 10)
print('All mandatory native read/task diagnostic checks PASS')
PY
