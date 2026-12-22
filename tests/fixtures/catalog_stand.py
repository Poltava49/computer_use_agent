# Copyright 2026 Computer Use Agent contributors
"""Owned catalog-to-review-to-MCP fixture; never a production launcher."""

import asyncio
import json
import sys
from pathlib import Path

from computer_use_agent.checkbox_catalog_native import CheckboxCatalogNative
from computer_use_agent.checkbox_review import CheckboxReview
from computer_use_agent.macos import _worker
from computer_use_agent.mcp_stdio import serve
from computer_use_agent.selected_checkbox import SelectedCheckboxSession


async def run() -> None:
    counter, mode, pid, mutation = sys.argv[1:]
    path = Path(counter)
    api = None
    if mode == "fake":
        from catalog_ffi import FakeAPI  # noqa: PLC0415 -- CI-only fake; real smoke loads AX.

        api = FakeAPI()
    elif mode != "real":
        raise ValueError
    catalogs: list[CheckboxCatalogNative] = []
    reviews: list[CheckboxReview] = []
    sessions: list[SelectedCheckboxSession] = []
    try:

        def initialize() -> None:
            catalog = CheckboxCatalogNative(int(pid), 0, consent=True, api=api)
            catalogs.append(catalog)
            if len(catalog.scan()) != 2:
                raise ValueError
            if api is not None:
                if mutation == "reorder":
                    api.reorder()
                elif mutation == "replace":
                    api.replace()
            target = catalog.take(0)
            review = CheckboxReview(target)
            reviews.append(review)
            preview = review.preview()
            if api is not None and (api.selected_writes or api.sibling_writes):
                raise ValueError
            selection = review.confirm(f"CONFIRM {preview.challenge}")
            sessions.append(SelectedCheckboxSession(selection))

        await _worker(initialize)
        path.with_suffix(".served").touch()
        await serve(sessions[0].session)
    finally:
        if sessions:
            await sessions[0].close()
        for review in reviews:
            await _worker(review.close)
        for catalog in catalogs:
            await _worker(catalog.close)
        if api is not None:
            path.write_text(json.dumps({
                "selected_writes": api.selected_writes,
                "sibling_writes": api.sibling_writes,
            }))
        path.with_suffix(".closed").touch()


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except Exception:  # noqa: BLE001 -- no raw AX data in test diagnostics.
        sys.stderr.write("catalog_stand_failed\n")
        sys.exit(1)
