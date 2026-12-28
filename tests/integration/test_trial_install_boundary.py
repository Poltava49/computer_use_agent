# Copyright 2026 Computer Use Agent contributors
"""Exercise the fixed installer only with owned files and synthetic commands."""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO, Protocol, Self, cast

import pytest

from computer_use_agent.trial_install import (
    BUNDLE_ID,
    IDENTITY,
    InstallError,
    InstallPort,
    InstallRequest,
)

if TYPE_CHECKING:
    from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
DEADLINE = 180.0
READ_SENTINEL = 4097
CommandRunner = Callable[[list[str], float], subprocess.CompletedProcess[bytes]]


class InjectedPort(InstallPort, Protocol):
    runner: CommandRunner

    def _validate_normal(self, request: InstallRequest, deadline: float) -> None: ...


def adapter_module() -> ModuleType:
    path = ROOT / "native/voice_trial/install_candidate.py"
    spec = importlib.util.spec_from_file_location("owned_install_adapter", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_owned_snapshot_binds_bytes_and_mode_not_mtime(tmp_path: Path) -> None:
    module = adapter_module()
    root = tmp_path.resolve() / "fake.app"
    root.mkdir()
    value = root / "owned"
    value.write_bytes(b"first")
    first = module.snapshot_bundle(root, DEADLINE, lambda: 0.0)
    assert isinstance(first, str)
    os.utime(value, (123456, 123456))
    assert module.snapshot_bundle(root, DEADLINE, lambda: 0.0) == first
    value.write_bytes(b"second")
    changed = module.snapshot_bundle(root, DEADLINE, lambda: 0.0)
    assert changed != first
    value.chmod(0o700)
    assert module.snapshot_bundle(root, DEADLINE, lambda: 0.0) != changed
    assert (
        module.snapshot_bundle(root.parent / "missing", DEADLINE, lambda: 0.0) is None
    )


def test_owned_snapshot_rejects_symlink_and_fifo_without_open(tmp_path: Path) -> None:
    module = adapter_module()
    root = tmp_path.resolve() / "fake.app"
    root.mkdir()
    sibling = root.parent / "sibling"
    sibling.write_bytes(b"unchanged")
    link = root / "linked"
    link.symlink_to(sibling)
    with pytest.raises(InstallError):
        module.snapshot_bundle(root, DEADLINE, lambda: 0.0)
    link.unlink()
    os.mkfifo(root / "fifo")
    with pytest.raises(InstallError):
        module.snapshot_bundle(root, DEADLINE, lambda: 0.0)
    assert sibling.read_bytes() == b"unchanged"


def test_owned_snapshot_rejects_sparse_oversize_before_read(tmp_path: Path) -> None:
    module = adapter_module()
    root = tmp_path.resolve() / "fake.app"
    root.mkdir()
    with (root / "huge").open("wb") as stream:
        stream.truncate(256 * 1024 * 1024 + 1)
    with pytest.raises(InstallError):
        module.snapshot_bundle(root, DEADLINE, lambda: 0.0)


def test_manifest_fifo_does_not_block_operator_entry(tmp_path: Path) -> None:
    fifo = tmp_path.resolve() / "manifest-fifo"
    os.mkfifo(fifo)
    process = subprocess.Popen(  # noqa: S603
        [
            sys.executable,
            "-I",
            "-B",
            str(ROOT / "native/voice_trial/install_candidate.py"),
            "--execute",
            str(fifo),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        stdout, stderr = process.communicate(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate(timeout=3)
        pytest.fail("Owned FIFO manifest blocked before file-kind validation")
    assert process.returncode != 0
    assert stderr == b""
    assert b'"status": "rejected"' in stdout
    assert b'"error": "invalid"' in stdout


def test_owned_snapshot_stops_eager_enumeration_at_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = adapter_module()
    root = tmp_path.resolve() / "fake.app"
    root.mkdir()
    value = root / "owned"
    value.write_bytes(b"first")
    visited = 0

    def entries(_path: Path, _pattern: str) -> Iterator[Path]:
        nonlocal visited
        for _ in range(5000):
            visited += 1
            yield value

    monkeypatch.setattr(Path, "rglob", entries)
    with contextlib.suppress(InstallError):
        module.snapshot_bundle(root, DEADLINE, lambda: 0.0)
    assert visited <= READ_SENTINEL


def test_owned_snapshot_stops_growing_file_at_byte_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = adapter_module()
    root = tmp_path.resolve() / "fake.app"
    root.mkdir()
    value = root / "growing"
    value.write_bytes(b"x")
    original = Path.open
    reads = 0
    chunk = b"x" * 65536

    class Growing:
        def __init__(self, base: BinaryIO) -> None:
            self.base = base

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *_args: object) -> None:
            self.base.close()

        def fileno(self) -> int:
            return self.base.fileno()

        def read(self, _size: int) -> bytes:
            nonlocal reads
            reads += 1
            if reads > READ_SENTINEL:
                msg = "Read past accepted byte bound"
                raise AssertionError(msg)
            return chunk

    def opened(path: Path, mode: str = "r") -> object:
        base = original(path, mode)
        return Growing(cast("BinaryIO", base)) if path == value else base

    original_fdopen = module.os.fdopen
    wanted = value.stat()

    def fdopened(fd: int, mode: str = "r") -> object:
        info = os.fstat(fd)
        base = original_fdopen(fd, mode)
        if (info.st_dev, info.st_ino) == (wanted.st_dev, wanted.st_ino):
            return Growing(cast("BinaryIO", base))
        return base

    monkeypatch.setattr(Path, "open", opened)
    monkeypatch.setattr(module.os, "fdopen", fdopened)
    with pytest.raises(InstallError):
        module.snapshot_bundle(root, DEADLINE, lambda: 0.0)
    assert reads > 0
    assert reads <= READ_SENTINEL


def recording_runner(
    source: Path, common: Path, git_dir: Path, candidate: Path, calls: list[list[str]]
) -> CommandRunner:
    def commands(
        args: list[str], deadline: float
    ) -> subprocess.CompletedProcess[bytes]:
        assert deadline <= DEADLINE
        calls.append(args)
        data = b""
        if args[0] == "/usr/bin/git":
            assert args[1:3] == ["-C", str(source)]
            if args[-1] == "--git-common-dir":
                data = str(common).encode()
            elif args[-1] == "--git-dir":
                data = str(git_dir).encode()
            elif args[-1] == "HEAD":
                data = b"a" * 40
        elif args[0] == "/usr/bin/otool":
            data = b"owned executable:\n\t/usr/lib/libSystem.B.dylib (version 1)\n"
        elif "--verbose=4" in args:
            data = (
                b"Signature=adhoc\n"
                if args[-1] == str(candidate)
                else f"Identifier={BUNDLE_ID}\nAuthority=owned\n".encode()
            )
        elif any(arg.startswith("--extract-certificates=") for arg in args):
            prefix = next(
                arg.split("=", 1)[1]
                for arg in args
                if arg.startswith("--extract-certificates=")
            )
            Path(prefix + "0").write_bytes(b"synthetic wrong public leaf")
        return subprocess.CompletedProcess(args, 0, data, b"")

    return commands


def prepared_port(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[ModuleType, InstallRequest, InjectedPort, list[list[str]], Path]:
    module = adapter_module()
    root = tmp_path.resolve()
    source, authority, home = (
        root / "source-worktree",
        root / "authority",
        root / "home",
    )
    common = authority / ".git"
    git_dir = common / "worktrees/source-worktree"
    for path in [
        source / "artifacts",
        home / "Applications",
        git_dir,
        authority / ".local/signing",
        root / "disposable",
    ]:
        path.mkdir(parents=True)
    (git_dir / "gitdir").write_text(str(source / ".git") + "\n")
    (source / ".git").write_text("gitdir: " + str(git_dir) + "\n")
    (authority / ".local/signing/SamanthaDev.keychain-db").write_bytes(
        b"not a keychain"
    )
    python = home / "stable-python"
    python.write_bytes(b"synthetic interpreter never executed")
    python.chmod(0o700)
    candidate = source / "artifacts/Candidate.app"
    mappings = {
        "Contents/Info.plist": "native/voice_trial/Info.plist",
        "Contents/Resources/classify.py": "native/voice_trial/classify.py",
        "Contents/Resources/codex_plan.py": "native/voice_trial/codex_plan.py",
    }
    for name in [
        "__init__",
        "voice_cycle",
        "voice_trial",
        "codex_events",
        "codex_transport",
        "codex_runner",
    ]:
        mappings[f"Contents/Resources/computer_use_agent/{name}.py"] = (
            f"src/computer_use_agent/{name}.py"
        )
    for destination, original in mappings.items():
        for path in [source / original, candidate / destination]:
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / original, path)
    (candidate / "Contents/Resources/python-path").write_text(str(python))
    executable = candidate / "Contents/MacOS/SamanthaVoiceTrial"
    executable.parent.mkdir()
    executable.write_bytes(b"synthetic executable never executed")
    payload = tuple(
        sorted(
            (
                p.relative_to(candidate).as_posix(),
                hashlib.sha256(p.read_bytes()).hexdigest(),
            )
            for p in candidate.rglob("*")
            if p.is_file() and p != executable
        )
    )
    calls: list[list[str]] = []

    commands = recording_runner(source, common, git_dir, candidate, calls)

    # Simulate the durable runtime policy using only an owned non-executed file.
    monkeypatch.setattr(module.tempfile, "gettempdir", lambda: str(root / "disposable"))
    value = InstallRequest(
        candidate,
        home / "Applications/Samantha Voice Trial.app",
        "a" * 40,
        "a" * 40,
        "a" * 40,
        module.snapshot_bundle(candidate, DEADLINE, lambda: 0.0),
        None,
        payload,
        python,
        hashlib.sha256(python.read_bytes()).hexdigest(),
        source / "artifacts/attempt",
    )
    port = module.MacInstallPort(
        source, home, commands, lambda: 0.0, lambda _a, _b, _c: None
    )
    return module, value, port, calls, authority


def test_source_authority_binding_and_fixed_sign_argv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, value, port, calls, authority = prepared_port(tmp_path, monkeypatch)
    port.validate(value, DEADLINE)
    port.claim_attempt(value.attempt, DEADLINE)
    with pytest.raises(InstallError):
        port.claim_attempt(value.attempt, DEADLINE)
    stage = port.stage(value.candidate, value.target, DEADLINE)
    assert (
        module.snapshot_bundle(stage, DEADLINE, lambda: 0.0) == value.candidate_digest
    )
    port.sign(stage, DEADLINE)
    sign = [args for args in calls if "--sign" in args]
    assert sign == [
        [
            "/usr/bin/codesign",
            "--force",
            "--sign",
            IDENTITY,
            "--keychain",
            str(authority / ".local/signing/SamanthaDev.keychain-db"),
            "--timestamp=none",
            str(stage),
        ]
    ]
    with pytest.raises(InstallError):
        port.sign(stage, DEADLINE)
    assert len([args for args in calls if "--sign" in args]) == 1
    assert value.attempt.exists()
    assert not value.target.exists()
    with pytest.raises(InstallError):
        port.verify(stage, DEADLINE)
    extraction = [
        arg
        for args in calls
        for arg in args
        if arg.startswith("--extract-certificates=")
    ]
    assert len(extraction) == 1
    assert all("--extract-certificates" not in args for args in calls)
    assert not value.target.exists()


def test_bad_git_backlink_rejects_before_sign(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, value, port, calls, authority = prepared_port(tmp_path, monkeypatch)
    (authority / ".git/worktrees/source-worktree/gitdir").write_text(
        "/wrong/backlink\n"
    )
    with pytest.raises(InstallError):
        port.validate(value, DEADLINE)
    assert not any("--sign" in args for args in calls)
    assert not value.attempt.exists()


def test_os_command_boundary_removes_git_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = adapter_module()
    monkeypatch.setenv("GIT_DIR", "PRIVATE_SYNTHETIC_GIT_CANARY")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "999")
    result = module.bounded_run(
        [
            sys.executable,
            "-I",
            "-c",
            "import os; print(sum(k.startswith('GIT_') for k in os.environ))",
        ],
        time.monotonic() + 10,
    )
    assert result.returncode == 0
    assert result.stdout == b"0\n"
    assert result.stderr == b""


def test_sign_failure_has_no_retry_or_raw_canary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, value, port, calls, _ = prepared_port(tmp_path, monkeypatch)
    port.validate(value, DEADLINE)
    stage = port.stage(value.candidate, value.target, DEADLINE)
    observed: list[list[str]] = []

    def failed(args: list[str], _deadline: float) -> subprocess.CompletedProcess[bytes]:
        observed.append(args)
        return subprocess.CompletedProcess(
            args, 77, b"PRIVATE_CANARY", b"PRIVATE_CANARY"
        )

    port.runner = failed
    with pytest.raises(InstallError) as error:
        port.sign(stage, DEADLINE)
    assert "PRIVATE_CANARY" not in str(error.value)
    with pytest.raises(InstallError):
        port.sign(stage, DEADLINE)
    assert len(observed) == 1
    assert not value.target.exists()
    assert not any("--sign" in args for args in calls)


def test_normal_metadata_rejects_replaced_fifo_without_unbounded_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reject a post-inventory FIFO before any potentially blocking plain read."""
    _, value, port, calls, _ = prepared_port(tmp_path, monkeypatch)
    metadata = value.candidate / "Contents/Info.plist"
    metadata.unlink()
    os.mkfifo(metadata)
    original = Path.read_bytes
    unsafe_reads = 0

    def reject_unbounded_read(path: Path) -> bytes:
        nonlocal unsafe_reads
        if path == metadata:
            unsafe_reads += 1
            # Never open the FIFO in the test process; expose the unsafe seam.
            raise AssertionError
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", reject_unbounded_read)
    with pytest.raises(InstallError):
        # Inventory already passed; isolate its subsequent metadata read boundary.
        port._validate_normal(value, DEADLINE)  # noqa: SLF001
    assert unsafe_reads == 0
    assert calls == []
    assert not value.target.exists()
    assert not value.attempt.exists()
