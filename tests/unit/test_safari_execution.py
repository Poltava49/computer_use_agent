# Copyright 2026 Computer Use Agent contributors

import asyncio
from unittest.mock import create_autospec

import pytest

from computer_use_agent.application_launch import LaunchSession
from computer_use_agent.safari_execution import SafariExecutor


class Untrusted(str):
    __slots__ = ()


@pytest.mark.parametrize(
    "plan",
    [
        "/private-marker",
        "open_other",
        Untrusted("open_safari"),
        {"path": "private-marker"},
        None,
    ],
)
@pytest.mark.parametrize("recovered", [False, True])
def test_reject_plan_before_session_access(
    plan: object,
    *,
    recovered: bool,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    session = create_autospec(LaunchSession, instance=True)
    executor = SafariExecutor(session, recovered=recovered)
    cancel = asyncio.Event()
    result = asyncio.run(executor.execute(plan, cancel))
    assert (result.reason, result.effect) == ("unsupported", "not_sent")
    cancel.set()
    stopped = asyncio.run(executor.execute(plan, cancel))
    assert (stopped.reason, stopped.effect) == ("cancelled", "not_sent")
    session.prepare.assert_not_called()
    session.launch.assert_not_called()
    captured = capsys.readouterr()
    assert "private-marker" not in repr(
        (vars(executor), result, stopped, captured, caplog.text)
    )
