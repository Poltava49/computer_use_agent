# Copyright 2026 Computer Use Agent contributors

import pytest

from computer_use_agent.voice_cycle import VoiceCycle

_PHRASE = "Саманта, открой Safari"


@pytest.mark.parametrize(
    ("mic", "local"), [(False, False), (False, True), (True, False), (True, True)]
)
def test_activation(*, mic: bool, local: bool) -> None:
    cycle = VoiceCycle(lambda: 0.0)
    cycle.wake(0, _PHRASE)
    assert cycle.phase == "off"
    assert cycle.enable(microphone=mic, local=local) == (mic and local)
    for text in ("Самантаже", "Привет Саманта", "открой Safari"):
        cycle.wake(0, text)
        assert cycle.phase == ("idle" if mic and local else "off")
    cycle.wake(0, "Саманта")
    assert cycle.phase == ("listening" if mic and local else "off")


@pytest.mark.parametrize(
    "text",
    ["  Саманта   открой  safari ".upper(), _PHRASE.ljust(255), _PHRASE.ljust(256)],
)
def test_final_once(text: str) -> None:
    cycle = VoiceCycle(lambda: 0.0)
    cycle.enable(microphone=True, local=True)
    cycle.wake(0, "Саманта")
    assert cycle.final(1, text, allowed=True) is None
    assert cycle.final(0, text, allowed=True) == "открой Safari"
    assert cycle.final(0, text, allowed=True) is None
    assert cycle.phase == "planning"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Саманта открой",
        "открой Safari",
        "Саманта открой Mail",
        _PHRASE + " ещё",
        _PHRASE.ljust(257),
    ],
)
def test_invalid_final_ends_capture(text: str) -> None:
    cycle = VoiceCycle(lambda: 0.0)
    cycle.enable(microphone=True, local=True)
    cycle.wake(0, _PHRASE)
    assert cycle.final(0, text, allowed=True) is None
    assert cycle.phase == "idle"
    assert cycle.final(0, _PHRASE, allowed=True) is None


def test_private_input(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    marker = "private-voice-marker"
    cycle = VoiceCycle(lambda: 0.0)
    cycle.enable(microphone=True, local=True)
    cycle.wake(0, "Саманта " + marker)
    assert marker not in repr(vars(cycle))
    assert cycle.final(0, _PHRASE, allowed=False) is None
    cycle.wake(1, _PHRASE)
    assert cycle.final(1, marker, allowed=True) is None
    assert marker not in repr(vars(cycle))
    assert marker not in repr(capsys.readouterr()) + caplog.text


@pytest.mark.parametrize(
    "phase", ["listening", "recognizing", "planning", "pending", "speaking"]
)
@pytest.mark.parametrize(
    "ending", ["tick", "event", "cancel", "disable", "cancel_at_deadline"]
)
def test_end_and_late_events(phase: str, ending: str) -> None:
    now = 40.0
    cycle = VoiceCycle(lambda: now)
    cycle.enable(microphone=True, local=True)
    cycle.wake(0, _PHRASE)
    if phase != "listening":
        cycle.end_capture(0)
    if phase in {"planning", "pending", "speaking"}:
        cycle.final(0, _PHRASE, allowed=True)
    if phase in {"pending", "speaking"}:
        cycle.reply(0)
    if phase == "speaking":
        cycle.play(0)
    now += 29.999
    cycle.tick()
    assert cycle.phase == phase
    if ending in {"event", "tick", "cancel_at_deadline"}:
        now = 70.0
    if ending == "event":
        assert cycle.final(0, _PHRASE, allowed=True) is None
    elif ending == "tick":
        cycle.tick()
    elif ending == "disable":
        cycle.disable()
    else:
        cycle.finish(0)
    assert cycle.phase == ("off" if ending == "disable" else "idle")
    assert cycle.wave == "hidden"
    assert cycle.turn == 1
    if ending == "disable":
        cycle.enable(microphone=True, local=True)
    cycle.wake(1, _PHRASE)
    cycle.end_capture(0)
    assert cycle.final(0, _PHRASE, allowed=True) is None
    cycle.finish(0)
    assert cycle.phase == "listening"
    cycle.final(1, _PHRASE, allowed=True)
    cycle.reply(1)
    cycle.play(0)
    assert cycle.phase == "pending"
    assert cycle.wave == "hidden"
