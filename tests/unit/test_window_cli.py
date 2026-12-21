# Copyright 2026 Computer Use Agent contributors
import sys

import pytest

from computer_use_agent import window_cli


@pytest.mark.parametrize('arguments', [[], ['--pid','0','--window-index','0','--allow-selected-window'], ['--pid','2','--window-index','64','--allow-selected-window'], ['--pid','2','--window-index','0']])
def test_invalid_selection_before_io(arguments: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, 'argv', ['window_cli', *arguments])
    with pytest.raises(SystemExit) as stopped:
        window_cli.main()
    assert stopped.value.code == 2  # noqa: PLR2004 -- argparse usage-error status.
    assert 'Traceback' not in capsys.readouterr().err
