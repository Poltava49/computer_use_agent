# Copyright 2026 Computer Use Agent contributors

"""Bind fixed CPython macOS nanoseconds to conservative private permit clocks."""

from __future__ import annotations

import math
import sys
import threading
import time
from dataclasses import dataclass
from types import BuiltinFunctionType, SimpleNamespace
from typing import TYPE_CHECKING, Never

from computer_use_agent.native_dispatch import (
    DomainUnavailable,
    NativeDeadlines,
    NativeInstant,
    NativeProfile,
)

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["MacOSClockBinding", "create_macos_clock_profile"]

_SCALE = 1_000_000_000
_MAX_NS = 2**63 - 1
_ERROR = "Native clock unavailable"
_BINDING_FIELDS = ("clock", "profile")


def _invalid() -> Never:
    raise ValueError(_ERROR) from None


class _Private:
    __slots__ = ()

    def __repr__(self) -> str:
        return "<private native clock>"


def _valid_ns(value: object) -> bool:
    return type(value) is int and 0 <= value <= _MAX_NS


def _conservative_seconds(value: object) -> float:
    if type(value) is not int or not _valid_ns(value):
        _invalid()
    seconds = value / _SCALE
    numerator, denominator = seconds.as_integer_ratio()
    if numerator * _SCALE > value * denominator:
        seconds = math.nextafter(seconds, -math.inf)
    numerator, denominator = seconds.as_integer_ratio()
    if seconds < 0 or numerator * _SCALE > value * denominator:
        _invalid()
    return seconds


def _deadline_ns(value: object) -> int | None:
    if type(value) is int:
        return value * _SCALE if 0 <= value <= _MAX_NS // _SCALE else None
    if type(value) is not float or not math.isfinite(value) or value < 0:
        return None
    numerator, denominator = value.as_integer_ratio()
    cutoff = numerator * _SCALE // denominator
    return cutoff if 0 <= cutoff <= _MAX_NS else None


class _Backend(_Private):
    """Serialize concrete samples and irreversibly latch invalid source state."""

    def __init__(self, reader: Callable[[], object]) -> None:
        """Retain an internal reader; public factory selects its fixed builtin."""
        self._reader = reader
        self._lock = threading.Lock()
        self._last = 0
        self._failed = False

    @property
    def failed(self) -> bool:
        """Read failure state without touching the source."""
        with self._lock:
            return self._failed

    def sample(self) -> int | None:
        """Return a fresh exact bounded sample, with no exception context escape."""
        with self._lock:
            if self._failed:
                return None
            try:
                value = self._reader()
            except Exception:  # noqa: BLE001
                # Return across the exception boundary before raising any public
                # diagnostic, so its traceback/context cannot retain raw errors.
                self._failed = True
                return None
            if type(value) is not int or not _valid_ns(value) or value < self._last:
                self._failed = True
                return None
            self._last = value
            return value


class MacOSOwnerClock(_Private):
    """Read conservative seconds only on the binding's original owner thread."""

    def __init__(self, backend: _Backend) -> None:
        """Keep one concrete backend and the original owner thread identity."""
        if type(backend) is not _Backend:
            _invalid()
        self._backend = backend
        self._thread = threading.current_thread()

    def __call__(self) -> float:
        """Return finite seconds or a fixed context-free error."""
        if threading.current_thread() is not self._thread:
            _invalid()
        value = self._backend.sample()
        if value is None:
            _invalid()
        return _conservative_seconds(value)


class _MacOSClockBridge(_Private):
    """Read the same concrete backend without invoking the generic clock."""

    def __init__(self, clock: MacOSOwnerClock, backend: _Backend) -> None:
        """Bind only the exact owner clock and its exact backend context."""
        if (
            type(clock) is not MacOSOwnerClock
            or type(backend) is not _Backend
            or clock._backend is not backend  # noqa: SLF001
        ):
            _invalid()
        self._clock, self._backend = clock, backend
        self._thread = threading.current_thread()
        self._domain, self._epoch = object(), object()

    @property
    def bound_owner_clock(self) -> MacOSOwnerClock:
        """Return the exact clock capability given to the owner Session."""
        return self._clock

    @property
    def recognized_domain_token(self) -> object:
        """Return this binding's exact recognized domain."""
        return self._domain

    @property
    def recognized_epoch_token(self) -> object:
        """Return this binding's exact recognized epoch."""
        return self._epoch

    def translate_owner_deadlines(
        self, deadline: float, expiry: float
    ) -> NativeDeadlines | DomainUnavailable:
        """Floor original absolute cutoffs exactly, without reading now."""
        if threading.current_thread() is not self._thread or self._backend.failed:
            return DomainUnavailable()
        request_ns, expiry_ns = _deadline_ns(deadline), _deadline_ns(expiry)
        if request_ns is None or expiry_ns is None:
            return DomainUnavailable()
        return NativeDeadlines(
            NativeInstant(self._domain, self._epoch, request_ns),
            NativeInstant(self._domain, self._epoch, expiry_ns),
        )

    def native_now(self) -> NativeInstant | DomainUnavailable:
        """Read concrete native ns on any thread; never call the owner Clock."""
        value = self._backend.sample()
        if value is None:
            return DomainUnavailable()
        return NativeInstant(self._domain, self._epoch, value)


@dataclass(frozen=True, repr=False, init=False)
class MacOSClockBinding(_Private):
    """Keep the immutable private owner clock and exact native profile pair."""

    clock: MacOSOwnerClock
    profile: NativeProfile

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Reject forged shape/binding without including supplied inputs."""
        if len(args) > len(_BINDING_FIELDS) or set(kwargs) - set(_BINDING_FIELDS):
            _invalid()
        values = dict(kwargs)
        for name, value in zip(_BINDING_FIELDS, args, strict=False):
            if name in values:
                _invalid()
            values[name] = value
        clock, profile = values.get("clock"), values.get("profile")
        if (
            type(clock) is not MacOSOwnerClock
            or type(profile) is not NativeProfile
            or type(profile.bridge) is not _MacOSClockBridge
            or profile.bridge.bound_owner_clock is not clock
        ):
            _invalid()
        object.__setattr__(self, "clock", clock)
        object.__setattr__(self, "profile", profile)


def _bind_source(reader: Callable[[], object]) -> MacOSClockBinding | DomainUnavailable:
    """Build internal synthetic fixtures; the public factory never accepts a reader."""
    backend = _Backend(reader)
    if backend.sample() is None:
        return DomainUnavailable()
    clock = MacOSOwnerClock(backend)
    bridge = _MacOSClockBridge(clock, backend)
    return MacOSClockBinding(clock, NativeProfile(bridge))


def _official_builtin(value: object, name: str) -> bool:
    return (
        type(value) is BuiltinFunctionType
        and type(value.__module__) is str
        and type(value.__name__) is str
        and value.__module__ == "time"
        and value.__name__ == name
    )


def _supported_info(info: object) -> bool:
    if type(info) is not SimpleNamespace:
        return False
    implementation = getattr(info, "implementation", None)
    monotonic = getattr(info, "monotonic", None)
    adjustable = getattr(info, "adjustable", None)
    resolution = getattr(info, "resolution", None)
    return (
        type(implementation) is str
        and implementation == "mach_absolute_time()"
        and monotonic is True
        and adjustable is False
        and type(resolution) is float
        and math.isfinite(resolution)
        and resolution > 0
    )


def _supported_runtime() -> bool:
    try:
        platform = sys.platform
        name = sys.implementation.name
        major, minor = sys.version_info.major, sys.version_info.minor
    except Exception:  # noqa: BLE001
        return False
    return (
        type(platform) is str
        and platform == "darwin"
        and type(name) is str
        and name == "cpython"
        and type(major) is int
        and type(minor) is int
        and (major, minor) >= (3, 12)
    )


def create_macos_clock_profile(
    *args: object, **kwargs: object
) -> MacOSClockBinding | DomainUnavailable:
    """Explicitly bind the fixed official CPython macOS source, with no fallback."""
    if args or kwargs:
        _invalid()
    if not _supported_runtime():
        return DomainUnavailable()
    reader, probe = time.monotonic_ns, time.get_clock_info
    if not _official_builtin(reader, "monotonic_ns") or not _official_builtin(
        probe, "get_clock_info"
    ):
        return DomainUnavailable()
    try:
        info = probe("monotonic")
    except Exception:  # noqa: BLE001
        return DomainUnavailable()
    if not _supported_info(info):
        return DomainUnavailable()
    return _bind_source(reader)
