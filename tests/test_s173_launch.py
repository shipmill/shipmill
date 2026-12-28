"""S-173-10 and S-173-11: what a session starts with, and which sessions live, are answered in the v2 modules,
and equal the last release's for each case of `tests/launch_cases.py`"""

import json
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import gate

from . import launch_cases

SRC = Path(__file__).resolve().parents[1] / "src" / "shipmill"
RELEASE = Path(__file__).parent / "fixtures" / "launch" / "release.json"
STARTS = ("headless", "interactive", "prompts", "words")
SECRETS = (launch_cases.OAUTH, launch_cases.KEY)


@pytest.fixture(scope="module")
def released() -> dict[str, dict[str, Any]]:
    answers: dict[str, dict[str, Any]] = json.loads(RELEASE.read_text(encoding="utf-8"))
    return answers


@pytest.fixture(scope="module")
def found(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict[str, object]]:
    return launch_cases.cases(launch_cases.current(), tmp_path_factory.mktemp("launch"))


def same(found: dict[str, dict[str, object]], released: dict[str, dict[str, Any]], group: str) -> None:
    assert found[group].keys() == released[group].keys()
    assert [name for name, answer in released[group].items() if found[group][name] != answer] == []


# proves: S-035-1, S-035-2, S-035-3, S-035-18, S-048-17, S-062-10, S-100-1, S-173-10
@pytest.mark.parametrize("group", STARTS)
def test_s173_10_a_session_starts_as_the_last_release_starts_it(
    group: str, found: dict[str, dict[str, object]], released: dict[str, dict[str, Any]]
) -> None:
    same(found, released, group)


# proves: S-100-3, S-173-10
def test_s173_10_the_record_holds_no_credential(released: dict[str, dict[str, Any]]) -> None:
    starts = [
        ran
        for group in ("headless", "interactive")
        for case in released[group].values()
        if "ran" in case
        for ran in case["ran"]
        if isinstance(ran["environment"], dict)
    ]
    held = {ran["environment"][name] for ran in starts for name in SECRETS if name in ran["environment"]}
    assert held and held <= set(launch_cases.HELD.values())


# proves: S-173-11
def test_s173_11_a_session_is_told_live_dead_or_stalled_as_the_last_release_tells_it(
    found: dict[str, dict[str, object]], released: dict[str, dict[str, Any]]
) -> None:
    same(found, released, "live")


# proves: S-173-11
def test_s173_11_a_pid_another_process_took_is_never_signalled(found: dict[str, dict[str, Any]]) -> None:
    live = found["live"]
    assert live["stopped"]["signalled"] == [42]
    assert live["its pid taken before the stop"]["signalled"] == []
    assert live["ended before the stop"]["signalled"] == []
    assert live["several"]["signalled"] == [42]  # of four, one gone and one whose pid another process has


# proves: S-173-10, S-173-11
@pytest.mark.parametrize(
    "name",
    ["ClaudeCli", "spawn_detached", "headless_prompt", "interactive_prompt", "live_sessions", "stop_stalled"],
)
def test_s173_10_the_gate_only_calls_what_moved(name: str) -> None:
    assert not hasattr(gate, name) or getattr(gate, name).__module__ != gate.__name__
