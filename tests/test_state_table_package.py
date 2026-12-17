"""Spec 127 (#2432): the package reads triage_state.py's STATES through one loader, an open
issue's bucket comes from its state's holder and step, and `status --item` takes its stage from
the step"""

import dataclasses
from pathlib import Path
from typing import Any

import pytest

from shipmill import decision_label, status, triage_states
from shipmill.autonomy import Autonomy, AutonomyPolicy, StageKind
from shipmill.errors import ReleaseError
from shipmill.item_records import items
from shipmill.item_status import CHILDREN, PullDetail, Ref, bucket, explain
from shipmill.model import Condition, Holder, Kind, Labels, Step, Who, own_holder
from shipmill.state import triage
from shipmill.status import CLOSED_STATES, Facts, Issue, Pull, Row, report
from shipmill.triage_states import ISSUE_BUCKETS, bucket_of, issue_bucket, stage_of
from tests.test_status_picture import REPO, facts

NONE = PullDetail((), "", Labels())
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
# each open state's note as its fact gives it, the rest none
NOTES = {
    "OPPORTUNITY_CLOSED": "opportunity #8 closed planned",
    "IN_PROGRESS": "#9:open",
    "AGENT_DRAFT": "#9:draft",
    "AGENT_DRAFT_HELD": "#9:draft",
    "BLOCKED": "acme/web#5:open",
}
ALL_ACT = AutonomyPolicy(land=Autonomy.ACT)


def plain(state: str, **changes: object) -> Facts:
    """The state's plain reading: its fact's note, no verdict, a gate at act on every stage it
    works, and the watch row that hands it when its row names one"""
    row = triage_states.states()[state].row
    issue = dataclasses.replace(
        Issue(4, state, NOTES.get(state, ""), assignees=("amy",) if state == "WITH_PERSON" else ()),
        **changes,  # type: ignore[arg-type]
    )
    handing = [] if row is None else [Row(row, REPO, f"{state} #4" if row == "ISSUES" else "#4", True)]
    return facts(*handing, issues=[issue], autonomy=ALL_ACT)


def conditions(found: Facts) -> tuple[Condition, ...]:
    return explain(found, Ref("4", 4, None), lambda _: NONE, None).conditions


# -- S-127-7: the bucket comes from the holder and step ---------------------------------------


def test_s127_7_issue_lines_is_gone() -> None:
    assert not hasattr(status, "ISSUE_LINES")


@pytest.mark.parametrize("state", OPEN_STATES)
def test_s127_7_every_open_states_bucket_is_the_one_it_read_on_main(state: str) -> None:
    row = triage_states.states()[state]
    assert issue_bucket(state) == bucket_of(row.holder, row.step) == PINNED.get(state, "open")
    # its open question reads needs decision first, as on main
    shown = "needs decision" if state == "NEEDS_DECISION" else PINNED.get(state, "open")
    assert bucket(facts(issues=[Issue(4, state)]), 4, Kind.ISSUE) == shown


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


@pytest.mark.parametrize(("land", "shown"), [(Autonomy.OBSERVE, False), (Autonomy.PROPOSE, True), (Autonomy.ACT, True)])
def test_s127_8_an_agent_draft_issues_gate_condition_names_land_unless_land_is_observe(
    land: Autonomy, shown: bool
) -> None:
    """The walk hands an AGENT_DRAFT issue whenever land isn't observe, whatever fix's level"""
    gated = dataclasses.replace(plain("AGENT_DRAFT"), autonomy=AutonomyPolicy(land=land, fix=Autonomy.OBSERVE))
    turn = [c for c in conditions(gated) if c.reason.startswith("the gate takes it up")]
    assert [(c.who, c.step) for c in turn] == ([(Who.AGENT, Step.LAND)] if shown else [])


def test_s127_8_a_pull_request_keeps_its_gate_condition_at_land_act_only() -> None:
    pulls = facts(Row("PRS_OPEN", REPO, "#9", False), pulls=[Pull(9, False, "CLEAN", "main")])
    for land, shown in ((Autonomy.PROPOSE, False), (Autonomy.ACT, True)):
        found = dataclasses.replace(pulls, autonomy=AutonomyPolicy(land=land))
        reasons = [c.reason for c in explain(found, Ref("9", 9, None), lambda _: NONE, None).conditions]
        assert any(r.startswith("the gate takes it up") for r in reasons) is shown


# -- S-127-9: the plain reading names the row's holder -----------------------------------------


@pytest.mark.parametrize("state", OPEN_STATES)
def test_s127_9_each_states_plain_reading_names_its_rows_holder(state: str) -> None:
    assert own_holder(conditions(plain(state))) is triage_states.states()[state].holder


REFINING_VERDICTS = ("postponed", "upstream", "clarify", "won't fix")
REFINING_NOTES = (f"{CHILDREN}1/2 closed acme/web#5:open", "labelled blocked", "other/repo#5:open")


@pytest.mark.parametrize("state", [s for s in OPEN_STATES if not triage_states.states()[s].refined])
def test_s127_9_a_note_or_verdict_changes_no_unrefined_rows_holder(state: str) -> None:
    holder = triage_states.states()[state].holder
    for verdict in REFINING_VERDICTS:
        assert own_holder(conditions(plain(state, verdict=verdict))) is holder
    base = NOTES.get(state, "")
    if state != "OPPORTUNITY_CLOSED":  # its note is its grouping, read strictly
        for note in REFINING_NOTES:
            changed = plain(state, note=f"{base} {note}" if base else note)
            assert own_holder(conditions(changed)) is holder


def test_s127_9_a_note_or_verdict_does_change_a_refined_rows_holder() -> None:
    assert own_holder(conditions(plain("BLOCKED", note=f"{CHILDREN}1/2 closed acme/web#5:open"))) is Holder.POSTPONED
    assert own_holder(conditions(plain("TRIAGED", verdict="postponed"))) is Holder.POSTPONED
    refined = {s for s, row in triage_states.states().items() if row.refined}
    assert refined == {"BLOCKED", "TRIAGED", "WITH_PERSON"}


# -- S-127-10: UNTRUSTED waits on the maintainer -----------------------------------------------


def test_s127_10_an_untrusted_issue_names_a_condition_the_maintainer_clears_with_triage() -> None:
    found = facts(issues=[Issue(4, "UNTRUSTED")])
    (only,) = conditions(found)
    assert (only.who, only.step, only.holder) == (Who.MAINTAINER, Step.TRIAGE, Holder.MAINTAINER)
    assert "interactive session" in only.clears
    assert bucket(found, 4, Kind.ISSUE) == "open"  # its bucket stays


def test_s127_10_the_records_list_an_untrusted_issue_under_the_maintainer() -> None:
    listed = items(facts(issues=[Issue(4, "UNTRUSTED")]), lambda _: NONE, None)
    assert {n: i.holder for n, i in listed.items()} == {4: Holder.MAINTAINER}
    (item,) = listed.values()
    assert item.step is Step.TRIAGE


# -- S-127-11: one loader, strict at load ------------------------------------------------------


def test_s127_11_the_package_reads_the_wheels_triage_state_through_one_loader() -> None:
    """Since S-148-5 the one reading is the package module itself, imported, loading no file"""
    module = triage
    assert decision_label._triage() is module  # decision_label reads the same one
    assert module.__file__ == str(Path(triage_states.__file__).parent / "state" / "triage.py")
    loaded = triage_states.states()
    assert list(loaded) == [r.name for r in module.STATES]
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
    rows: list[Any] = list(triage.STATES)  # a row of any value, as a loader would read one
    rows[0] = dataclasses.replace(rows[0], **change)
    with pytest.raises(ReleaseError, match=fault):
        triage_states.parse(rows)


def test_s127_11_a_state_named_twice_raises_at_load() -> None:
    rows = list(triage.STATES)
    with pytest.raises(ReleaseError, match="names a state twice"):
        triage_states.parse([*rows, rows[0]])
