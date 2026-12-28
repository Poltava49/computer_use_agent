# Copyright 2026 Computer Use Agent contributors
"""Perform one explicitly authorized, verified local development installation."""
# Standalone operator entry, deliberately excluded from the installed app bundle.
# ruff: noqa: INP001

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import plistlib
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from types import FrameType
    from typing import BinaryIO

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from computer_use_agent.trial_install import (
    BUNDLE_ID,
    IDENTITY,
    InstallError,
    InstallRequest,
    InstallResult,
    decode_request,
    dr_is_bound,
    install,
)

CommandRunner = Callable[[list[str], float], subprocess.CompletedProcess[bytes]]
AtomicReplace = Callable[[Path, Path, bool], None]
Clock = Callable[[], float]
APP_NAME = "Samantha Voice Trial.app"
EXECUTABLE = "Contents/MacOS/SamanthaVoiceTrial"
MAX_ENTRIES = 4096
MAX_BUNDLE_BYTES = 256 * 1024 * 1024
MAX_OUTPUT = 65536
READ_SECONDS = 15
SIGN_SECONDS = 60
CHUNK = 65536
INVALID = "invalid"
CHANGED = "changed"
UNAVAILABLE = "unavailable"
TIMEOUT = "timeout"
COMMAND_FAILED = "command_failed"
CANCELLED = "cancelled"
ATOMIC_RESULT = "atomic_result"
CLI_ARGUMENTS = 2


def _check(deadline: float, now: Clock) -> None:
    if now() >= deadline:
        raise InstallError(TIMEOUT)


def _canonical(path: Path) -> None:
    """Reject symlinks before resolving or opening any supplied path."""
    if not path.is_absolute():
        raise InstallError(INVALID)
    for component in [*reversed(path.parents), path]:
        if component.is_symlink():
            raise InstallError(INVALID)
    if path != path.resolve():
        raise InstallError(INVALID)


def _require_regular(descriptor: int) -> None:
    if not stat.S_ISREG(os.fstat(descriptor).st_mode):
        raise InstallError(INVALID)


def _open_regular(path: Path) -> BinaryIO:
    _canonical(path)
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        _require_regular(descriptor)
        return os.fdopen(descriptor, "rb")
    except BaseException:
        os.close(descriptor)
        raise


def _small_bytes(path: Path, limit: int, deadline: float, now: Clock) -> bytes:
    _check(deadline, now)
    with _open_regular(path) as stream:
        data = stream.read(limit + 1)
    _check(deadline, now)
    if len(data) > limit:
        raise InstallError(INVALID)
    return data


def _file_hash(path: Path, deadline: float, now: Clock) -> str:
    digest = hashlib.sha256()
    with _open_regular(path) as stream:
        before = os.fstat(stream.fileno())
        if before.st_size > MAX_BUNDLE_BYTES:
            raise InstallError(INVALID)
        total = 0
        while chunk := stream.read(CHUNK):
            _check(deadline, now)
            total += len(chunk)
            if total > MAX_BUNDLE_BYTES:
                raise InstallError(INVALID)
            digest.update(chunk)
        after = os.fstat(stream.fileno())
    if total != before.st_size or (before.st_size, before.st_mtime_ns) != (
        after.st_size,
        after.st_mtime_ns,
    ):
        raise InstallError(CHANGED)
    return digest.hexdigest()


def _bundle_entries(path: Path, deadline: float, now: Clock) -> list[Path]:
    _canonical(path)
    if not path.is_dir():
        raise InstallError(INVALID)
    entries = [path]
    for entry in path.rglob("*"):
        _check(deadline, now)
        if len(entries) >= MAX_ENTRIES:
            raise InstallError(INVALID)
        info = entry.lstat()
        if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
            raise InstallError(INVALID)
        entries.append(entry)
    return sorted(entries)


def snapshot_bundle(path: Path, deadline: float, now: Clock) -> str | None:
    """Hash bounded relative names, modes and bytes, excluding timestamps."""
    try:
        _check(deadline, now)
        _canonical(path)
        if not path.exists():
            return None
        digest = hashlib.sha256()
        size = 0
        for entry in _bundle_entries(path, deadline, now):
            _check(deadline, now)
            info = entry.lstat()
            relative = entry.relative_to(path).as_posix()
            kind = "d" if stat.S_ISDIR(info.st_mode) else "f"
            digest.update(f"{kind}:{stat.S_IMODE(info.st_mode)}:{relative}\0".encode())
            if kind == "f":
                size += info.st_size
                if size > MAX_BUNDLE_BYTES:
                    raise InstallError(INVALID)
                digest.update(f"{info.st_size}:".encode())
                digest.update(_file_hash(entry, deadline, now).encode())
        return digest.hexdigest()
    except OSError as error:
        raise InstallError(UNAVAILABLE) from error


def atomic_replace(source: Path, target: Path, replacing: bool) -> None:  # noqa: FBT001 - Frozen positional atomic ABI.
    """Dispatch exactly one macOS atomic swap or exclusive first rename."""
    if sys.platform != "darwin":
        raise InstallError(UNAVAILABLE)
    _canonical(source)
    _canonical(target)
    library = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
    rename = library.renameatx_np
    rename.argtypes = [
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    ]
    rename.restype = ctypes.c_int
    # Values from the installed macOS SDK sys/{fcntl,stdio}.h.
    flag = 0x2 if replacing else 0x4
    if rename(-2, os.fsencode(source), -2, os.fsencode(target), flag) != 0:
        raise InstallError(ATOMIC_RESULT)


def bounded_run(
    arguments: list[str],
    deadline: float,
    cancelled: Callable[[], bool] = lambda: False,
) -> subprocess.CompletedProcess[bytes]:
    """Capture bounded output and reap only this invocation's retained child."""
    _check(deadline, time.monotonic)
    environment = {
        key: os.environ[key] for key in ("HOME", "TMPDIR") if key in os.environ
    }
    environment.update({"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "C"})
    process = subprocess.Popen(  # noqa: S603 - Fixed OS argv at the adapter boundary.
        arguments,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=environment,
    )
    streams = [bytearray(), bytearray()]
    try:
        with selectors.DefaultSelector() as selector:
            for index, pipe in enumerate((process.stdout, process.stderr)):
                if pipe is None:
                    raise InstallError(UNAVAILABLE)
                selector.register(pipe, selectors.EVENT_READ, index)
            while selector.get_map():
                _check(deadline, time.monotonic)
                if cancelled():
                    raise InstallError(CANCELLED)
                for key, _ in selector.select(
                    min(0.1, max(0, deadline - time.monotonic()))
                ):
                    chunk = os.read(key.fd, CHUNK)
                    if not chunk:
                        selector.unregister(key.fileobj)
                    else:
                        streams[key.data].extend(chunk)
                        if len(streams[key.data]) > MAX_OUTPUT:
                            raise InstallError(COMMAND_FAILED)
            status = process.wait(timeout=max(0.01, deadline - time.monotonic()))
        return subprocess.CompletedProcess(
            arguments, status, bytes(streams[0]), bytes(streams[1])
        )
    except subprocess.TimeoutExpired as error:
        raise InstallError(TIMEOUT) from error
    finally:
        _reap_child(process)


def _reap_child(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.kill()
        process.wait(timeout=2)
    for pipe in (process.stdout, process.stderr):
        if pipe is not None:
            pipe.close()


class MacInstallPort:
    """Use fixed OS commands and a verified source/authority relationship."""

    def __init__(
        self,
        project_root: Path,
        home: Path,
        runner: CommandRunner,
        now: Clock,
        atomic: AtomicReplace,
    ) -> None:
        """Keep injected boundaries separate from the fixed operator CLI."""
        self.project_root = project_root
        self.home = home
        self.runner = runner
        self.now = now
        self.atomic = atomic
        self.request: InstallRequest | None = None
        self.authority: Path | None = None
        self.retained_stage: Path | None = None
        self._stage_inode: tuple[int, int] | None = None
        self.dispatched = False
        self._sign_started = False

    def _command(
        self, args: list[str], deadline: float, *, signing: bool = False
    ) -> bytes:
        _check(deadline, self.now)
        limit = SIGN_SECONDS if signing else READ_SECONDS
        result = self.runner(args, min(deadline, self.now() + limit))
        _check(deadline, self.now)
        if (
            result.returncode
            or len(result.stdout) > MAX_OUTPUT
            or len(result.stderr) > MAX_OUTPUT
        ):
            raise InstallError(COMMAND_FAILED)
        return result.stdout + b"\n" + result.stderr

    def _git_path(self, option: str, deadline: float) -> Path:
        data = self._command(
            [
                "/usr/bin/git",
                "-C",
                str(self.project_root),
                "rev-parse",
                "--path-format=absolute",
                option,
            ],
            deadline,
        )
        try:
            text = data.decode("utf-8").strip()
            if not text or "\n" in text or "\0" in text:
                raise InstallError(INVALID)
            path = Path(text)
            _canonical(path)
        except (UnicodeError, ValueError) as error:
            raise InstallError(INVALID) from error
        return path

    def _source_authority(self, deadline: float) -> Path:
        if any(
            name in os.environ
            for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")
        ):
            raise InstallError(INVALID)
        common = self._git_path("--git-common-dir", deadline)
        git_dir = self._git_path("--git-dir", deadline)
        if common.name != ".git" or not common.is_dir():
            raise InstallError(INVALID)
        if git_dir == common:
            if self.project_root != common.parent:
                raise InstallError(INVALID)
        else:
            if git_dir.parent != common / "worktrees" or not git_dir.is_dir():
                raise InstallError(INVALID)
            backlink = git_dir / "gitdir"
            _canonical(backlink)
            if (
                _small_bytes(backlink, MAX_ENTRIES, deadline, self.now)
                != (str(self.project_root / ".git") + "\n").encode()
            ):
                raise InstallError(INVALID)
            if (
                _small_bytes(
                    self.project_root / ".git", MAX_ENTRIES, deadline, self.now
                )
                .decode("utf-8")
                .strip()
                != f"gitdir: {git_dir}"
            ):
                raise InstallError(INVALID)
        return common.parent

    def _payload(self, bundle: Path, deadline: float) -> dict[str, str]:
        return {
            path.relative_to(bundle).as_posix(): _file_hash(path, deadline, self.now)
            for path in _bundle_entries(bundle, deadline, self.now)
            if path.is_file()
            and path.relative_to(bundle).as_posix() != EXECUTABLE
            and "_CodeSignature" not in path.relative_to(bundle).parts
        }

    def _source_payload(
        self, request: InstallRequest, deadline: float
    ) -> dict[str, str]:
        mapping = {
            "Contents/Info.plist": "native/voice_trial/Info.plist",
            "Contents/Resources/classify.py": "native/voice_trial/classify.py",
            "Contents/Resources/codex_plan.py": "native/voice_trial/codex_plan.py",
        }
        for module in (
            "__init__",
            "voice_cycle",
            "voice_trial",
            "codex_events",
            "codex_transport",
            "codex_runner",
        ):
            mapping[f"Contents/Resources/computer_use_agent/{module}.py"] = (
                f"src/computer_use_agent/{module}.py"
            )
        expected = {
            key: _file_hash(self.project_root / value, deadline, self.now)
            for key, value in mapping.items()
        }
        expected["Contents/Resources/python-path"] = hashlib.sha256(
            str(request.python_path).encode()
        ).hexdigest()
        return expected

    def _validate_paths(self, request: InstallRequest, deadline: float) -> None:
        for path in (
            self.project_root,
            self.home,
            request.candidate,
            request.target,
            request.python_path,
            request.attempt,
        ):
            _canonical(path)
        if request.target != self.home / "Applications" / APP_NAME:
            raise InstallError(INVALID)
        if not request.target.parent.is_dir() or not request.candidate.is_relative_to(
            self.project_root
        ):
            raise InstallError(INVALID)
        if request.candidate == self.project_root or not request.attempt.is_relative_to(
            self.project_root / "artifacts"
        ):
            raise InstallError(INVALID)
        if request.python_path.is_relative_to(
            self.project_root
        ) or request.python_path.is_relative_to(Path(tempfile.gettempdir()).resolve()):
            raise InstallError(INVALID)
        if (
            not os.access(request.python_path, os.X_OK)
            or _file_hash(request.python_path, deadline, self.now)
            != request.python_digest
        ):
            raise InstallError(CHANGED)

    def validate(self, request: InstallRequest, deadline: float) -> None:
        """Bind every payload file to the reviewed worktree before any mutation."""
        self._validate_paths(request, deadline)
        authority = self._source_authority(deadline)
        keychain = authority / ".local/signing/SamanthaDev.keychain-db"
        _canonical(keychain)
        if not keychain.is_file():
            raise InstallError(UNAVAILABLE)
        head = self._command(
            ["/usr/bin/git", "-C", str(self.project_root), "rev-parse", "HEAD"],
            deadline,
        )
        dirty = self._command(
            [
                "/usr/bin/git",
                "-C",
                str(self.project_root),
                "status",
                "--porcelain",
                "--untracked-files=normal",
            ],
            deadline,
        )
        if head.strip() != request.source_sha.encode() or dirty.strip():
            raise InstallError(CHANGED)
        if not (request.source_sha == request.review_sha == request.ci_sha):
            raise InstallError(INVALID)
        if self.snapshot(request.candidate, deadline) != request.candidate_digest:
            raise InstallError(CHANGED)
        expected = self._source_payload(request, deadline)
        if (
            dict(request.payload_hashes) != expected
            or self._payload(request.candidate, deadline) != expected
        ):
            raise InstallError(CHANGED)
        self._validate_normal(request, deadline)
        self.request = request
        self.authority = authority

    def _validate_normal(self, request: InstallRequest, deadline: float) -> None:
        metadata = plistlib.loads(
            _small_bytes(
                request.candidate / "Contents/Info.plist",
                MAX_OUTPUT,
                deadline,
                self.now,
            )
        )
        if (
            not isinstance(metadata, dict)
            or metadata.get("CFBundleIdentifier") != BUNDLE_ID
            or metadata.get("CFBundleExecutable") != "SamanthaVoiceTrial"
        ):
            raise InstallError(INVALID)
        self._command(
            [
                "/usr/bin/codesign",
                "--verify",
                "--deep",
                "--strict",
                str(request.candidate),
            ],
            deadline,
        )
        display = self._command(
            ["/usr/bin/codesign", "--display", "--verbose=4", str(request.candidate)],
            deadline,
        )
        if b"Signature=adhoc" not in display.splitlines():
            raise InstallError(INVALID)
        libraries = self._command(
            ["/usr/bin/otool", "-L", str(request.candidate / EXECUTABLE)], deadline
        )
        dependencies = libraries.decode("utf-8").splitlines()[1:]
        if not dependencies or any(
            not line.strip().startswith(("/usr/lib/", "/System/Library/"))
            for line in dependencies
            if line.strip()
        ):
            raise InstallError(INVALID)

    def snapshot(self, path: Path, deadline: float) -> str | None:
        """Read a bounded bundle without modifying it."""
        return snapshot_bundle(path, deadline, self.now)

    def running(self, deadline: float) -> bool:
        """Treat every query error as unavailable, never as process absence."""
        _check(deadline, self.now)
        result = self.runner(
            ["/usr/bin/pgrep", "-x", "SamanthaVoiceTrial"],
            min(deadline, self.now() + READ_SECONDS),
        )
        _check(deadline, self.now)
        if result.returncode not in (0, 1):
            raise InstallError(UNAVAILABLE)
        return result.returncode == 0

    def claim_attempt(self, marker: Path, deadline: float) -> None:
        """Leave a persistent exclusive marker before the first signing call."""
        _check(deadline, self.now)
        if self.request is None or marker != self.request.attempt:
            raise InstallError(INVALID)
        _canonical(marker)
        try:
            with marker.open("xb") as stream:
                stream.write(b"one-shot-install-attempt\n")
                stream.flush()
                os.fsync(stream.fileno())
        except FileExistsError as error:
            raise InstallError(INVALID) from error

    def stage(self, candidate: Path, target: Path, deadline: float) -> Path:
        """Copy only into an exclusively created sibling that will retain backup."""
        _check(deadline, self.now)
        if (
            self.request is None
            or (candidate, target) != (self.request.candidate, self.request.target)
            or self.retained_stage is not None
        ):
            raise InstallError(INVALID)
        _canonical(target.parent)
        stage = Path(
            tempfile.mkdtemp(
                prefix=".Samantha-backup-", suffix=".app", dir=target.parent
            )
        )
        self.retained_stage = stage
        info = stage.stat()
        self._stage_inode = (info.st_dev, info.st_ino)
        try:
            shutil.copytree(candidate, stage, symlinks=True, dirs_exist_ok=True)
            self._verify_copy(stage, deadline)
        except (OSError, InstallError):
            try:
                self.discard(stage, deadline)
            except (OSError, InstallError):
                # The CLI includes this retained reference for inspection.
                self.retained_stage = stage
            raise
        return stage

    def _verify_copy(self, stage: Path, deadline: float) -> None:
        if (
            self.request is None
            or self.snapshot(stage, deadline) != self.request.candidate_digest
        ):
            raise InstallError(CHANGED)

    def sign(self, stage: Path, deadline: float) -> None:
        """Use exactly the existing authority and one certificate-sign command."""
        if stage != self.retained_stage or self.authority is None or self._sign_started:
            raise InstallError(INVALID)
        self._sign_started = True
        _canonical(stage)
        self._command(
            [
                "/usr/bin/codesign",
                "--force",
                "--sign",
                IDENTITY,
                "--keychain",
                str(self.authority / ".local/signing/SamanthaDev.keychain-db"),
                "--timestamp=none",
                str(stage),
            ],
            deadline,
            signing=True,
        )

    def atomic_replace(
        self,
        stage: Path,
        target: Path,
        replacing: bool,  # noqa: FBT001 - The accepted port ABI is positional.
        deadline: float,
    ) -> None:
        """Mark dispatch before invoking the single injected native boundary."""
        _check(deadline, self.now)
        if (
            self.request is None
            or target != self.request.target
            or stage != self.retained_stage
            or self.dispatched
        ):
            raise InstallError(INVALID)
        self.dispatched = True
        self.atomic(stage, target, replacing)

    def verify(self, stage: Path, deadline: float) -> str:
        """Verify strict signature, exact public leaf and complete designated rule."""
        if self.request is None or stage not in (
            self.retained_stage,
            self.request.target,
        ):
            raise InstallError(INVALID)
        digest = self.snapshot(stage, deadline)
        if digest is None or self._payload(stage, deadline) != dict(
            self.request.payload_hashes
        ):
            raise InstallError(CHANGED)
        self._command(
            ["/usr/bin/codesign", "--verify", "--deep", "--strict", str(stage)],
            deadline,
        )
        display = self._command(
            ["/usr/bin/codesign", "--display", "--verbose=4", str(stage)], deadline
        )
        if (
            b"Signature=adhoc" in display.splitlines()
            or f"Identifier={BUNDLE_ID}".encode() not in display.splitlines()
        ):
            raise InstallError(INVALID)
        with tempfile.TemporaryDirectory(prefix="samantha-public-leaf-") as temporary:
            prefix = Path(temporary).resolve() / "leaf"
            self._command(
                [
                    "/usr/bin/codesign",
                    "--display",
                    f"--extract-certificates={prefix}",
                    str(stage),
                ],
                deadline,
            )
            leaf = prefix.with_name("leaf0")
            _canonical(leaf)
            data = _small_bytes(leaf, MAX_OUTPUT, deadline, self.now)
            if (
                not data
                or len(data) > MAX_OUTPUT
                or hashlib.sha1(data, usedforsecurity=False).hexdigest().upper()
                != IDENTITY
            ):
                raise InstallError(INVALID)
        rules = self._command(
            ["/usr/bin/codesign", "--display", "--requirements", "-", str(stage)],
            deadline,
        )
        lines = [
            line.removeprefix("designated => ")
            for line in rules.decode("utf-8").splitlines()
            if line.startswith("designated => ")
        ]
        if len(lines) != 1 or not dr_is_bound(lines[0]):
            raise InstallError(INVALID)
        if self.snapshot(stage, deadline) != digest:
            raise InstallError(CHANGED)
        return digest

    def discard(self, stage: Path, deadline: float) -> None:
        """Remove only the same exclusively created inode, never after dispatch."""
        _check(deadline, self.now)
        _canonical(stage)
        info = stage.stat()
        if (
            self.dispatched
            or stage != self.retained_stage
            or self._stage_inode != (info.st_dev, info.st_ino)
        ):
            raise InstallError(INVALID)
        shutil.rmtree(stage)
        self.retained_stage = None


def _read_request(args: list[str]) -> InstallRequest:
    if len(args) != CLI_ARGUMENTS or args[0] != "--execute":
        raise InstallError(INVALID)
    manifest = Path(args[1])
    _canonical(manifest)
    data = _small_bytes(
        manifest, MAX_OUTPUT, time.monotonic() + READ_SECONDS, time.monotonic
    )
    return decode_request(data)


def main(argv: list[str] | None = None) -> int:
    """Execute only after the caller has separately authorized this exact run."""
    args = sys.argv[1:] if argv is None else argv
    port: MacInstallPort | None = None
    try:
        request = _read_request(args)
        stop = threading.Event()

        def cancel(_signum: int, _frame: FrameType | None) -> None:
            stop.set()

        previous = {
            sig: signal.signal(sig, cancel) for sig in (signal.SIGINT, signal.SIGTERM)
        }
        try:
            port = MacInstallPort(
                Path(__file__).resolve().parents[2],
                Path.home(),
                lambda command, end: bounded_run(command, end, stop.is_set),
                time.monotonic,
                atomic_replace,
            )
            result = install(request, port, stop.is_set, time.monotonic)
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
    except InstallError as error:
        result = InstallResult("rejected", "validate", error.category, None, None, None)
    except Exception:  # noqa: BLE001 - Operator boundary returns a closed result for OS faults.
        # Do not publish filesystem errors, OS output or supplied arguments.
        result = InstallResult(
            "unknown" if port and port.dispatched else "rejected",
            "swap" if port and port.dispatched else "validate",
            "unavailable",
            None,
            None,
            None,
        )
    staging = result.staging or (port.retained_stage if port is not None else None)
    sys.stdout.write(
        json.dumps(
            {
                "status": result.status,
                "phase": result.phase,
                "error": result.error,
                "staging": str(staging) if staging is not None else None,
                "backup": str(result.backup) if result.backup is not None else None,
                "signed_digest": result.signed_digest,
            }
        )
        + "\n"
    )
    return 0 if result.status == "installed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
