"""Spec 173, slice 17: tick.json as the next tick reads it, without the catalogue of removed keys the old gate matched
its refusals to (R-16), and the parts a launch adds to it. The codec's own cases are `test_s169_gate_records`'"""

import json
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.decision import TickDecision
from shipmill.domain.gate.gate_records import Action, Phases, Ready, WaitFrom
from shipmill.domain.gate.launched import OneLaunch, SessionBegun, TickLaunch, waits
from shipmill.domain.gate.tick_report import TickBeside, TickReport, TickTold, errored, recorded
from shipmill.policy.refused_key import RefusedKey
from shipmill.refused import CATALOGUE
from shipmill.store.gate_records import load_tick, save_tick

from .fixtures.gate_records.write import rewritten
from .old_cases import holds
from .tick_world import HOUR, MINUTE, NOW

TICK = Path(__file__).parent / "fixtures" / "gate_records" / "tick.json"
MALFORMED = RefusedKey("[agents.sandbox]", "domains", "087", "the key", "remove the scheme", why="holds a scheme")


def report(told: TickTold, launch: OneLaunch | None = None) -> TickReport:
    chosen = OneLaunch(TickDecision(Action.LAUNCH, "ISSUES NEW acme/app needs an agent")) if launch is None else launch
    return TickReport(TickLaunch(chosen), (), told, TickBeside())


@holds("test_sandbox_config::test_s087_9", "test_sandbox_grant::test_s087_26")
def test_s173_23_a_tick_records_the_refusals_its_settings_name_whatever_it_did(tmp_path: Path) -> None:
    """R-16: the settings name the keys they ran without, so the catalogue is where they come from"""
    told, path = TickTold(refused=(CATALOGUE[0], MALFORMED)), tmp_path / "tick.json"
    launched = recorded(report(told), None, NOW, Phases())
    failed = errored("it failed", "shipmill gate --dry-run", told, None, NOW, Phases())
    assert launched.action == "LAUNCH" and launched.failing is None
    for record in (launched, failed):
        save_tick(path, record)
        assert json.loads(path.read_text(encoding="utf-8"))["refused"] == [CATALOGUE[0].record(), MALFORMED.record()]


def test_s173_24_the_last_ticks_refusals_read_as_written_and_are_matched_to_nothing(tmp_path: Path) -> None:
    """R-16: the old gate read an entry of the catalogue as that entry. A tick asks its last one for its run of
    failures alone, so v2 reads what the file says, and writes it back with `waits` alone added (S-138-11)"""
    found = load_tick(TICK)
    assert found is not None
    asked = found.refused[0]
    assert asked.record() == CATALOGUE[0].record() and asked != CATALOGUE[0]  # its lane is the catalogue's alone
    save_tick(tmp_path / "tick.json", found)
    assert (tmp_path / "tick.json").read_text(encoding="utf-8") == rewritten(TICK.read_text(encoding="utf-8"))


@holds("test_sandbox_grant_labels::test_tick_json")
def test_s173_23_a_launchs_grant_is_recorded_and_no_grant_writes_no_key() -> None:
    lines = ("sandbox grant #7: domains by @amy",)
    decision = TickDecision(Action.LAUNCH, "ISSUES NEW acme/app needs an agent")
    for grant in (lines, ()):
        found = recorded(report(TickTold(), OneLaunch(decision, "s1", grant=grant)), None, NOW, Phases())
        assert found.sandbox_grant == grant and ("sandbox_grant" in found.record()) is bool(grant)


@holds("test_gate_switch::test_2497_a_malformed")
@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("sandbox_grant", []),
        ("sandbox_grant", [""]),
        ("switched", {"from": "1.0.0"}),
        ("switched", {"from": "one", "to": "1.0.0", "error": None}),
        ("switched", {"from": "1.0.0", "to": "1.1.0", "error": ""}),
        ("refused", [{"key": "domains", "spec": "087", "off": "a", "fix": "b"}]),
        ("refused", {}),
    ],
)
def test_s173_24_a_malformed_part_of_the_last_tick_fails_the_next_with_its_name(
    key: str, value: object, tmp_path: Path
) -> None:
    path = tmp_path / "tick.json"
    path.write_text(json.dumps(json.loads(TICK.read_text(encoding="utf-8")) | {key: value}), encoding="utf-8")
    with pytest.raises(ShipmillError, match=rf"is malformed \({key}") as refused:
        load_tick(path)
    assert refused.value.fix == f"rm {path}"


@holds("test_gate_journal_gaps::test_s173_23_a_session_whose")
def test_s173_23_a_wait_ends_with_its_sessions_start_or_with_the_tick_when_that_is_unread() -> None:
    ready = (Ready("s1", 5, NOW - HOUR, WaitFrom.UPDATED), Ready("s2", 6, NOW - HOUR, WaitFrom.UPDATED))
    begun = (SessionBegun("s1", NOW + MINUTE), SessionBegun("s2", NOW + MINUTE))
    found = waits(ready, begun, {"s1"}, NOW + 5 * MINUTE)
    assert found == (ready[0].wait(NOW + MINUTE), ready[1].wait(NOW + 5 * MINUTE))
