"""Spec 130 (#2656): the start predicate, src/shipmill/start.py, and the walk handing a build row
only when it holds nothing"""

import datetime as dt
import json
from dataclasses import replace

import pytest

from shipmill.claims import Claim, ClaimNumber, Holder, Until
from shipmill.errors import ReleaseError
from shipmill.findings import Finding, parse_findings
from shipmill.item_list import Blocker, Listing, Source
from shipmill.snapshot import printed
from shipmill.start import (
    ELSEWHERE,
    MAINTAINER,
    NOBODY,
    Asked,
    Candidate,
    Clause,
    Facts,
    Hold,
    HoldState,
    Kind,
    Start,
    clauses,
    holds,
    parse_start,
)
from shipmill.walk import Changes, Hand, Handed, Pick, Swept, Walked, walk

from .test_gate_walk import DECIDED, NEEDS_PR, NOW, REPO, WAITING
from .test_gate_walk import Source as Tiers
from .test_state_from_labels import item

DAY = dt.timedelta(hours=24)
OTHER = "elsewhere/lib"
FREE = Candidate(7, Start("NEEDS_PR"))
CLAIM = Claim(ClaimNumber(7), Holder("someone"), Until(NOW + dt.timedelta(minutes=30)))


def held(kind: Kind, on: str, state: HoldState = HoldState.OPEN, **keys: object) -> Hold:
    return Hold(kind, on, state, **keys)  # type: ignore[arg-type]


def record(*found: Hold, unheld: str = "UNBLOCKED") -> Candidate:
    return Candidate(7, Start(unheld, found))


def facts(*blockers: Blocker, claim: Claim | None = None, asked: Asked | None = None) -> Facts:
    return Facts(REPO, {7: blockers} if blockers else {}, claim, asked)


def walked(*rows: Finding, listing: Listing | None = None, handed: Handed | None = None, **keys: object) -> Walked:
    source = Tiers(
        {4: [r for r in rows if r.state == "NEEDS_DECISION"], 6: [r for r in rows if r.state != "NEEDS_DECISION"]}
    )
    pick = None if listing is None else Pick(lambda: listing, None, always=True)
    return walk(source, Changes("sig"), Swept(NOW, (), None), handed or Handed(), NOW, DAY, True, pick=pick, **keys)  # type: ignore[arg-type]


def held_clauses(found: Walked) -> dict[int, tuple[Clause, ...]]:
    return {n: clauses(h) for n, h in found.held}


def blocked_row(*records: tuple[int, Start]) -> Finding:
    """tier 6's BLOCKED candidates, as watch_state.py prints them in one row (S-130-11)"""
    return Finding("ISSUES_OPEN", REPO, "BLOCKED " + " ".join(f"#{n}" for n, _ in records), False, start=records)


# -- S-130-1: holds returns every holding clause in its order, each with reason, clears, holder


def test_s130_1_a_candidate_no_clause_holds_may_start() -> None:
    assert holds(FREE, facts(), NOW) == ()


def test_s130_1_every_holding_clause_comes_in_its_order_with_reason_clears_and_holder() -> None:
    candidate = record(
        held(Kind.VETO, f"{REPO}#40", HoldState.MERGED, until=NOW + DAY),
        held(Kind.REVERT, f"{REPO}#30"),
        held(Kind.SPEC, f"{REPO}#20"),
    )
    found = holds(
        candidate,
        facts(Blocker(REPO, 10, False, None), claim=CLAIM, asked=Asked(1, (8,))),
        NOW,
    )
    assert clauses(found) == (
        Clause.BLOCKER,
        Clause.SPEC,
        Clause.REVERT,
        Clause.VETO,
        Clause.CLAIM,
        Clause.QUESTIONS,
    )
    assert all(h.reason and h.clears and h.holder for h in found)
    assert [h.holder for h in found] == [f"{REPO}#10", f"{REPO}#20", f"{REPO}#30", NOBODY, ELSEWHERE, MAINTAINER]


# -- S-130-2: the blocker clause, from the list read's relations and text-wait lines


@pytest.mark.parametrize("source", [Source.RELATION, Source.LINE])
def test_s130_2_an_open_wait_of_either_source_holds_and_a_closed_one_does_not(source: Source) -> None:
    waiting = Blocker(REPO, 10, False, None, source)
    [found] = holds(FREE, facts(waiting), NOW)
    assert (found.clause, found.holder) == (Clause.BLOCKER, f"{REPO}#10")
    assert source.value in found.reason
    closed = replace(waiting, closed=True, closed_at=NOW - DAY)
    assert holds(FREE, facts(closed), NOW) == ()


def test_s130_2_the_start_records_open_blocker_holds_and_names_it_once() -> None:
    candidate = record(held(Kind.BLOCKER, f"{REPO}#10"), held(Kind.BLOCKER, f"{REPO}#11", HoldState.CLOSED))
    found = holds(candidate, facts(Blocker(REPO, 10, False, None)), NOW)
    assert [(h.clause, h.holder) for h in found] == [(Clause.BLOCKER, f"{REPO}#10")]


def test_s130_2_the_walk_holds_a_build_row_with_an_open_wait_on_the_list_read() -> None:
    listing = Listing({7: item(7, blockers=(Blocker(REPO, 10, False, None, Source.LINE),))})
    found = walked(NEEDS_PR, listing=listing)
    assert found.item is None and found.taken is None
    assert held_clauses(found) == {7: (Clause.BLOCKER,)}
    closed = Listing({7: item(7, blockers=(Blocker(REPO, 10, True, NOW - DAY, Source.LINE),))})
    assert walked(NEEDS_PR, listing=closed).item == NEEDS_PR


# -- S-130-3: the spec clause


def test_s130_3_an_open_spec_pull_request_holds_and_a_merged_one_does_not() -> None:
    [found] = holds(record(held(Kind.SPEC, f"{REPO}#20")), facts(), NOW)
    assert (found.clause, found.holder) == (Clause.SPEC, f"{REPO}#20")
    assert holds(record(held(Kind.SPEC, f"{REPO}#20", HoldState.MERGED)), facts(), NOW) == ()


def test_s130_3_the_first_walk_after_the_spec_merged_hands_the_issue_and_writes_nothing() -> None:
    spec_open = Start("UNBLOCKED", (held(Kind.SPEC, f"{REPO}#20"),))
    before = walked(blocked_row((7, spec_open)))
    assert before.item is None and held_clauses(before) == {7: (Clause.SPEC,)}
    assert before.handed == Handed()  # nothing recorded for a held candidate
    merged = Start("UNBLOCKED", (held(Kind.SPEC, f"{REPO}#20", HoldState.MERGED),))
    unblocked = Finding("ISSUES", REPO, "UNBLOCKED #7", True, (), "triage", start=((7, merged),))
    after = walked(unblocked)
    assert (after.item, after.held) == (unblocked, ())


# -- S-130-4: the revert clause


@pytest.mark.parametrize(
    ("state", "holding"), [(HoldState.OPEN, True), (HoldState.MERGED, False), (HoldState.CLOSED, False)]
)
def test_s130_4_a_standing_revert_holds_only_while_open(state: HoldState, holding: bool) -> None:
    found = holds(record(held(Kind.REVERT, f"{REPO}#30", state)), facts(), NOW)
    assert clauses(found) == ((Clause.REVERT,) if holding else ())


# -- S-130-5: the veto clause, by the walk's now


def test_s130_5_the_veto_window_holds_before_until_and_nothing_at_it() -> None:
    window = record(held(Kind.VETO, f"{REPO}#40", HoldState.MERGED, until=NOW + DAY))
    [found] = holds(window, facts(), NOW)
    assert (found.clause, found.holder) == (Clause.VETO, NOBODY)
    assert holds(window, facts(), NOW + DAY) == ()


def test_s130_5_an_unanswered_veto_holds_whenever_it_came() -> None:
    vetoed = record(held(Kind.VETO, f"{REPO}#40", HoldState.MERGED, vetoed="amy"))
    [found] = holds(vetoed, facts(), NOW + 30 * DAY)
    assert (found.clause, found.holder) == (Clause.VETO, MAINTAINER)


def test_s130_5_the_window_ending_hands_the_issue_on_the_first_walk_after_it() -> None:
    window = Start("UNBLOCKED", (held(Kind.VETO, f"{REPO}#40", HoldState.MERGED, until=NOW + DAY),))
    row = Finding("ISSUES", REPO, "UNBLOCKED #7", True, (), "triage", start=((7, window),))
    assert walked(row).item is None
    source = Tiers({6: [row]})
    later = walk(source, Changes("sig"), Swept(NOW, (), None), Handed(), NOW + DAY, DAY, True)
    assert later.item == row


# -- S-130-7: an open blocker that is no stack base holds


@pytest.mark.parametrize(
    "blocker",
    [
        held(Kind.BLOCKER, f"{REPO}#10"),  # no open pull request
        held(Kind.BLOCKER, f"{OTHER}#10", pr=None),  # another repo's issue
    ],
)
def test_s130_7_an_open_blocker_with_no_stack_base_holds_by_blocker(blocker: Hold) -> None:
    [found] = holds(record(blocker), facts(), NOW)
    assert found.clause is Clause.BLOCKER
    assert found.holder == (ELSEWHERE if blocker.repo == OTHER else blocker.on)


def test_s130_7_a_blocked_candidate_is_never_handed_as_a_stack() -> None:
    base = Start("UNBLOCKED", (held(Kind.BLOCKER, f"{REPO}#10", pr=12),))
    found = walked(blocked_row((7, base)))
    assert found.item is None and held_clauses(found) == {7: (Clause.BLOCKER,)}


# -- S-130-8: the claim clause


def test_s130_8_a_live_claim_by_another_holder_holds_a_candidate() -> None:
    [found] = holds(FREE, facts(claim=CLAIM), NOW)
    assert (found.clause, found.holder) == (Clause.CLAIM, ELSEWHERE)
    assert holds(Candidate(8, Start("NEEDS_PR")), facts(claim=CLAIM), NOW) == ()  # another number's claim


def test_s130_8_the_walk_holds_a_claimed_candidate_and_a_claim_keeps_holding_any_other_subject() -> None:
    claims = {7: CLAIM, 4: replace(CLAIM, number=ClaimNumber(4))}
    found = walked(NEEDS_PR, DECIDED, claimed=lambda: claims)
    assert found.item is None
    assert held_clauses(found) == {7: (Clause.CLAIM,)}  # DECIDED #4 is no candidate
    assert found.claim == claims[4]  # taken as spec 102 says, the first taken item's claim


# -- S-130-10: the questions clause


def test_s130_10_the_questions_clause_holds_at_the_limit() -> None:
    [found] = holds(FREE, facts(asked=Asked(2, (8, 12))), NOW)
    assert (found.clause, found.holder) == (Clause.QUESTIONS, MAINTAINER)
    assert "1 answer" in found.clears


def test_s130_10_the_walk_at_the_limit_holds_build_rows_by_the_questions_clause() -> None:
    found = walked(WAITING, NEEDS_PR, questions=1)
    assert found.item is None and found.questions is not None and found.questions.held == (7,)
    assert held_clauses(found) == {7: (Clause.QUESTIONS,)}


# -- S-130-12: a held subject is no item, records no hand, and its idle hand keeps its mark


def test_s130_12_a_held_build_row_is_neither_handed_nor_recorded() -> None:
    listing = Listing({7: item(7, blockers=(Blocker(REPO, 10, False, None),))})
    found = walked(NEEDS_PR, listing=listing)
    assert (found.item, found.taken, found.more) == (None, None, ())
    assert "ISSUES NEEDS_PR #7" not in found.handed.hands


def test_s130_12_a_held_subjects_idle_hand_keeps_its_mark_and_one_due_after_idle_days_drops() -> None:
    listing = Listing({7: item(7, blockers=(Blocker(REPO, 10, False, None),))})
    key = "ISSUES NEEDS_PR #7"
    recent = Handed({key: Hand("s0", NOW - 2 * DAY, idle=True)})
    assert walked(NEEDS_PR, listing=listing, handed=recent, idle_days=7).handed.hands[key].idle
    old = Handed({key: Hand("s0", NOW - 8 * DAY, idle=True)})
    assert key not in walked(NEEDS_PR, listing=listing, handed=old, idle_days=7).handed.hands


def test_s130_12_a_row_with_one_held_subject_hands_the_rest() -> None:
    row = Finding("ISSUES", REPO, "NEEDS_PR #7 #9", True, (), "triage")
    listing = Listing({7: item(7, blockers=(Blocker(REPO, 10, False, None),)), 9: item(9)})
    found = walked(row, listing=listing)
    assert found.item is not None and found.item.detail == "NEEDS_PR #9"
    assert held_clauses(found) == {7: (Clause.BLOCKER,)}


# -- the start record as the gate reads it (S-130-11's shape)


def test_s130_1_the_gate_reads_a_rows_start_records_and_the_snapshot_prints_them_back() -> None:
    line = {
        "state": "ISSUES",
        "subject": REPO,
        "detail": "UNBLOCKED #7",
        "agent": True,
        "fix": "triage",
        "impact": [],
        "start": {
            "7": {
                "unheld": "UNBLOCKED",
                "holds": [
                    {
                        "kind": "veto",
                        "on": f"{REPO}#40",
                        "state": "merged",
                        "until": "2026-10-28T12:00:00Z",
                        "vetoed": None,
                        "pr": None,
                    },
                    {
                        "kind": "blocker",
                        "on": f"{REPO}#10",
                        "state": "closed",
                        "until": None,
                        "vetoed": None,
                        "pr": "#12",
                    },
                ],
            }
        },
    }
    [row] = parse_findings(json.dumps(line))
    record_7 = row.started(7)
    assert record_7 is not None and record_7.holds[0].until == NOW + DAY and record_7.holds[1].pr == 12
    assert printed(row) == line


@pytest.mark.parametrize(
    "found",
    [
        [],
        {"x": {"unheld": "NEEDS_PR", "holds": []}},
        {"7": {"unheld": "TRIAGED", "holds": []}},
        {"7": {"unheld": ["NEEDS_PR"], "holds": []}},
        {
            "7": {
                "unheld": "NEEDS_PR",
                "holds": [
                    {"kind": ["spec"], "on": "o/r#2", "state": "open", "until": None, "vetoed": None, "pr": None}
                ],
            }
        },
        {"7": {"unheld": "NEEDS_PR", "holds": [{"kind": "label"}]}},
        {
            "7": {
                "unheld": "NEEDS_PR",
                "holds": [{"kind": "spec", "on": "#20", "state": "open", "until": None, "vetoed": None, "pr": None}],
            }
        },
    ],
)
def test_s130_1_a_malformed_start_record_is_refused(found: object) -> None:
    with pytest.raises(ReleaseError):
        parse_start(found)


def test_s130_1_only_an_issues_or_issues_open_row_carries_start_records() -> None:
    line = {"state": "PRS_OPEN", "subject": REPO, "detail": "#3", "agent": False, "fix": None, "start": {}}
    with pytest.raises(ReleaseError, match="only an ISSUES or ISSUES_OPEN row has start"):
        parse_findings(json.dumps(line))
