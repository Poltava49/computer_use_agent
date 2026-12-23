# Copyright 2026 Computer Use Agent contributors

from __future__ import annotations

import math
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from types import SimpleNamespace

import pytest

from computer_use_agent import macos_native_clock as clock_module
from computer_use_agent.macos_native_clock import (
    MacOSClockBinding,
    _bind_source,
    _conservative_seconds,
    _deadline_ns,
    _official_builtin,
    _supported_info,
    _supported_runtime,
    create_macos_clock_profile,
)
from computer_use_agent.native_dispatch import (
    DomainUnavailable,
    NativeDeadlines,
    NativeInstant,
)

MAX_NS = 2**63 - 1
SECOND_READ = 2
TOTAL_READS = 3
SCALE = 1_000_000_000
ROUND_UP_NS = 299999999
ERROR = "Native clock unavailable"
MARKER = "private-clock-marker"


class Source:
    def __init__(self, value: object = 0) -> None:
        self.value = value
        self.calls = 0

    def __call__(self) -> object:
        self.calls += 1
        if isinstance(self.value, Exception):
            raise self.value
        return self.value


@pytest.mark.parametrize(
    "value", [0, 1, 999999999, SCALE, SCALE + 1, 2**53 - 1, 2**53, 2**53 + 1, MAX_NS]
)
def test_conservative_float_matches_exact_integer_predicate(value: int) -> None:
    seconds = _conservative_seconds(value)
    assert type(seconds) is float
    assert math.isfinite(seconds)
    numerator, denominator = seconds.as_integer_ratio()
    assert numerator * SCALE <= value * denominator
    assert seconds >= 0


@pytest.mark.parametrize("value", [True, -1, 1.0, MAX_NS + 1, "1", None])
def test_invalid_ns_never_coerces(value: object) -> None:
    with pytest.raises(ValueError, match=ERROR):
        _conservative_seconds(value)
    assert type(_bind_source(Source(value))) is DomainUnavailable


def test_original_deadline_uses_rational_floor() -> None:
    assert _deadline_ns(0.3) == ROUND_UP_NS
    assert int(0.3 * SCALE) != ROUND_UP_NS
    for value in [
        math.nextafter(0.3, 0),
        0.3,
        math.nextafter(0.3, math.inf),
        1.0,
        5,
        0.0,
        -0.0,
    ]:
        numerator, denominator = value.as_integer_ratio()
        assert _deadline_ns(value) == numerator * SCALE // denominator


@pytest.mark.parametrize(
    "value", [True, -1, -0.1, float("nan"), float("inf"), 10**400, object(), "1"]
)
def test_bad_deadline_is_closed(value: object) -> None:
    assert _deadline_ns(value) is None


def test_exact_binding_original_cutoffs_and_worker_source() -> None:
    source = Source(SCALE)
    binding = _bind_source(source)
    assert isinstance(binding, MacOSClockBinding)
    clock, bridge = binding.clock, binding.profile.bridge
    assert bridge.bound_owner_clock is clock
    assert binding.profile.domain_token is bridge.recognized_domain_token
    assert binding.profile.epoch_token is bridge.recognized_epoch_token
    deadlines = bridge.translate_owner_deadlines(5.0, 10.0)
    assert isinstance(deadlines, NativeDeadlines)
    source.value = 20 * SCALE
    with ThreadPoolExecutor(max_workers=1) as pool:
        value = pool.submit(bridge.native_now).result(timeout=2)
    assert type(value) is NativeInstant
    assert value.ticks == source.value
    assert bridge.translate_owner_deadlines(5.0, 10.0) == deadlines
    assert binding.clock() == float(source.value // SCALE)


def test_source_failure_is_latched_and_tracebacks_are_safe() -> None:
    source = Source(SCALE)
    binding = _bind_source(source)
    assert isinstance(binding, MacOSClockBinding)
    source.value = RuntimeError(MARKER)
    with pytest.raises(ValueError, match=ERROR) as caught:
        binding.clock()
    assert MARKER not in "".join(traceback.format_exception(caught.value))
    assert caught.value.__context__ is None
    calls = source.calls
    source.value = 2 * SCALE
    assert type(binding.profile.bridge.native_now()) is DomainUnavailable
    with pytest.raises(ValueError, match=ERROR):
        binding.clock()
    assert source.calls == calls


def test_regression_is_not_replaced_by_last_sample() -> None:
    source = Source(SCALE)
    binding = _bind_source(source)
    assert isinstance(binding, MacOSClockBinding)
    source.value = SCALE - 1
    assert type(binding.profile.bridge.native_now()) is DomainUnavailable
    source.value = SCALE + 1
    with pytest.raises(ValueError, match=ERROR):
        binding.clock()


def test_owner_affinity_does_not_make_native_read_call_owner_clock() -> None:
    source = Source(SCALE)
    binding = _bind_source(source)
    assert isinstance(binding, MacOSClockBinding)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with pytest.raises(ValueError, match=ERROR):
            pool.submit(binding.clock).result(timeout=2)
        result = pool.submit(binding.profile.bridge.native_now).result(timeout=2)
        rejected = pool.submit(
            binding.profile.bridge.translate_owner_deadlines, 5.0, 10.0
        ).result(timeout=2)
    assert type(result) is NativeInstant
    assert type(rejected) is DomainUnavailable
    assert binding.clock() == 1.0


def test_factory_rejects_parameters_before_reading_source() -> None:
    with pytest.raises(ValueError, match=ERROR) as caught:
        create_macos_clock_profile(**{MARKER: Source()})
    assert MARKER not in str(caught.value)


def test_conservative_clock_is_monotonic_over_signed63_grid() -> None:
    values = {0, MAX_NS}
    for exponent in range(63):
        values.update(
            value
            for value in [2**exponent - 1, 2**exponent, 2**exponent + 1]
            if 0 <= value <= MAX_NS
        )
    values.update(MAX_NS * index // 1001 for index in range(1002))
    previous = 0.0
    for value in sorted(values):
        current = _conservative_seconds(value)
        numerator, denominator = current.as_integer_ratio()
        assert numerator * SCALE <= value * denominator
        assert current >= previous
        previous = current


class Hostile:
    def __eq__(self, _other: object) -> bool:
        raise RuntimeError(MARKER)

    def __float__(self) -> float:
        raise RuntimeError(MARKER)

    def __repr__(self) -> str:
        raise RuntimeError(MARKER)

    __hash__ = None  # type: ignore[assignment]


def test_hostile_values_are_rejected_without_coercion_or_raw_tracebacks() -> None:
    with pytest.raises(ValueError, match=ERROR) as caught:
        _conservative_seconds(Hostile())
    assert caught.value.__context__ is None
    assert MARKER not in "".join(traceback.format_exception(caught.value))
    assert _deadline_ns(Hostile()) is None
    assert type(_bind_source(Source(Hostile()))) is DomainUnavailable


def test_strict_subclasses_do_not_cross_numeric_boundary() -> None:
    class Integer(int):
        pass

    class Float(float):
        pass

    for value in [Integer(1), Float(1.0)]:
        with pytest.raises(ValueError, match=ERROR):
            _conservative_seconds(value)
        assert _deadline_ns(value) is None


def test_deadline_signed63_and_underflow_boundaries() -> None:
    for value in [
        math.nextafter(MAX_NS / SCALE, 0),
        MAX_NS / SCALE,
        math.nextafter(MAX_NS / SCALE, math.inf),
    ]:
        numerator, denominator = value.as_integer_ratio()
        exact = numerator * SCALE // denominator
        assert _deadline_ns(value) == (exact if exact <= MAX_NS else None)
    assert _deadline_ns(math.nextafter(0.0, math.inf)) == 0


class GateLock:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.counter = threading.Lock()
        self.attempts = 0
        self.second_attempt = threading.Event()

    def __enter__(self) -> None:
        with self.counter:
            self.attempts += 1
            if self.attempts == SECOND_READ:
                self.second_attempt.set()
        self.lock.acquire()

    def __exit__(self, *_args: object) -> None:
        self.lock.release()


def test_source_reads_are_serialized_across_real_threads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered, release = threading.Event(), threading.Event()
    calls = 0

    def source() -> int:
        nonlocal calls
        calls += 1
        if calls == SECOND_READ:
            entered.set()
            assert release.wait(timeout=2)
        return calls

    binding = _bind_source(source)
    assert isinstance(binding, MacOSClockBinding)
    gate = GateLock()
    # Audit the private synchronization boundary without adding a source/lock
    # injection parameter to the public factory.
    monkeypatch.setattr(binding.clock._backend, "_lock", gate)  # noqa: SLF001
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(binding.profile.bridge.native_now)
        try:
            assert entered.wait(timeout=2)
            second = pool.submit(binding.profile.bridge.native_now)
            assert gate.second_attempt.wait(timeout=2)
            assert calls == SECOND_READ
        finally:
            release.set()
        assert isinstance(first.result(timeout=2), NativeInstant)
        assert isinstance(second.result(timeout=2), NativeInstant)
    assert calls == TOTAL_READS


def test_binding_is_immutable_exact_and_safe() -> None:
    first, second = _bind_source(Source(SCALE)), _bind_source(Source(SCALE))
    assert isinstance(first, MacOSClockBinding)
    assert isinstance(second, MacOSClockBinding)
    assert first.clock is not second.clock
    assert first.profile.domain_token is not second.profile.domain_token
    assert first.profile.epoch_token is not second.profile.epoch_token
    with pytest.raises(FrozenInstanceError):
        first.clock = second.clock  # type: ignore[misc]
    with pytest.raises(ValueError, match=ERROR):
        MacOSClockBinding(first.clock, second.profile)
    with pytest.raises(ValueError, match=ERROR) as caught:
        MacOSClockBinding(**{MARKER: MARKER})
    assert MARKER not in repr(first)
    assert MARKER not in str(caught.value)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("implementation", "unknown"),
        ("implementation", Hostile()),
        ("monotonic", 1),
        ("adjustable", 0),
        ("resolution", 0.0),
        ("resolution", float("nan")),
        ("resolution", float("inf")),
    ],
)
def test_clock_info_rejects_bad_source_without_coercion(
    field: str, value: object
) -> None:
    info = SimpleNamespace(
        implementation="mach_absolute_time()",
        monotonic=True,
        adjustable=False,
        resolution=1e-9,
    )
    setattr(info, field, value)
    assert not _supported_info(info)


def test_factory_unsupported_platform_does_not_read_clocks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbid(*_args: object) -> object:
        raise AssertionError(MARKER)

    monkeypatch.setattr(sys, "platform", "unsupported")
    monkeypatch.setattr(time, "monotonic_ns", forbid)
    assert type(create_macos_clock_profile()) is DomainUnavailable


def test_factory_rejects_unknown_callable_and_sanitizes_probe_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(clock_module, "_supported_runtime", lambda: True)
    source = Source(SCALE)
    monkeypatch.setattr(time, "monotonic_ns", source)
    assert type(create_macos_clock_profile()) is DomainUnavailable
    assert source.calls == 0
    monkeypatch.setattr(clock_module, "_official_builtin", lambda *_args: True)

    def broken_probe(_name: str) -> object:
        raise RuntimeError(MARKER)

    monkeypatch.setattr(time, "get_clock_info", broken_probe)
    result = create_macos_clock_profile()
    assert type(result) is DomainUnavailable
    assert source.calls == 0
    assert MARKER not in repr(result)


def test_owner_runtime_metadata_shape_is_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "implementation", SimpleNamespace(name=Hostile()))
    assert not _supported_runtime()


@pytest.mark.parametrize(
    ("platform", "name", "major", "minor", "supported"),
    [
        ("darwin", "cpython", 3, 12, True),
        ("darwin", "cpython", 3, 11, False),
        ("darwin", "pypy", 3, 12, False),
        ("linux", "cpython", 3, 12, False),
        ("darwin", Hostile(), 3, 12, False),
        ("darwin", "cpython", True, 12, False),
    ],
)
def test_runtime_admission_is_explicit(
    monkeypatch: pytest.MonkeyPatch,
    *,
    platform: str,
    name: object,
    major: object,
    minor: int,
    supported: bool,
) -> None:
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(sys, "implementation", SimpleNamespace(name=name))
    monkeypatch.setattr(sys, "version_info", SimpleNamespace(major=major, minor=minor))
    assert _supported_runtime() is supported


def test_fixed_reader_checks_never_accept_arbitrary_callable() -> None:
    assert _official_builtin(time.monotonic_ns, "monotonic_ns")
    assert not _official_builtin(time.time_ns, "monotonic_ns")
    assert not _official_builtin(Source(SCALE), "monotonic_ns")
    assert not _official_builtin(Hostile(), "monotonic_ns")
