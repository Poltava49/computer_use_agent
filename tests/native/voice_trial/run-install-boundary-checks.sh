#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
python3 - <<'PY'
import importlib.util
import sys
import tempfile
from pathlib import Path

if sys.platform != 'darwin':
    raise SystemExit('install_boundary_requires_macos')
path = Path.cwd() / 'native/voice_trial/install_candidate.py'
spec = importlib.util.spec_from_file_location('owned_install_boundary', path)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
with tempfile.TemporaryDirectory(prefix='install boundary own ') as temporary:
    folder = Path(temporary).resolve()
    stage, target = folder / 'stage.app', folder / 'target.app'
    stage.mkdir()
    target.mkdir()
    (stage / 'payload').write_bytes(b'new')
    (target / 'payload').write_bytes(b'old')
    before_stage = module.snapshot_bundle(stage, 180.0, lambda: 0.0)
    before_target = module.snapshot_bundle(target, 180.0, lambda: 0.0)
    module.atomic_replace(stage, target, True)
    assert module.snapshot_bundle(target, 180.0, lambda: 0.0) == before_stage
    assert module.snapshot_bundle(stage, 180.0, lambda: 0.0) == before_target
    first, absent = folder / 'first.app', folder / 'absent.app'
    first.mkdir()
    (first / 'payload').write_bytes(b'first')
    first_digest = module.snapshot_bundle(first, 180.0, lambda: 0.0)
    module.atomic_replace(first, absent, False)
    assert not first.exists()
    assert module.snapshot_bundle(absent, 180.0, lambda: 0.0) == first_digest
    collision = folder / 'collision.app'
    collision.mkdir()
    (collision / 'payload').write_bytes(b'keep')
    collision_digest = module.snapshot_bundle(collision, 180.0, lambda: 0.0)
    try:
        module.atomic_replace(collision, absent, False)
    except module.InstallError:
        pass
    else:
        raise AssertionError('Exclusive first-install rename overwrote existing target')
    assert module.snapshot_bundle(absent, 180.0, lambda: 0.0) == first_digest
    assert module.snapshot_bundle(collision, 180.0, lambda: 0.0) == collision_digest
print('Install own-temp atomic boundary checks OK')
PY
