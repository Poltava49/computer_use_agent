# Copyright 2026 Computer Use Agent contributors
"""Owned catalog-to-review-to-MCP fixture; never a production launcher."""

import asyncio
import json
import sys
from pathlib import Path

from catalog_ffi import FakeAPI

from computer_use_agent.checkbox_catalog_native import CheckboxCatalogNative
from computer_use_agent.checkbox_review import CheckboxReview
from computer_use_agent.macos import _worker
from computer_use_agent.mcp_stdio import serve
from computer_use_agent.selected_checkbox import SelectedCheckboxSession

_EXPECTED_CANDIDATES = 2


def bind(
    catalog: CheckboxCatalogNative, api: FakeAPI | None, mutation: str
) -> SelectedCheckboxSession:
    if len(catalog.scan()) != _EXPECTED_CANDIDATES:
        raise ValueError
    if api is not None:
        if mutation == "reorder":
            api.reorder()
        elif mutation == "replace":
            api.replace()
    review = CheckboxReview(catalog.take(0))
    selection = None
    try:
        preview = review.preview()
        if api is not None:
            assert api.selected_writes == 0
            assert api.sibling_writes == 0
        selection = review.confirm(f"CONFIRM {preview.challenge}")
        return SelectedCheckboxSession(selection)
    except BaseException:
        if selection is not None:
            selection.close()
        raise
    finally:
        review.close()


async def run() -> None:
    counter, mode, pid, mutation = sys.argv[1:]
    path = Path(counter)
    api = None
    if mode == "fake":
        api = FakeAPI()
    elif mode != "real":
        raise ValueError
    catalogs: list[CheckboxCatalogNative] = []
    sessions: list[SelectedCheckboxSession] = []
    try:

        def initialize() -> None:
            catalog = CheckboxCatalogNative(int(pid), 0, consent=True, api=api)
            catalogs.append(catalog)
            sessions.append(bind(catalog, api, mutation))

        await _worker(initialize)
        await _worker(path.with_suffix(".served").touch)
        await serve(sessions[0].session)
    finally:
        if sessions:
            await sessions[0].close()
        for catalog in catalogs:
            await _worker(catalog.close)

        def record() -> None:
            if api is not None:
                path.write_text(
                    json.dumps(
                        {
                            "selected_writes": api.selected_writes,
                            "sibling_writes": api.sibling_writes,
                        }
                    )
                )
            path.with_suffix(".closed").touch()

        await _worker(record)


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except Exception:  # noqa: BLE001 -- no raw AX data in test diagnostics.
        sys.stderr.write("catalog_stand_failed\n")
        sys.exit(1)
