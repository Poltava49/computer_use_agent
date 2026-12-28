#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
python3 tests/native/voice_trial/general_live_fixture_checks.py
python3 - <<'PY'
import os
import json
import plistlib
import signal
import subprocess
import tempfile
from pathlib import Path

root = Path.cwd()
directory = root / 'tests/native/voice_trial'
cache = root / 'build/swift-cache'
cache.mkdir(parents=True, exist_ok=True)

def run(args, seconds, phase):
    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               start_new_session=True)
    try:
        stdout, stderr = process.communicate(timeout=seconds)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate(timeout=3)
        raise SystemExit('fixture_check_timeout') from None
    if process.returncode:
        owned = root / 'artifacts'
        owned.mkdir(exist_ok=True)
        (owned / ('191-' + phase + '.stderr')).write_bytes(stderr[:65536])
        (owned / ('191-' + phase + '.stdout')).write_bytes(stdout[:65536])
        (owned / '191-native-failure.json').write_text(json.dumps({'phase':phase,'exit':process.returncode,'stdout_bytes':len(stdout),'stderr_bytes':len(stderr)})+'\n')
        raise SystemExit('fixture_check_failed phase=' + phase)
    return stdout, stderr

with tempfile.TemporaryDirectory(prefix='general fixture boundary ') as temporary:
    folder = Path(temporary)
    binary = folder / 'config-checks'
    run(['/usr/bin/swiftc', '-warnings-as-errors', '-module-cache-path', str(cache),
         str(directory / 'GeneralLiveFixtureConfig.swift'),
         str(directory / 'GeneralLiveFixtureConfigChecks.swift'), '-o', str(binary)], 120, 'config_compile')
    stdout, stderr = run([str(binary), str(folder)], 10, 'config_check')
    assert stdout == b'General live config checks OK\n' and stderr == b''
    app = folder / 'Owned General Fixture.app'
    stdout, stderr = run(['sh', str(directory / 'build-general-live-fixture.sh'), str(app)], 180, 'fixture_build')
    assert stdout == b'' and stderr == b''
    with (app / 'Contents/Info.plist').open('rb') as stream:
        info = plistlib.load(stream)
    assert info['CFBundleIdentifier'] == 'org.computer-use-agent.general-live-fixture'
    assert info['CFBundleExecutable'] == 'SamanthaGeneralLiveFixture'
    assert info['CFBundleName'] == 'Samantha General Live Fixture'
    assert info['CFBundlePackageType'] == 'APPL'
    assert (app / 'Contents/MacOS/SamanthaGeneralLiveFixture').is_file()
    run(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(app)], 15, 'signature_check')
    _, details = run(['/usr/bin/codesign', '--display', '--verbose=4', str(app)], 15, 'signature_check')
    assert b'Signature=adhoc' in details and b'Authority=' not in details
print('General live fixture compile-only checks OK')
PY
