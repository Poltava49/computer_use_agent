# Copyright 2026 Computer Use Agent contributors
"""Bounded local application/window selection with exact retained adoption."""

import sys
import threading
import time
from collections.abc import Callable
from typing import Never

from computer_use_agent.window_contracts import WindowReadError
from computer_use_agent.window_discovery import API, _Libraries
from computer_use_agent.window_native import NativeWindowReader
from computer_use_agent.window_picker_contracts import Application, PickerEntry

_SCAN = 5.0
_TTL = 30.0
_MAX_APPS = 32
_MAX_WINDOWS = 64


def _fail(reason: str = "unsupported") -> Never:
    raise WindowReadError(reason)


class LocalWindowCatalog(NativeWindowReader):
    """Own one one-shot local catalog; never read descendants or write."""

    def __init__(
        self,
        *,
        consent: bool,
        api: API | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Require consent before loading platform libraries."""
        if consent is not True or (api is None and sys.platform != "darwin"):
            _fail()
        self._picker_api = api if api is not None else _Libraries()
        self._api = self._picker_api
        self._clock = clock
        self._lock = threading.RLock()
        self._state = "NEW"
        self._expires = self._deadline = 0.0
        self._app = self._window = self._calls = self._pid = 0
        self._incarnation = (0, 0)
        self._revoked = None
        self._temps = []
        self._windows: list[int] = []
        self._apps: tuple[Application, ...] = ()
        self._generations: list[tuple[int, int]] = []

    def _time(self) -> None:
        if self._clock() >= self._deadline:
            _fail("timeout")

    def _ipc(self, name: str, *args: object) -> int:
        self._time()
        return super()._ipc(name, *args)

    def _begin(self, state: str, *, renew: bool) -> None:
        if self._state != state:
            _fail("closed" if self._state == "CLOSED" else "unsupported")
        now = self._clock()
        if state != "NEW" and now >= self._expires:
            _fail("timeout")
        if renew:
            self._expires = now + _TTL
        self._deadline = min(now + _SCAN, self._expires)
        self._calls = 0

    @property
    def remaining_seconds(self) -> float:
        """Read remaining selection lifetime without native I/O or renewal."""
        with self._lock:
            return (
                max(0.0, self._expires - self._clock())
                if self._state in {"APPS", "WINDOWS"}
                else 0.0
            )

    def scan_apps(self) -> tuple[PickerEntry, ...]:
        """Publish bounded application names after stable incarnation checks."""
        with self._lock:
            try:
                self._begin("NEW", renew=True)
                self._trusted()
                apps = self._picker_api.applications()
                if (
                    type(apps) is not tuple
                    or len(apps) > _MAX_APPS
                    or any(type(app) is not Application for app in apps)
                    or len({app.pid for app in apps}) != len(apps)
                ):
                    _fail()
                self._apps = apps
                self._generations = [self._api.incarnation(app.pid) for app in apps]
                for app, generation in zip(apps, self._generations, strict=True):
                    if self._api.incarnation(app.pid) != generation:
                        _fail("target_changed")
                self._time()
                entries = tuple(PickerEntry(i, app.label) for i, app in enumerate(apps))
                self._state = "APPS"
            except Exception:
                self.close()
                raise
            else:
                return entries

    def _title(self, ref: int, index: int) -> str:
        value = self._copy(ref, "AXTitle", optional=True)
        if not value:
            return f"Window {index + 1}"
        try:
            text = self._picker_api.text(value)
            if type(text) is not str:
                _fail()
            return text[:64] or f"Window {index + 1}"
        finally:
            self._release(value)

    @staticmethod
    def _index(index: int, count: int) -> None:
        if type(index) is not int or not 0 <= index < count:
            _fail()

    def select_app(self, index: int) -> tuple[PickerEntry, ...]:
        """Retain all exact windows of one explicitly selected application."""
        with self._lock:
            try:
                self._begin("APPS", renew=True)
                self._index(index, len(self._apps))
                self._pid = self._apps[index].pid
                self._incarnation = self._generations[index]
                self._trusted()
                if self._api.incarnation(self._pid) != self._incarnation:
                    _fail("target_changed")
                self._app = self._api.call("AXUIElementCreateApplication", self._pid)
                if not self._app:
                    _fail()
                self._timeout(self._app)
                self._check_pid(self._app)
                windows, _ = self._array(self._app, "AXWindows", _MAX_WINDOWS)
                self._windows = windows
                for ref in windows:
                    self._temps.remove(ref)
                entries = []
                for i, ref in enumerate(windows):
                    self._timeout(ref)
                    self._check_pid(ref)
                    if (
                        any(
                            self._api.call("CFEqual", ref, other)
                            for other in windows[:i]
                        )
                        or self._role(ref) != "window"
                    ):
                        _fail("target_changed")
                    entries.append(PickerEntry(i, self._title(ref, i)))
                if self._api.incarnation(self._pid) != self._incarnation:
                    _fail("target_changed")
                self._trusted()
                self._clear_temps()
                self._time()
                self._state = "WINDOWS"
                return tuple(entries)
            except Exception:
                self.close()
                raise

    def take(self, index: int) -> NativeWindowReader:
        """Adopt the exact retained window, then release independent catalog refs."""
        with self._lock:
            target = None
            try:
                self._begin("WINDOWS", renew=False)
                self._index(index, len(self._windows))
                self._window = self._windows[index]
                self._validate()
                self._time()
                target = NativeWindowReader._adopt_retained(  # noqa: SLF001 -- exact trusted ownership transfer.
                    pid=self._pid,
                    incarnation=self._incarnation,
                    app=self._app,
                    window=self._window,
                    api=self._api,
                )
                self._time()
                self.close()
                self._time()
            except Exception:
                try:
                    if target is not None:
                        target.close()
                finally:
                    self.close()
                raise
            else:
                return target

    def read(self) -> Never:
        """Reject an alternate inherited catalog traversal."""
        self.close()
        _fail()

    def close(self) -> None:
        """Release all owned references once, including after a partial scan."""
        with self._lock:
            if self._state == "CLOSED":
                return
            self._state = "CLOSED"
            references = [*reversed(self._temps), *reversed(self._windows)]
            if self._app:
                references.append(self._app)
            self._temps.clear()
            self._windows.clear()
            self._app = self._window = 0
            self._apps = ()
            self._generations.clear()
            self._free(references)
