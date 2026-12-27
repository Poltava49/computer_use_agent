# Copyright 2026 Computer Use Agent contributors
"""Exercise the bundled IPC boundary using only owned synthetic children."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CANARY = "synthetic-private-provider-canary"


def _bundle(tmp_path: Path) -> Path:
    package = tmp_path / "computer_use_agent"
    package.mkdir()
    for name in ("__init__", "codex_events", "codex_transport", "codex_runner"):
        shutil.copyfile(
            ROOT / "src" / "computer_use_agent" / (name + ".py"),
            package / (name + ".py"),
        )
    script = tmp_path / "codex_plan.py"
    shutil.copyfile(ROOT / "native" / "voice_trial" / script.name, script)
    return script


def _frame() -> dict[str, object]:
    return {
        "schema_version": 1,
        "prompt": CANARY,
        "timeout_ms": 10000,
        "schema": {
            "type": "object",
            "properties": {"ok": {"type": "boolean"}},
            "required": ["ok"],
            "additionalProperties": False,
        },
    }


def _cli(tmp_path: Path, body: str) -> Path:
    script = tmp_path / "fake-codex"
    script.write_text("#!" + sys.executable + "\n" + body)
    script.chmod(0o700)
    return script


def test_bundled_provider_keeps_content_private(tmp_path: Path) -> None:
    script = _bundle(tmp_path)
    cli = _cli(
        tmp_path,
        "import json,sys\n"
        "assert " + repr(CANARY) + " in sys.stdin.read()\n"
        "assert " + repr(CANARY) + " not in repr(sys.argv)\n"
        "sys.stderr.write(" + repr(CANARY) + ")\n"
        "print(json.dumps({'type':'item.completed','item':{'type':'agent_message',"
        "'text':json.dumps({'ok':True})}}))\n"
        "print(json.dumps({'type':'turn.completed'}))\n",
    )
    result = subprocess.run(  # noqa: S603 - fixed owned fixture, never model input
        [sys.executable, "-I", "-S", "-B", str(script), "--codex", str(cli)],
        input=json.dumps(_frame()).encode(),
        capture_output=True,
        check=True,
        timeout=8,
    )
    reply = json.loads(result.stdout)
    assert reply["status"] == "completed"
    assert reply["response"] == {"ok": True}
    assert CANARY.encode() not in result.stdout
    assert result.stderr == b""


def test_bundled_provider_rejects_duplicate_frame(tmp_path: Path) -> None:
    script = _bundle(tmp_path)
    result = subprocess.run(  # noqa: S603 - fixed owned fixture, never model input
        [sys.executable, "-I", "-S", "-B", str(script), "--codex", "/bin/false"],
        input=b'{"schema_version":1,"schema_version":1}',
        capture_output=True,
        check=True,
        timeout=8,
    )
    reply = json.loads(result.stdout)
    assert reply["status"] == "failed"
    assert reply["reason"] == "invalid_input"
    assert reply["response"] is None
    assert result.stderr == b""
