# Copyright 2026 Computer Use Agent contributors
import importlib.util
import json
import runpy
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable


class Old(Protocol):
    def arguments(
        self,
        codex: str,
        root: Path,
        workspace: Path,
        app: Path,
        *,
        model: str,
        effort: str,
    ) -> list[str]: ...


class Support(Protocol):
    old: Old

    def arguments(  # noqa: PLR0917 -- mirrors the closed fixture API.
        self,
        codex: str,
        root: Path,
        workspace: Path,
        tty_path: str,
        marker: Path,
        pid: int,
        *,
        model: str,
        effort: str,
    ) -> list[str]: ...
    def check_counter(self, state: Path, *, applied: bool) -> None: ...
    def validate(self, out: bytes, state: Path) -> None: ...
    def save_prefix_diagnostic(self, out: bytes, state: Path) -> None: ...
    def failure_status(self, out: bytes, error: bytes) -> str | None: ...


def support() -> Support:
    spec = importlib.util.spec_from_file_location(
        "picker_support_test",
        Path(__file__).parents[1] / "manual/codex_picker_support.py",
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast("Support", module)


def state(*, applied: bool) -> dict[str, object]:
    return {
        "selected_checked": applied,
        "sibling_checked": False,
        "selected_writes": int(applied),
        "sibling_writes": 0,
        "forbidden_actions": 0,
    }


@pytest.mark.parametrize("applied", [False, True])
def test_counter_strict(tmp_path: Path, *, applied: bool) -> None:
    module = support()
    path = tmp_path / "state.json"
    value = state(applied=applied)
    path.write_text(json.dumps(value))
    module.check_counter(path, applied=applied)
    for key in value:
        bad = value.copy()
        bad[key] = (
            int(cast("bool", value[key]))
            if type(value[key]) is bool
            else bool(value[key])
        )
        path.write_text(json.dumps(bad))
        with pytest.raises(ValueError, match="invalid_counter"):
            module.check_counter(path, applied=applied)
    for bad_value in [dict(value, extra=0), {}, []]:
        path.write_text(json.dumps(bad_value))
        with pytest.raises(ValueError, match="invalid_counter"):
            module.check_counter(path, applied=applied)
    path.write_bytes(b" " * 4097)
    with pytest.raises(ValueError, match="invalid_counter"):
        module.check_counter(path, applied=applied)


def test_fixed_builder(tmp_path: Path) -> None:
    module = support()
    args = module.arguments(
        "codex",
        tmp_path,
        tmp_path,
        "/dev/owned",
        tmp_path / "marker",
        42,
        model="chosen",
        effort="medium",
    )
    settings = {
        args[i + 1].split("=", 1)[0]: json.loads(args[i + 1].split("=", 1)[1])
        for i, item in enumerate(args)
        if item == "-c"
    }
    assert settings["mcp_servers.cua.args"] == [
        str(Path(__file__).parents[1] / "fixtures/picker_stand.py"),
        "/dev/owned",
        str(tmp_path / "marker"),
        "real",
        "42",
        "normal",
    ]
    old_args = module.old.arguments(
        "codex", tmp_path, tmp_path, tmp_path / "app", model="chosen", effort="medium"
    )
    old_settings = {
        old_args[i + 1].split("=", 1)[0]: json.loads(old_args[i + 1].split("=", 1)[1])
        for i, item in enumerate(old_args)
        if item == "-c"
    }
    assert old_settings["mcp_servers.cua.args"][0:2] == [
        "-m",
        "computer_use_agent.macos_cli",
    ]
    settings.pop("mcp_servers.cua.args")
    old_settings.pop("mcp_servers.cua.args")
    assert settings == old_settings


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            b'{"type":"turn.failed","error":{"message":"usage limit"}}',
            "quota_exhausted",
        ),
        (b"token_expired", "auth_required"),
        (b"ordinary failure", None),
    ],
)
def test_failure_even_exit_zero(raw: bytes, expected: str | None) -> None:
    assert support().failure_status(raw, b"") == expected


def test_validate_rejects_missing_evidence_and_saves_safe_progress(
    tmp_path: Path,
) -> None:
    module = support()
    path = tmp_path / "counter.json"
    path.write_text(json.dumps(state(applied=True)))
    with pytest.raises(ValueError, match="premature_terminal"):
        module.validate(b'{"type":"turn.completed"}\n', path)
    saved = json.loads((tmp_path / "diagnostics.json").read_text())
    assert saved["accepted_steps"] == 0
    assert saved["error_code"] == "premature_terminal"


def test_successful_five_call_proof_and_independent_counter(tmp_path: Path) -> None:
    sequence = cast(
        "Callable[[], list[dict[str, object]]]",
        runpy.run_path(str(Path(__file__).with_name("test_codex_evidence.py")))[
            "sequence"
        ],
    )
    events = sequence()
    events.insert(
        -1,
        {
            "type": "item.completed",
            "item": {
                "type": "agent_message",
                "id": "final",
                "text": '{"status":"completed"}',
            },
        },
    )
    out = b"\n".join(json.dumps(event).encode() for event in events)
    path = tmp_path / "state.json"
    path.write_text(json.dumps(state(applied=True)))
    support().validate(out, path)
    saved = json.loads((tmp_path / "diagnostics.json").read_text())
    assert saved["accepted_steps"] == 5  # noqa: PLR2004 -- exact five-call acceptance.
    assert saved["stage"] == "complete"
    path.write_text(json.dumps(state(applied=False)))
    with pytest.raises(ValueError, match="invalid_counter"):
        support().validate(out, path)
    assert (
        json.loads((tmp_path / "diagnostics.json").read_text())["error_code"]
        == "invalid_counter"
    )


def test_subscription_failure_retains_validated_prefix(tmp_path: Path) -> None:
    sequence = cast(
        "Callable[[], list[dict[str, object]]]",
        runpy.run_path(str(Path(__file__).with_name("test_codex_evidence.py")))[
            "sequence"
        ],
    )
    raw = b"\n".join(
        json.dumps(item).encode()
        for item in [
            sequence()[0],
            {"type": "turn.failed", "error": {"message": "usage limit"}},
        ]
    )
    module = support()
    module.save_prefix_diagnostic(raw, tmp_path / "state.json")
    saved = json.loads((tmp_path / "diagnostics.json").read_text())
    assert saved["accepted_steps"] == 1
    assert saved["pending_calls"] == 0
    assert saved["error_code"] == "unexpected_event"
    assert "usage limit" not in json.dumps(saved)
