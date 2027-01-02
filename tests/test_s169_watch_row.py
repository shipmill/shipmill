"""S-169-28: the watch's row is one type, `domain.gate.watch_row.WatchRow`, which the gate reads from
there with the rows it had. `tests/fixtures/watch_rows/expected.json` holds what the release before
it, 0.386.1, printed and what its gate made of each row (its `write.py` says how)"""

import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.reconcile.state_read import StateRead
from shipmill.store.walk_records import record_of, row_of

from . import watch_out as watch
from .fixtures.watch_rows import write as fixture
from .tick_parts import watch_state

EXPECTED = json.loads((Path(fixture.__file__).parent / "expected.json").read_text(encoding="utf-8"))
NOW = fixture.NOW
SINCE = {"UPSTREAM_CHILD_UNREADABLE"}  # the states added after that release (#3758)
# the broken hands whose refusal is now worded as the gate's own reader words it; still a refusal
REWORDED = {
    "at not a time": "PRS_OPEN #1: Invalid isoformat string: 'yesterday'",
    "at without a zone": "PRS_OPEN #1.at has no time zone",
    "at a number": "PRS_OPEN #1.at must be a timestamp string",
    "idle on no subject": "0011aabb: only a subject's hand is idle",
    "until alone": "PRS_OPEN #1: only a hand whose session ended error, with errors, has until",
    "until not a time": "PRS_OPEN #1: Invalid isoformat string: 'x'",
}
# #4032: an idle hand whose time to be handed again passed before NOW is handed on the next walk, as taken_again says
RETIMED = {"all: idle, 3 days": ("2026-12-23 10:00 UTC", "on the next walk")}


def test_s169_28_every_row_prints_and_reads_in_the_gate_as_the_previous_release_had_it() -> None:
    printed = json.loads(json.dumps(fixture.rows()))
    found = {k: v for k, v in printed.items() if k.partition(" ")[0] not in SINCE}
    assert len(found) < len(printed)
    assert found.keys() == EXPECTED["rows"].keys()
    assert {k: v for k, v in found.items() if v != EXPECTED["rows"][k]} == {}


def test_s169_28_a_start_record_prints_as_triage_gave_it_or_is_refused() -> None:
    """The words of a refusal name the command now, `state triage` (S-169-30)"""
    before = [said for said in EXPECTED["starts"] if not said.endswith("not {unheld, holds}")]
    found = fixture.starts()
    assert len(found) == len(before) and found[:2] == before[:2]
    for said, was in zip(found[2:], before[2:], strict=True):
        assert was.startswith("refused: error: triage_state.py's #7 has start ")
        assert said.startswith("refused: error: state triage's #7 has ")


def test_s169_28_the_gates_hands_give_the_rows_they_gave_and_a_broken_file_is_refused(tmp_path: Path) -> None:
    found = fixture.hands(tmp_path)
    assert found.keys() == EXPECTED["hands"].keys()
    changed = {k: v for k, v in found.items() if v != EXPECTED["hands"][k] and k not in RETIMED}
    for name, (was, now) in RETIMED.items():
        assert found[name] == json.loads(json.dumps(EXPECTED["hands"][name]).replace(was, now))
    assert {k.rsplit(": ", 1)[0] for k in changed} == set(REWORDED)
    for name, said in changed.items():
        assert EXPECTED["hands"][name].startswith("refused: error: <folder>/handed.json: ")
        assert said == f"refused: error: <folder>/handed.json: {REWORDED[name.rsplit(': ', 1)[0]]}"


def test_s169_28_the_watch_refuses_wake_on_no_subject_as_the_gate_does(tmp_path: Path) -> None:
    """The one hand the watch's own reader took and the gate's refuses: the gate never writes it"""
    path = tmp_path / "handed.json"
    path.write_text(json.dumps({"0011aabb": {**fixture.HAND, "wake": "idle"}}), encoding="utf-8")
    with pytest.raises(watch.Refused, match="only a subject's hand has wake"):
        watch.idle_rows(path, NOW)


def test_s169_28_the_gate_walks_the_rows_the_watch_made(tmp_path: Path) -> None:
    """No copy between them: a tier's and the sweep's rows are the read's own"""
    made = [watch.Row("BOT_FAILED", "a.yml", "failed", "gh run rerun 5"), watch.Row("PRS_OPEN", "o/r", "#3")]

    def reader(words: list[str], env: Mapping[str, str] | None, known: Mapping[str, object]) -> watch.GateRead:
        return watch.GateRead(made, "")

    source = watch_state("o/r", tmp_path, StateRead(), tmp_path / "state", NOW, reader=reader)
    for rows in (source.tier(3, Changes("sig", known={})), source.sweep(Changes("sig"))):
        assert [id(r) for r in rows] == [id(r) for r in made]
    assert {type(r) for r in made} == {WatchRow}


@pytest.mark.parametrize(
    "kept",
    [
        {"state": "BOT_STALLED", "subject": "a.yml", "detail": "d", "agent": False, "fix": None},
        {"state": "FEEDBACK_DUE", "subject": "o/r", "detail": "NEW_FEEDBACK #4", "agent": True, "fix": "f"},
        {"state": "GONE_STATE", "subject": "o/r", "detail": "", "agent": True, "fix": None},
    ],
)
def test_s169_28_a_sweep_row_another_release_kept_stays_as_it_wrote_it(kept: dict[str, object]) -> None:
    """gate.json's rows are read with their own agent and held to no rule of this release, and are
    written back with the same five keys, which is all another release takes"""
    row = row_of(kept)
    assert row.agent is kept["agent"] and record_of(row) == kept


def test_s169_28_two_reads_of_one_row_are_equal_whether_or_not_the_chain_walk_ran() -> None:
    unweighed, weighed = watch.Row("ISSUES", "o/r", "NEW #1", "f"), watch.Row("ISSUES", "o/r", "NEW #1", "f", impact=())
    assert unweighed == weighed and hash(unweighed) == hash(weighed)
    assert "impact" not in unweighed.json() and weighed.json()["impact"] == []
