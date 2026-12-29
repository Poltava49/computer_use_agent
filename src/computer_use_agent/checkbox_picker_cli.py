# Copyright 2026 Computer Use Agent contributors
"""Local controlling-terminal confirmation before exposing checkbox MCP."""

import asyncio
import sys
from typing import Protocol, cast

from computer_use_agent.checkbox_catalog_native import (
    CatalogEntry,
    CheckboxCatalogNative,
)
from computer_use_agent.checkbox_review import (
    CheckboxReview,
    ReviewPreview,
)
from computer_use_agent.checkbox_review_cli import Terminal, _terminal
from computer_use_agent.lifecycle import ShutdownError, cleanup_scope, supervise
from computer_use_agent.macos import _worker
from computer_use_agent.mcp_stdio import serve
from computer_use_agent.selected_checkbox import (
    Native,
    SelectedCheckboxSelection,
    SelectedCheckboxSession,
)
from computer_use_agent.selected_checkbox_cli import _Arguments, _index, _pid


class Catalog(Protocol):
    """One locally retained catalog with bounded selection lifetime."""

    @property
    def remaining_seconds(self) -> float:
        """Return the unextended catalog TTL remainder."""
        ...

    def scan(self) -> tuple[CatalogEntry, ...]:
        """Publish the complete bounded catalog once."""
        ...

    def take(self, index: int) -> Native:
        """Transfer independent exact native ownership once."""
        ...

    def close(self) -> None:
        """Drain catalog ownership once."""
        ...


def _catalog(pid: int, index: int) -> Catalog:
    return CheckboxCatalogNative(pid, index, consent=True)


async def _close_current(
    session: SelectedCheckboxSession | None,
    selections: list[SelectedCheckboxSelection],
    reviews: list[CheckboxReview],
    natives: list[Native],
) -> None:
    """Revoke and drain the current owner without closing transferred refs twice."""
    if selections:
        selections[0].revoke()
    if session is not None:
        await session.close()
    elif selections:
        await _worker(selections[0].close)
    elif reviews:
        await _worker(reviews[0].close)
    elif natives:
        await _worker(natives[0].close)


async def launch(pid: int, index: int) -> None:
    """Retain every worker and transfer ownership only after local confirmation."""
    terminals: list[Terminal] = []
    catalogs: list[Catalog] = []
    natives: list[Native] = []
    reviews: list[CheckboxReview] = []
    selections: list[SelectedCheckboxSelection] = []
    session: SelectedCheckboxSession | None = None
    try:

        def open_terminal() -> None:
            terminal = _terminal()
            terminal.__enter__()
            terminals.append(terminal)

        await _worker(open_terminal)

        def initialize() -> None:
            catalogs.append(_catalog(pid, index))

        await _worker(initialize)
        catalog, terminal = catalogs[0], terminals[0]
        entries = cast("tuple[CatalogEntry, ...]", await _worker(catalog.scan))
        selected = cast(
            "int",
            await _worker(lambda: terminal.pick(entries, catalog.remaining_seconds)),
        )

        def take() -> None:
            natives.append(catalog.take(selected))
            reviews.append(CheckboxReview(natives[0]))

        await _worker(take)
        review = reviews[0]
        preview = cast("ReviewPreview", await _worker(review.preview))
        reply = cast(
            "str",
            await _worker(
                lambda: terminal.exchange(
                    preview, review.remaining_seconds, require_empty=True
                )
            ),
        )

        def confirm() -> None:
            # Save the transfer before a cancelled await can discard the result.
            selections.append(review.confirm(reply))

        await _worker(confirm)
        session = SelectedCheckboxSession(selections[0])
        await serve(session.session)
    finally:
        with cleanup_scope():
            try:
                await _close_current(session, selections, reviews, natives)
            finally:
                try:
                    if catalogs:
                        await _worker(catalogs[0].close)
                finally:
                    if terminals:
                        await _worker(terminals[0].__exit__)


def main() -> None:
    """Keep protocol streams free of prompts and private diagnostics."""
    parser = _Arguments(description="Local checkbox preview and confirmation")
    parser.add_argument("--pid", type=_pid, required=True)
    parser.add_argument("--window-index", type=_index, required=True)
    parser.add_argument("--allow-checkbox-catalog", action="store_true", required=True)
    arguments = parser.parse_args()
    if sys.platform != "darwin":
        parser.exit(1, "picker_unavailable\n")
    try:
        asyncio.run(supervise(launch(arguments.pid, arguments.window_index)))
    except ShutdownError:
        parser.exit(143, "session_cancelled\n")
    except KeyboardInterrupt:
        parser.exit(130, "picker_cancelled\n")
    except Exception:  # noqa: BLE001 -- never publish terminal paths or native diagnostics.
        parser.exit(1, "picker_unavailable\n")


if __name__ == "__main__":
    main()
