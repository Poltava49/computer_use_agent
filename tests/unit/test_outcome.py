# Copyright 2026 Computer Use Agent contributors

import pytest

from computer_use_agent import Status, is_success


@pytest.mark.parametrize("status", list(Status))
@pytest.mark.parametrize("verified", [True, False])
def test_success_requires_verified_completion(
    status: Status, *, verified: bool
) -> None:
    expected = verified and status is Status.COMPLETED
    assert is_success(status, verified=verified) is expected
