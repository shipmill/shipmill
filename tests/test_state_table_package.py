"""Spec 127 (#2432): the package reads triage_state.py's STATES through one loader, an open
issue's bucket comes from its state's holder and step, and its stage from the step. What
`status --item` and `queue` read of a state's conditions (S-127-9, S-127-10, and S-127-8's
gate condition) went with them (#3048, D-205)"""

import dataclasses
from pathlib import Path
from typing import Any

import pytest

from shipmill import decision_label, status, triage_states
from shipmill.autonomy import StageKind
from shipmill.domain.items import item_rules
from shipmill.errors import ReleaseError
from shipmill.model import Holder, Step
from shipmill.state import triage
from shipmill.status import CLOSED_STATES, Issue, report
from shipmill.triage_states import ISSUE_BUCKETS, bucket_of, issue_bucket, stage_of
from tests.test_status_picture import facts

# the bucket each state read on main at 6c0df490, status.py's ISSUE_LINES then; any other: open
PINNED = {
    **dict.fromkeys(
        (
            "MARKER_MALFORMED",  # spec 160: shipmill's own broken marker, triage's to fix
            "UNREAD",  # spec 160 (S-160-13): a text owed a reading, triage's to read
            "LEGACY",  # D-199 (S-160-33): a legacy text of shipmill's own, triage's to read afresh
            "NEW",
            "DECIDED",
            "RELAY_REFUSED",
            "VETOED",
            "REVISIT",
            "SPEC_REFUSED",
            "UNFILLED",
            "MALFORMED_DEPENDS",
            "HOLD_UNLINKED",
            "CYCLE",
            "DONE_NOT_CLOSED",
            "STALE_HANDOFF",
            "HANDOFF_DUE",
            "VERIFY_DUE",
            "CHECK_FAILED",
            "NO_ASSIGNEE",
            "ASSIGN_DUE",
            "OFF_MILESTONE",
            "PARKED_DUE",
            "OPPORTUNITY_CLOSED",
        ),
        "to triage",
    ),
    **dict.fromkeys(("NEEDS_PR", "UNBLOCKED"), "to build"),
    **dict.fromkeys(("IN_PROGRESS", "AGENT_DRAFT", "AGENT_DRAFT_HELD"), "in progress"),
    **dict.fromkeys(("BLOCKED", "POSTPONED", "TRIAGED", "WITH_PERSON"), "parked"),
}
OPEN_STATES = [s for s in triage_states.states() if s not in CLOSED_STATES]
# -- S-127-7: the bucket comes from the holder and step ---------------------------------------


def test_s127_7_issue_lines_is_gone() -> None:
    assert not hasattr(status, "ISSUE_LINES")


@pytest.mark.parametrize("state", OPEN_STATES)
def test_s127_7_every_open_states_bucket_is_the_one_it_read_on_main(state: str) -> None:
    row = triage_states.states()[state]
    assert issue_bucket(state) == bucket_of(row.holder, row.step) == PINNED.get(state, "open")


@pytest.mark.parametrize("state", list(triage_states.states()))
def test_s127_7_the_pictures_issue_groups_are_unchanged(state: str) -> None:
    listed = [line.strip() for line in report(facts(issues=[Issue(4, state)])).lines if "/issues/4" in line]
    if state in PINNED:
        assert len(listed) == 1 and listed[0].startswith(PINNED[state])
    else:  # an open state on no issue line, or a closed one on its own close line
        assert not any(line.startswith(ISSUE_BUCKETS) for line in listed)


@pytest.mark.parametrize(
    ("holder", "step", "shown"),
    [
        (Holder.AGENT, Step.LAND, "in progress"),
        (Holder.NOBODY, Step.LAND, "in progress"),
        (Holder.AGENT, Step.TRIAGE, "to triage"),
        (Holder.AGENT, Step.BUILD, "to build"),
        (Holder.NOBODY, Step.BUILD, "in progress"),
        (Holder.NOBODY, None, "parked"),
        (Holder.POSTPONED, None, "parked"),
        (Holder.PEOPLE, Step.PERSON, "parked"),
        (Holder.MAINTAINER, Step.TRIAGE, "open"),
        (Holder.MAINTAINER, Step.DECIDE, "open"),
        (Holder.ELSEWHERE, None, "open"),
        (Holder.PEOPLE, Step.BUILD, "open"),
    ],
)
def test_s127_7_the_specs_step_and_holder_table(holder: Holder, step: Step | None, shown: str) -> None:
    assert bucket_of(holder, step) == shown


def test_s127_7_a_state_the_table_doesnt_name_reads_open() -> None:
    assert issue_bucket("NO_SUCH_STATE") == "open"


# -- S-127-8: the stage comes from the step ----------------------------------------------------


@pytest.mark.parametrize("state", OPEN_STATES)
def test_s127_8_the_stage_is_the_states_step(state: str) -> None:
    step = triage_states.states()[state].step
    expected = {Step.TRIAGE: StageKind.TRIAGE, Step.BUILD: StageKind.FIX, Step.LAND: StageKind.LAND}
    assert stage_of(state) == (None if step is None else expected.get(step))


# -- S-127-11: one loader, strict at load ------------------------------------------------------


def test_s127_11_the_package_reads_the_wheels_triage_state_through_one_loader() -> None:
    """Since S-148-5 the one reading is the package module itself, imported, loading no file"""
    module = triage
    assert decision_label._triage() is module  # decision_label reads the same one
    assert module.__file__ == str(Path(triage_states.__file__).parent / "state" / "triage.py")
    loaded = triage_states.states()
    assert list(loaded) == [r.name for r in item_rules.STATES]
    assert all(isinstance(s.holder, Holder) for s in loaded.values())
    assert all(s.step is None or isinstance(s.step, Step) for s in loaded.values())
    package = Path(triage_states.__file__).parent
    readers = [p.name for p in package.glob("*.py") if '"triage_state.py")' in p.read_text(encoding="utf-8")]
    assert readers == []  # no loader of the script in the package


@pytest.mark.parametrize(
    ("change", "fault"),
    [
        ({"holder": "robot"}, "unknown holder 'robot'"),
        ({"holder": None}, "unknown holder None"),
        ({"step": "ship"}, "unknown step 'ship'"),
        ({"step": 3}, "unknown step 3"),
        ({"refined": "yes"}, "refined that is no bool"),
        ({"tier": "6"}, "tier that is no number"),
    ],
)
def test_s127_11_a_row_with_an_unknown_holder_or_step_raises_at_load(change: dict[str, object], fault: str) -> None:
    rows: list[Any] = list(item_rules.STATES)  # a row of any value, as a loader would read one
    rows[0] = dataclasses.replace(rows[0], **change)
    with pytest.raises(ReleaseError, match=fault):
        triage_states.parse(rows)


def test_s127_11_a_state_named_twice_raises_at_load() -> None:
    rows = list(item_rules.STATES)
    with pytest.raises(ReleaseError, match="names a state twice"):
        triage_states.parse([*rows, rows[0]])
