# Copyright 2026 Computer Use Agent contributors

"""Route a closed Safari intent to its owner-selected launch session."""

from typing import TYPE_CHECKING

from computer_use_agent import Status
from computer_use_agent.application_launch_contracts import LaunchRequest, LaunchResult

if TYPE_CHECKING:
    import asyncio

    from computer_use_agent.application_launch import LaunchSession


class SafariExecutor:
    """Retain the same session and its pending effects across voice turns."""

    def __init__(self, session: "LaunchSession", *, recovered: bool = False) -> None:
        """Accept startup clearance only from the trusted owner after recovery."""
        self._session = session
        self._recovered = recovered is True

    async def execute(self, plan: object, cancelled: "asyncio.Event") -> LaunchResult:
        """Dispatch at most once without accepting any target data from the plan."""
        if cancelled.is_set():
            return LaunchResult(
                status=Status.CANCELLED,
                verified=False,
                effect="not_sent",
                reason="cancelled",
            )
        if type(plan) is not str or plan != "open_safari":
            return LaunchResult(
                status=Status.FAILED,
                verified=False,
                effect="not_sent",
                reason="unsupported",
            )
        if not self._recovered:
            return LaunchResult(
                status=Status.FAILED,
                verified=False,
                effect="not_sent",
                reason="pending_review",
            )
        offer = self._session.prepare()
        if isinstance(offer, LaunchResult):
            return offer
        return await self._session.launch(LaunchRequest(offer.launch_id), cancelled)
