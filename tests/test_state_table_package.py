"""Spec 127 (#2432): the package reads triage_state.py's STATES through one loader, an open
issue's bucket comes from its state's holder and step, and its stage from the step. What
`status --item` and `queue` read of a state's conditions (S-127-9, S-127-10, and S-127-8's
gate condition) went with them (#3048, D-205)"""

import dataclasses
from pathlib import Path
from typing import Any

import pytest

import shipmill
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item_rules, triage_states
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.stage import StageKind
from shipmill.domain.items.step import Step
from shipmill.domain.items.triage_states import bucket_of, issue_bucket, stage_of
from shipmill.ops.status_facts import CLOSED_STATES
from shipmill.ops.status_report import Issue, report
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
            "INCIDENT",  # #4027: an unattended triage leaves it to the incident row of the watch
        ),
        "to triage",
    ),
    **dict.fromkeys(("NEEDS_PR", "UNBLOCKED"), "to build"),
    **dict.fromkeys(("IN_PROGRESS", "AGENT_DRAFT", "AGENT_DRAFT_HELD"), "in progress"),
    **dict.fromkeys(("BLOCKED", "POSTPONED", "TRIAGED", "WITH_PERSON", "AUTHOR_UNKNOWN"), "parked"),
}
# #3967: where `shipmill status` puts an issue of each state: its group, and the kind there
BUCKET_PLACES = {"to triage": "next triage", "to build": "next build", "parked": "waits_on_others person_takes_up"}
STATE_PLACES = {
    "VERIFY_DUE": "next verify",  # a session runs its check
    "AGENT_DRAFT": "next land",
    "IN_PROGRESS": "waits_on_others item",
    "AGENT_DRAFT_HELD": "waits_on_others item",
    "WITH_PERSON": "waits_on_others person",
    "POSTPONED": "waits_on_others time",  # with no condition: the next stable release (spec 061)
    "UPSTREAM": "waits_on_others upstream",
    "NEEDS_DECISION": "waits_on_you answer",
    "PROPOSED": "waits_on_you do",  # #4027: start the release or the deploy, or decline it
    "UNTRUSTED": "waits_on_you do",
    "UPSTREAM_UNOWNED": "waits_on_you do",
    # closed issues triage must still look at
    "SUSPECT_CLOSE": "next triage",
    "DECLINE_RECHECK": "next triage",
    "VERIFY_CLOSED": "next verify",
}
OPEN_STATES = [s for s in triage_states.states() if s not in CLOSED_STATES]
# -- S-127-7: the bucket comes from the holder and step ---------------------------------------


@pytest.mark.parametrize("state", OPEN_STATES)
def test_s127_7_every_open_states_bucket_is_the_one_it_read_on_main(state: str) -> None:
    row = triage_states.states()[state]
    assert issue_bucket(state) == bucket_of(row.holder, row.step) == PINNED.get(state, "open")


@pytest.mark.parametrize("state", list(triage_states.states()))
def test_s127_7_the_pictures_issue_groups_are_unchanged(state: str) -> None:
    found = report(facts(issues=[Issue(4, state)]))
    places = [f"waits_on_you {step.action}" for step in found.waits_on_you.items]
    places += [f"waits_on_others {wait.on}" for wait in found.waits_on_others.items]
    places += [f"next {work.kind}" for work in found.next.items]
    if state == "AUTHOR_UNKNOWN":  # #4027: no group says who holds it, and `unread` says why
        assert (places, found.folded, found.unplaced.total) == ([], 0, 1)
        return
    expected = STATE_PLACES.get(state) or BUCKET_PLACES[PINNED[state]]
    assert places == [expected]  # one group, once
    assert (found.folded, found.unplaced.total) == (0, 0)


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
    """Since S-148-5 the one reading is the package's own rules, imported, loading no file"""
    loaded = triage_states.states()
    assert list(loaded) == [r.name for r in item_rules.STATES]
    assert all(isinstance(s.holder, Holder) for s in loaded.values())
    assert all(s.step is None or isinstance(s.step, Step) for s in loaded.values())
    package = Path(shipmill.__file__).parent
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
    with pytest.raises(ShipmillError, match=fault):
        triage_states.parse(rows)


def test_s127_11_a_state_named_twice_raises_at_load() -> None:
    rows = list(item_rules.STATES)
    with pytest.raises(ShipmillError, match="names a state twice"):
        triage_states.parse([*rows, rows[0]])
