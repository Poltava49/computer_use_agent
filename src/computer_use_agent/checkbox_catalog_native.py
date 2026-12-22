# Copyright 2026 Computer Use Agent contributors
"""One complete bounded catalog retaining exact local checkbox chains."""

import ctypes
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Never

from computer_use_agent.execution import TargetChangedError
from computer_use_agent.selected_checkbox_native import API, SelectedCheckboxNative
from computer_use_agent.selected_checkbox_native import _Libraries as _WriteLibraries
from computer_use_agent.window_contracts import NativeNode, NativeTree, WindowReadError
from computer_use_agent.window_native import NativeWindowReader

_MAX_CANDIDATES = 8
_MAX_NODES = 64
_MAX_CHILDREN = 16
_MAX_DEPTH = 4
_MAX_CALLS = 384
_MAX_PID = 2147483647
_SCAN_SECONDS = 5.0
_TTL = 10.0
_REASONS = {"denied", "target_changed", "unsupported", "budget", "timeout", "closed"}


def _failure(reason: str = "unsupported") -> Never:
    raise WindowReadError(reason) from None


@dataclass(frozen=True)
class CatalogEntry:
    """One local ordinal; it is never an MCP action reference."""

    index: int
    enabled: bool | None

    def __post_init__(self) -> None:
        """Reject coercion, extra capacity and arbitrary application data."""
        if type(self.index) is not int or not 0 <= self.index < _MAX_CANDIDATES:
            _failure()
        if self.enabled is not None and type(self.enabled) is not bool:
            _failure()


class CheckboxCatalogNative(NativeWindowReader):
    """Retain candidates until one local adoption or permanent cleanup."""

    def __init__(
        self,
        pid: int,
        window_index: int,
        *,
        consent: bool,
        api: API | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Bind once with the same IPC and wall-time budget as the later scan."""
        if (
            type(pid) is not int
            or not 0 < pid <= _MAX_PID
            or type(window_index) is not int
            or not 0 <= window_index < _MAX_NODES
            or consent is not True
            or (api is None and sys.platform != "darwin")
        ):
            _failure()
        self._lock = threading.RLock()
        self._clock = clock
        self._deadline = clock() + _SCAN_SECONDS
        self._expires = 0.0
        self._closed = False
        self._scanned = False
        self._published = False
        self._held: list[int] = []
        self._chains: list[tuple[int, ...]] = []
        self._entries: list[CatalogEntry] = []
        self._stack: list[int] = []
        self._app = self._window = self._calls = 0
        self._temps: list[int] = []
        try:
            self._catalog_api = api if api is not None else _WriteLibraries()
            self._time()
            super().__init__(pid, window_index, consent=True, api=self._catalog_api)
            self._time()
        except Exception as error:  # noqa: BLE001 -- sanitize all native errors after releasing references.
            self.close()
            self._safe(error)

    @staticmethod
    def _safe(error: Exception) -> Never:
        if isinstance(error, WindowReadError):
            _failure(error.reason if error.reason in _REASONS else "unsupported")
        if isinstance(error, TargetChangedError):
            _failure("target_changed")
        if isinstance(error, TimeoutError):
            _failure("timeout")
        _failure()

    def _time(self) -> None:
        if self._clock() >= self._deadline:
            _failure("timeout")

    def _ipc(self, name: str, *args: object) -> int:
        self._time()
        if self._calls >= _MAX_CALLS:
            _failure("budget")
        return super()._ipc(name, *args)

    def _array(
        self, element: int, attribute: str, maximum: int
    ) -> tuple[list[int], bool]:
        if attribute == "AXWindows":
            self._check_pid(element)
        key = self._string(attribute)
        count = ctypes.c_long()
        result = ctypes.c_void_p()
        try:
            error = self._ipc(
                "AXUIElementGetAttributeValueCount", element, key, ctypes.byref(count)
            )
            if attribute == "AXChildren" and error in {-25205, -25212}:
                return [], False
            self._check(error)
            if count.value < 0:
                _failure()
            if count.value > maximum:
                _failure("budget")
            if not count.value:
                return [], False
            self._check(
                self._ipc(
                    "AXUIElementCopyAttributeValues",
                    element,
                    key,
                    0,
                    count.value,
                    ctypes.byref(result),
                )
            )
            if not result.value:
                _failure()
            return self._retain_array(result.value, count.value), False
        finally:
            self._free([result.value, key] if result.value else [key])

    def _equals(self, element: int, attribute: str, expected: int) -> None:
        value = self._copy(element, attribute)
        try:
            if not self._api.call("CFEqual", value, expected):
                _failure("target_changed")
        finally:
            self._release(value)

    def _capture(self) -> None:
        if len(self._chains) >= _MAX_CANDIDATES:
            _failure("budget")
        chain = []
        for ref in self._stack:
            retained = self._api.call("CFRetain", ref)
            if not retained:
                _failure()
            self._held.append(retained)
            chain.append(retained)
        self._chains.append(tuple(chain))

    def _walk(
        self,
        ref: int,
        parent: int | None,
        index: int,
        depth: int,
        *,
        nodes: list[NativeNode],
        seen: list[int],
    ) -> bool:
        if depth > _MAX_DEPTH or len(nodes) >= _MAX_NODES:
            _failure("budget")
        if any(self._api.call("CFEqual", ref, previous) for previous in seen):
            _failure()
        self._timeout(ref)
        self._check_pid(ref)
        if parent is not None:
            self._equals(ref, "AXParent", self._stack[-1])
            self._equals(ref, "AXWindow", self._window)
        role = "window" if parent is None else self._role(ref)
        number = len(nodes)
        enabled = self._enabled(ref)
        nodes.append(NativeNode(role, parent, index, enabled))
        seen.append(ref)
        self._stack.append(ref)
        try:
            if role == "checkbox":
                self._capture()
                self._entries.append(CatalogEntry(len(self._entries), enabled))
            if role == "text_field":
                return False
            children, _ = self._array(
                ref, "AXChildren", _MAX_CHILDREN if depth < _MAX_DEPTH else 0
            )
            for child_index, child in enumerate(children):
                self._walk(
                    child, number, child_index, depth + 1, nodes=nodes, seen=seen
                )
            return False
        finally:
            self._stack.pop()

    def _chain_valid(self, chain: tuple[int, ...]) -> None:
        for position, ref in enumerate(chain):
            self._check_pid(ref)
            if position == 0:
                continue
            parent = chain[position - 1]
            self._equals(ref, "AXParent", parent)
            self._equals(ref, "AXWindow", self._window)
            children, _ = self._array(parent, "AXChildren", _MAX_CHILDREN)
            if (
                sum(bool(self._api.call("CFEqual", child, ref)) for child in children)
                != 1
            ):
                _failure("target_changed")

        if self._role(chain[-1]) != "checkbox":
            _failure("target_changed")

    def scan(self) -> tuple[CatalogEntry, ...]:
        """Publish the complete local catalog once, without reading AXValue."""
        with self._lock:
            try:
                if self._closed or self._scanned:
                    _failure("closed")
                self._scanned = True
                self._expires = self._clock() + _TTL
                try:
                    self._time()
                    self._validate()
                    self._walk(self._window, None, 0, 0, nodes=[], seen=[])
                    self._validate()
                    for chain in self._chains:
                        self._chain_valid(chain)
                    self._validate()
                finally:
                    self._clear_temps()
                self._time()
                self._published = True
                return tuple(self._entries)
            except Exception as error:  # noqa: BLE001 -- fail closed without leaking native diagnostics.
                self.close()
                self._safe(error)

    @property
    def remaining_seconds(self) -> float:
        """Read the original selection lifetime without native I/O or renewal."""
        with self._lock:
            if self._closed or not self._published:
                return 0.0
            return max(0.0, self._expires - self._clock())

    def take(self, index: int) -> SelectedCheckboxNative:
        """Adopt exact retained objects, then release every catalog reference."""
        with self._lock:
            target: SelectedCheckboxNative | None = None
            try:
                if self._closed:
                    _failure("closed")
                if (
                    not self._published
                    or type(index) is not int
                    or not 0 <= index < len(self._chains)
                ):
                    _failure()
                self._published = False
                self._deadline = self._expires
                self._calls = 0
                self._time()
                self._validate()
                self._chain_valid(self._chains[index])
                self._time()
                target = SelectedCheckboxNative._adopt_retained(  # noqa: SLF001 -- specified private ownership-transfer boundary.
                    pid=self._pid,
                    incarnation=self._incarnation,
                    app=self._app,
                    chain=self._chains[index],
                    api=self._catalog_api,
                )
                self._time()
                self.close()
                self._time()
            except Exception as error:  # noqa: BLE001 -- release independent partial-adoption ownership.
                cleanup_failed = False
                try:
                    if target is not None:
                        target.close()
                except Exception:  # noqa: BLE001 -- cleanup errors never escape as private diagnostics.
                    cleanup_failed = True
                try:
                    self.close()
                except Exception:  # noqa: BLE001 -- continue independent ownership cleanup.
                    cleanup_failed = True
                if cleanup_failed:
                    _failure()
                self._safe(error)
            else:
                return target

    def read(self) -> NativeTree:
        """Refuse the inherited alternate traversal API."""
        self.close()
        _failure()

    def close(self) -> None:
        """Release all owned references once, without touching adopted ownership."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            references = [*reversed(self._held), *reversed(self._temps)]
            references.extend(ref for ref in (self._window, self._app) if ref)
            self._held.clear()
            self._temps.clear()
            self._chains.clear()
            self._entries.clear()
            self._app = self._window = 0
            self._revoked = "closed"
            self._free(references)

    def _clear_temps(self) -> None:
        references = list(reversed(self._temps))
        self._temps.clear()
        try:
            self._free(references)
        except WindowReadError:
            self.close()
            raise

    def _free(self, references: list[int]) -> None:
        failed = False
        for ref in references:
            try:
                self._api.call("CFRelease", ref)
            except Exception:  # noqa: BLE001 -- attempt each owned release once, then return one safe failure.
                failed = True
        if failed:
            _failure()
