# Copyright 2026 Computer Use Agent contributors

import pytest

from computer_use_agent.voice_cycle import VoiceCycle


@pytest.mark.parametrize("wait_for_recognition", [True, False])
@pytest.mark.parametrize("spoken", [True, False])
def test_voice_to_planner_and_playback(
    *, wait_for_recognition: bool, spoken: bool
) -> None:
    phrase = "Саманта, открой Safari"
    cycle = VoiceCycle(lambda: 1.0)
    waves = [cycle.wave]
    if cycle.enable(microphone=True, local=True):
        turn = cycle.turn
        waves.append(cycle.wave)
        cycle.wake(turn, phrase)
        waves.append(cycle.wave)
        if wait_for_recognition:
            cycle.end_capture(turn)
            assert cycle.wave == "hidden"
        requests = []
        for _ in range(2):
            command = cycle.final(turn, phrase, allowed=True)
            if command is not None:
                requests.append(command)
        assert requests == ["открой Safari"]
        waves.append(cycle.wave)
        if spoken:
            cycle.reply(turn)
            assert cycle.wave == "hidden"
            cycle.play(turn)
            waves.append(cycle.wave)
        cycle.finish(turn)
        waves.append(cycle.wave)
    expected = ["hidden", "hidden", "listen", "hidden"]
    if spoken:
        expected.append("speak")
    assert waves == [*expected, "hidden"]
