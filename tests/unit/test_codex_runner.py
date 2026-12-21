# Copyright 2026 Computer Use Agent contributors
import importlib.util
from pathlib import Path

import pytest


def load_runner():  # noqa: ANN201 -- dynamically loaded manual runner.
    spec = importlib.util.spec_from_file_location('codex_smoke', Path(__file__).parents[1] / 'manual/codex_smoke.py')
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_subscription_environment() -> None:
    module = load_runner()
    result = module.environment({'PATH': '/bin', 'OPENAI_API_KEY': 'secret', 'CODEX_API_KEY': 'secret', 'CODEX_HOME': '/auth'})
    assert result == {'PATH': '/bin', 'CODEX_HOME': '/auth'}


def test_requires_consent() -> None:
    module = load_runner()
    with pytest.raises(SystemExit):
        module.main([])


def test_bounded_capture() -> None:
    import asyncio
    module = load_runner()
    reader = asyncio.StreamReader()
    reader.feed_data(b'x' * (module.MAX_OUTPUT + 1))
    reader.feed_eof()
    with pytest.raises(ValueError):
        asyncio.run(module.capture(reader))
