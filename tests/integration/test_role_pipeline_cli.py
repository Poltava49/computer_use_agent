# Copyright 2026 Computer Use Agent contributors

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from agents.__main__ import main


def _invoke(*args: str, ok: bool = True) -> dict[str, object]:
    # The executable and module are fixed. Fixture paths are literal arguments.
    proc = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "agents", *args],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        check=False,
        timeout=10,
    )
    assert (proc.returncode == 0) is ok
    assert b"private-marker" not in proc.stdout + proc.stderr
    result = json.loads(proc.stdout)
    assert isinstance(result, dict)
    assert result["ok"] is ok
    if not ok:
        assert isinstance(result["error"], str)
        assert result["error"].strip()
    return result


def _run(role: str, path: Path, data: dict[str, object], *, ok: bool = True) -> object:
    raw = json.dumps(data, ensure_ascii=False).encode()
    path.write_bytes(raw)
    result = _invoke(role, str(path), ok=ok)
    assert path.read_bytes() == raw
    return result.get("version")


def test_progress_across_sessions(tmp_path: Path) -> None:
    marker = tmp_path / "private-marker"
    path = tmp_path / "state file.json"
    data: dict[str, object] = {
        "spec": {
            "issue": 1,
            "mode": "lite",
            "defect": False,
            "writer": "a",
            "architect": "b",
            "contract": f"Прочесть текст $(touch {marker})",
            "criteria": {"AC-01": "Сохранить текст"},
        }
    }
    _run("technical-writer", path, data)
    _run("architect", path, data)
    check = {"input": "X", "expected": "X", "test": "test_text"}
    data["plan"] = {"tester": "qa", "checks": {"AC-01": check}}
    canonical = json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    version = hashlib.sha256(canonical.encode()).hexdigest()
    assert _run("reviewer", path, data) == version
    data = dict(reversed(data.items()))
    assert _run("reviewer", path, data) == version
    data["developers"] = ["dev"]
    data["approval"] = {"approved": True, "version": version, "reviewer": "rev"}
    assert _run("developer", path, data) == version
    sha = "a" * 40
    data["report"] = {
        "sha": sha,
        "version": version,
        "passed": {"AC-01": "test_text passed"},
    }
    assert _run("tester", path, data) == version
    data["final"] = {
        "head": sha,
        "review_sha": sha,
        "ci_sha": sha,
        "approved": True,
        "ci_passed": True,
        "reviewer": "rev",
    }
    assert _run("integrator", path, data) == version
    check["input"] = "Y"
    _run("integrator", path, data, ok=False)
    assert not marker.exists()


_VALID = (
    b'{"spec":{"issue":1,"mode":"lite","defect":false,"writer":"w",'
    b'"architect":"a","contract":"private-marker","criteria":{"AC-01":"ok"}}}'
)


@pytest.mark.parametrize(
    "raw",
    [
        b"\xff",
        b"{",
        _VALID[:-1],
        _VALID.replace(b'"issue":1', b'"issue":1,"issue":1'),
        _VALID.replace(b'"issue":1', b'"issue":1,"extra":1'),
        _VALID.replace(b'"issue":1', b'"issue":true'),
        _VALID.replace(b'"issue":1', b'"issue":0'),
        _VALID.replace(b'"w"', b'" w"'),
        _VALID.replace(b"false", b'"true"'),
    ],
)
def test_bad_files(tmp_path: Path, raw: bytes) -> None:
    path = tmp_path / "input.json"
    path.write_bytes(raw)
    _invoke("technical-writer", str(path), ok=False)


def test_missing_input(tmp_path: Path) -> None:
    _invoke("developer", ok=False)
    _invoke("developer", str(tmp_path / "missing.json"), ok=False)
    path = tmp_path / "valid.json"
    path.write_bytes(_VALID)
    _invoke("technical-writer", str(path))
    _invoke("unknown", str(path), ok=False)


def test_interrupted_read(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def interrupt(*_args: object, **_kwargs: object) -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr(sys, "argv", ["agents", "technical-writer", "input.json"])
    monkeypatch.setattr(Path, "read_text", interrupt)
    assert main() != 0
    assert json.loads(capsys.readouterr().out)["ok"] is False
