# Copyright 2026 Computer Use Agent contributors
"""Keep the agreed exact wake boundary consistent across Python entry gates."""

import json

import pytest

from computer_use_agent.voice_cycle import VoiceCycle
from computer_use_agent.voice_trial import classify


@pytest.mark.parametrize("separator", [" ", "\t", ",", ".", ":"])
def test_agreed_separator_preserves_fixed_python_command(separator: str) -> None:
    cycle = VoiceCycle(lambda: 0.0)
    assert cycle.enable(microphone=True, local=True)
    turn = cycle.turn
    cycle.wake(turn, "Саманта".upper() + separator)
    assert cycle.phase == "listening"
    assert cycle.final(turn, "Саманта" + separator + "открой Safari", allowed=True)
    assert (
        cycle.final(turn, "Саманта" + separator + "открой Safari", allowed=True) is None
    )


@pytest.mark.parametrize(
    "text",
    [
        "Саманда: открой Safari",
        "Samantha. открой Safari",
        "Самантаже: открой Safari",
        "Самантаоткрой Safari",
        "Ой, Саманта. открой Safari",
        "Саманта; открой Safari",
        "Саманта! открой Safari",
        "Саманта? открой Safari",
        "«Саманта», открой Safari",
    ],
)
def test_unapproved_names_and_boundaries_remain_rejected(text: str) -> None:
    cycle = VoiceCycle(lambda: 0.0)
    cycle.enable(microphone=True, local=True)
    cycle.wake(cycle.turn, text)
    assert cycle.phase == "idle"
    payload = json.dumps({"text": text, "final": True}, ensure_ascii=False).encode()
    assert classify(payload) == "rejected"


@pytest.mark.parametrize("separator", [" ", ",", ".", ":"])
@pytest.mark.parametrize("final", [False, True])
def test_classifier_keeps_partial_separate_from_final(
    separator: str, *, final: bool
) -> None:
    payload = json.dumps(
        {"text": "Саманта" + separator + "открой Сафари", "final": final},
        ensure_ascii=False,
    ).encode()
    assert classify(payload) == ("accepted" if final else "listen")


@pytest.mark.parametrize(
    "text", ["открой Safari", "Саманда, открой Safari", "Саманта:"]
)
def test_valid_partial_does_not_authorize_invalid_final(text: str) -> None:
    cycle = VoiceCycle(lambda: 0.0)
    cycle.enable(microphone=True, local=True)
    cycle.wake(cycle.turn, "Саманта: открой Safari")
    assert cycle.phase == "listening"
    assert cycle.final(cycle.turn, text, allowed=True) is None
    assert cycle.phase == "idle"


def test_new_boundary_does_not_expand_legacy_grammar_or_permissions() -> None:
    for text in [
        "Саманта: открой Mail",
        "Саманта. нажми кнопку",
        "Саманта: открой Safari ещё",
    ]:
        cycle = VoiceCycle(lambda: 0.0)
        cycle.enable(microphone=True, local=True)
        cycle.wake(cycle.turn, text)
        assert cycle.final(cycle.turn, text, allowed=True) is None
    cycle = VoiceCycle(lambda: 0.0)
    cycle.enable(microphone=True, local=True)
    cycle.wake(cycle.turn, "Саманта: открой Safari")
    assert cycle.final(cycle.turn, "Саманта: открой Safari", allowed=False) is None
