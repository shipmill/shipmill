"""Spec 061: the gate hands an item of tier 3, 4, or 6 by its subjects, the issues and pull
requests its detail names, and a subject whose last session wrote nothing on it waits until it
changes. The fake source of test_gate_walk.py logs every read, issue updatedAt reads included"""

import datetime as dt
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import pytest

from shipmill.agents import Mode
from shipmill.domain.gate.change_check import Changes, Pull
from shipmill.domain.gate.gate_records import Action, Hand, Handed, Head
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.item_identity import item_key, subjects
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.prompt import CUT_LINE
from shipmill.domain.gate.session_state import Deaths
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.errors import ReleaseError
from shipmill.forge.change_check import PAGE, change_query, issue_query, issue_updates
from shipmill.host.git import Git, state_dir
from shipmill.store.gate_records import HANDED, TICK, load_handed, save_handed
from shipmill.store.launches import RECORD, save_launch
from shipmill.store.walk_records import CURSOR

from .old_tick import Decision
from .test_gate import FakeClaude, checkout
from .test_gate_walk import (
    INCIDENT,
    NOW,
    ONE,
    REPO,
    Source,
    cfg,
    changed,
    dead_launch,
    graphql_answer,
    handed,
    pull,
    tick,
)

__all__ = ["checkout"]  # the fixture, imported for the tests below

VERIFY = Finding("ISSUES", REPO, "VERIFY_DUE #842 #900", True, (), "triage")
SHA = "a" * 40
PRS = Finding("PRS_OPEN", REPO, "#3", False, ((3, SHA),), "land")
DAY = dt.timedelta(hours=24)
BEFORE = NOW - dt.timedelta(hours=25)  # a hand past retry_hours (24)


def seed(git: Git, hands: Mapping[str, Hand]) -> None:
    save_handed(state_dir(git) / HANDED, Handed(hands))


def hand(at: dt.datetime = BEFORE, session: str = "s0", head: Head | None = None, idle: bool = False) -> Hand:
    return Hand(GateSession(session), at, head, idle)


# -- handing by subject


def test_s061_1_a_launch_of_tier_3_4_or_6_records_one_hand_per_subject(checkout: Git) -> None:
    tick(checkout, Source({6: [VERIFY]}))
    assert handed(checkout) == {
        "ISSUES VERIFY_DUE #842": {"session": "s1", "at": NOW.isoformat()},
        "ISSUES VERIFY_DUE #900": {"session": "s1", "at": NOW.isoformat()},
    }
    for name in (HANDED, RECORD):
        (state_dir(checkout) / name).unlink()
    pulls = {3: Pull(Head(SHA, "SUCCESS"), NOW)}
    tick(checkout, Source({3: [PRS]}, signature="next", pulls=pulls))
    assert handed(checkout) == {
        "PRS_OPEN #3": {"session": "s1", "at": NOW.isoformat(), "head": SHA, "rollup": "SUCCESS"}
    }


def test_s061_1_a_launch_of_tier_1_records_its_fingerprint_as_before(checkout: Git) -> None:
    tick(checkout, Source({1: [INCIDENT]}))
    assert handed(checkout) == {item_key(INCIDENT): {"session": "s1", "at": NOW.isoformat()}}


def test_s061_1_subjects_are_digits_the_gate_parsed() -> None:
    assert subjects(VERIFY) == (842, 900)
    assert subjects(PRS) == (3,)
    assert subjects(Finding("VETOED", REPO, "#2 #7", True)) == (2, 7)
    assert subjects(INCIDENT) is None  # tier 1: its fingerprint
    # a detail with any other word names no subjects: SPEC_UNSPLIT names a spec
    assert subjects(Finding("ISSUES", "docs/specs/001-a.md", "SPEC_UNSPLIT S-001 Fix #9 (docs)", True)) is None
    assert subjects(Finding("LAND_DUE", "#5", "Deploy: the land window is open", False)) is None


def test_s061_1_handed_json_round_trips_and_refuses_a_malformed_hand(checkout: Git) -> None:
    path = state_dir(checkout) / HANDED
    hands = {
        "PRS_OPEN #3": hand(head=Head(SHA, None), idle=True),
        "ISSUES VERIFY_DUE #842": hand(),
        item_key(INCIDENT): hand(NOW),
    }
    seed(checkout, hands)
    assert load_handed(path) == Handed(hands)
    assert json.loads(path.read_text())["PRS_OPEN #3"] == {
        "session": "s0",
        "at": BEFORE.isoformat(),
        "head": SHA,
        "rollup": None,
        "idle": True,
    }
    for bad in (
        {"PRS_OPEN #3": {"session": "s0", "at": NOW.isoformat(), "head": SHA}},  # a head without its rollup
        {"PRS_OPEN #3": {"session": "s0", "at": NOW.isoformat(), "idle": "yes"}},
        {"0123456789abcdef": {"session": "s0", "at": NOW.isoformat(), "idle": True}},  # a fingerprint is never idle
        {"PRS_OPEN #3": {"session": "s0", "at": NOW.isoformat(), "seen": 1}},
    ):
        path.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(ReleaseError, match="malformed"):
            load_handed(path)


def test_s061_2_an_item_is_cut_to_its_subjects_not_taken(checkout: Git) -> None:
    seed(checkout, {"ISSUES VERIFY_DUE #842": hand(NOW - dt.timedelta(hours=1))})
    claude = FakeClaude()
    decision = tick(checkout, Source({6: [VERIFY]}), claude=claude)
    cut = Finding("ISSUES", REPO, "VERIFY_DUE #900", True, (), "triage")
    assert (decision.action, decision.work, decision.subjects) == (Action.LAUNCH, (cut,), (900,))
    _, text = claude.launched[0]
    assert f"\n- ISSUES VERIFY_DUE {REPO}: #900 (tier 6)\n  fix: triage\n{CUT_LINE}\n" in text
    assert "#842" not in text
    found = handed(checkout)
    assert found["ISSUES VERIFY_DUE #900"] == {"session": "s1", "at": NOW.isoformat()}
    assert found["ISSUES VERIFY_DUE #842"]["session"] == "s0"  # its own hand, untouched


def test_s061_2_an_item_with_no_subject_taken_is_handed_whole_naming_every_subject(checkout: Git) -> None:
    """#3447: the whole item names each of its subjects, without CUT_LINE"""
    claude = FakeClaude()
    decision = tick(checkout, Source({6: [VERIFY]}), claude=claude)
    assert (decision.work, decision.subjects) == ((VERIFY,), ())
    _, text = claude.launched[0]
    assert f"\n- ISSUES VERIFY_DUE {REPO}: #842 #900 (tier 6)\n" in text and CUT_LINE not in text


def test_s061_3_an_item_whose_every_subject_is_taken_is_no_item(checkout: Git) -> None:
    within = NOW - dt.timedelta(hours=1)
    seed(checkout, {"ISSUES VERIFY_DUE #842": hand(within), "ISSUES VERIFY_DUE #900": hand(within, "s9")})
    decision = tick(checkout, Source({6: [VERIFY]}))
    again = (within + DAY).isoformat(timespec="minutes")
    assert (decision.action, decision.work) == (Action.UNCHANGED, (VERIFY,))
    first = f"ISSUES VERIFY_DUE {REPO} (tier 6)"
    assert decision.reason.startswith(
        f"every item was handed; the first, {first}, went to session s0; retried after {again};"
    )


# -- a subject is taken


def idle_tick(checkout: Git, claude: FakeClaude) -> Decision:
    """A tick whose only item's subject, #842, is unchanged since its hand past retry_hours"""
    seed(checkout, {"ISSUES VERIFY_DUE #842": hand()})
    source = Source({6: [Finding("ISSUES", REPO, "VERIFY_DUE #842", True, (), "triage")]})
    source.issued = {842: BEFORE - dt.timedelta(minutes=6)}
    return tick(checkout, source, claude=claude, agents=cfg(sweep_hours=48))


def test_s061_4_an_issue_unchanged_since_its_hand_is_idle(checkout: Git) -> None:
    claude = FakeClaude()
    decision = idle_tick(checkout, claude)
    assert decision.action is Action.UNCHANGED and not claude.launched
    assert handed(checkout) == {"ISSUES VERIFY_DUE #842": {"session": "s0", "at": BEFORE.isoformat(), "idle": True}}


def test_s061_10_an_unchanged_tick_whose_first_subject_is_idle_says_it_waits_for_a_change(checkout: Git) -> None:
    decision = idle_tick(checkout, FakeClaude())
    assert decision.action is Action.UNCHANGED
    assert decision.reason.startswith(
        "every item was handed; the first, ISSUES VERIFY_DUE #842, went to session s0, which wrote nothing on it;"
        " it waits for a change; read tiers"
    )


@pytest.mark.parametrize(
    "updated",
    [BEFORE - dt.timedelta(minutes=5), BEFORE + dt.timedelta(hours=1)],
    ids=["at the hand less 5 minutes", "after the hand"],
)
def test_s061_6_an_issue_updated_since_its_hand_is_handed_again(checkout: Git, updated: dt.datetime) -> None:
    seed(checkout, {"ISSUES VERIFY_DUE #842": hand()})
    source = Source({6: [Finding("ISSUES", REPO, "VERIFY_DUE #842", True, (), "triage")]}, issued={842: updated})
    decision = tick(checkout, source)
    assert decision.action is Action.LAUNCH
    assert handed(checkout) == {"ISSUES VERIFY_DUE #842": {"session": "s1", "at": NOW.isoformat()}}


def test_s061_6_an_issue_whose_updated_at_github_doesnt_give_reads_changed(checkout: Git) -> None:
    seed(checkout, {"ISSUES VERIFY_DUE #842": hand()})
    source = Source({6: [Finding("ISSUES", REPO, "VERIFY_DUE #842", True, (), "triage")]})
    assert tick(checkout, source).action is Action.LAUNCH


def test_s061_5_a_pull_request_unchanged_since_its_hand_is_idle(checkout: Git) -> None:
    head = Head(SHA, "SUCCESS")
    seed(checkout, {"PRS_OPEN #3": hand(head=head)})
    source = Source({3: [PRS]}, pulls={3: Pull(head, BEFORE - dt.timedelta(hours=1))})
    decision = tick(checkout, source)
    assert (
        decision.action is Action.UNCHANGED
        and "PRS_OPEN #3, went to session s0, which wrote nothing" in decision.reason
    )
    assert not any(r.startswith("issues") for r in source.reads)  # its updatedAt is the change check's
    assert handed(checkout)["PRS_OPEN #3"]["idle"] is True


@pytest.mark.parametrize(
    "now",
    [
        Pull(Head("b" * 40, "SUCCESS"), BEFORE - dt.timedelta(hours=1)),
        Pull(Head(SHA, "FAILURE"), BEFORE - dt.timedelta(hours=1)),
        Pull(Head(SHA, "SUCCESS"), BEFORE),
    ],
    ids=["a new head", "a new rollup", "a later updatedAt"],
)
def test_s061_5_a_pull_request_that_changed_is_handed_again_and_its_hand_replaced(checkout: Git, now: Pull) -> None:
    seed(checkout, {"PRS_OPEN #3": hand(head=Head(SHA, "SUCCESS"))})
    row = Finding("PRS_OPEN", REPO, "#3", False, ((3, now.head.sha),), "land")
    decision = tick(checkout, Source({3: [row]}, pulls={3: now}))
    assert decision.action is Action.LAUNCH
    expected = {"session": "s1", "at": NOW.isoformat(), "head": now.head.sha, "rollup": now.head.rollup}
    assert handed(checkout) == {"PRS_OPEN #3": expected}


# -- where it is read


def test_s061_7_a_walk_reads_issue_updated_at_once_and_none_without_a_subject_past_retry(checkout: Git) -> None:
    seed(checkout, {"ISSUES VERIFY_DUE #842": hand(), "ISSUES VERIFY_DUE #900": hand()})
    source = Source({6: [VERIFY]}, issued={842: NOW, 900: NOW})
    tick(checkout, source)
    assert [r for r in source.reads if r.startswith("issues")] == ["issues #842 #900"]
    fresh = Source({6: [VERIFY]}, signature="next")
    (state_dir(checkout) / RECORD).unlink()
    tick(checkout, fresh, NOW + dt.timedelta(minutes=15))  # every hand within retry_hours now
    assert not any(r.startswith("issues") for r in fresh.reads)


@dataclass
class GraphQL:
    queries: list[str] = field(default_factory=list)

    def __call__(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        self.queries.append(query)
        assert dict(variables) == {"owner": "romamo", "name": "demo"}
        numbers = [int(n) for n in re.findall(r"i(\d+): issueOrPullRequest", query)]
        # #7 is a number GitHub no longer has
        nodes = {f"i{n}": None if n == 7 else {"updatedAt": "2026-10-01T10:00:00Z"} for n in numbers}
        return {"data": {"repository": nodes}}


def test_s061_7_issue_updated_at_is_one_graphql_query_per_100() -> None:
    graphql = GraphQL()
    found = issue_updates(REPO, range(1, 151), graphql)
    assert len(graphql.queries) == 2 and graphql.queries[0].count("issueOrPullRequest") == PAGE
    assert graphql.queries[1].count("issueOrPullRequest") == 50
    assert found[1] == dt.datetime(2026, 10, 1, 10, 0, tzinfo=dt.UTC) and 7 not in found
    assert issue_updates(REPO, [], graphql) == {} and len(graphql.queries) == 2
    assert "... on Issue { updatedAt }" in issue_query([842])


# -- the gate's side of the change check


def test_s061_8_an_expired_hand_walks_once_then_its_idle_mark_is_quiet(checkout: Git) -> None:
    seed(checkout, {"ISSUES VERIFY_DUE #842": hand()})
    row = Finding("ISSUES", REPO, "VERIFY_DUE #842", True, (), "triage")
    source = Source({6: [row]}, signature="same", issued={842: BEFORE - dt.timedelta(hours=1)})
    tick(checkout, source, NOW - dt.timedelta(hours=2), agents=cfg(sweep_hours=48))  # the cursor; #842 within retry
    source.reads.clear()
    first = tick(checkout, source, agents=cfg(sweep_hours=48))  # its retry_hours ran out: a change
    assert first.walk is not None and first.walk.change and "tier 6" in source.reads
    assert first.action is Action.UNCHANGED and handed(checkout)["ISSUES VERIFY_DUE #842"]["idle"] is True
    source.reads.clear()
    later = tick(checkout, source, NOW + dt.timedelta(minutes=15), agents=cfg(sweep_hours=48))
    assert later.action is Action.QUIET and later.reason.startswith("no change since")
    assert source.reads == ["changes"]


def test_s061_8_an_idle_subject_updated_on_github_is_handed_again(checkout: Git) -> None:
    seed(checkout, {"ISSUES VERIFY_DUE #842": hand(idle=True)})
    row = Finding("ISSUES", REPO, "VERIFY_DUE #842", True, (), "triage")
    source = Source({6: [row]}, updated=(842,), issued={842: NOW - dt.timedelta(minutes=30)})
    decision = tick(checkout, source)
    assert decision.action is Action.LAUNCH
    assert handed(checkout) == {"ISSUES VERIFY_DUE #842": {"session": "s1", "at": NOW.isoformat()}}


def test_s061_8_an_idle_hand_a_launch_above_it_didnt_meet_loses_its_mark_when_it_changed(checkout: Git) -> None:
    seed(checkout, {"ISSUES VERIFY_DUE #842": hand(idle=True), "ISSUES VERIFY_DUE #900": hand(idle=True)})
    source = Source({1: [INCIDENT], 6: [VERIFY]}, updated=(842,))
    assert tick(checkout, source).work == (INCIDENT,)
    found = handed(checkout)
    assert "idle" not in found["ISSUES VERIFY_DUE #842"]  # the next walk reads it again
    assert found["ISSUES VERIFY_DUE #900"]["idle"] is True


# -- dropping a hand


def test_s061_9_an_idle_hand_drops_when_a_full_walk_no_longer_finds_its_subject(checkout: Git) -> None:
    seed(checkout, {"ISSUES VERIFY_DUE #842": hand(idle=True), "ISSUES VERIFY_DUE #900": hand(idle=True)})
    row = Finding("ISSUES", REPO, "VERIFY_DUE #900", True, (), "triage")
    source = Source({6: [row]}, issued={900: BEFORE - dt.timedelta(hours=1)})
    assert tick(checkout, source).action is Action.UNCHANGED  # #842 closed, or left VERIFY_DUE
    assert set(handed(checkout)) == {"ISSUES VERIFY_DUE #900"}


def test_s061_9_an_idle_hand_drops_when_its_session_ended_dead(checkout: Git) -> None:
    row = Finding("ISSUES", REPO, "VERIFY_DUE #842", True, (), "triage")
    dead_launch(checkout, row, None)
    seed(checkout, {"ISSUES VERIFY_DUE #842": hand(session=str(ONE), idle=True)})
    claude = FakeClaude()
    # spec 089 (S-089-11): its idle mark goes with the death, and it is handed again after its backoff
    later = NOW + dt.timedelta(minutes=15, seconds=5)
    decision = tick(checkout, Source({6: [row]}, issued={842: BEFORE}), later, cfg(Mode.HEADLESS), claude)
    assert (decision.action, decision.work) == (Action.SESSION_DEAD, (row,)) and len(claude.started) == 1
    again = {"session": str(ONE), "at": later.isoformat(), "errors": 1}  # the run it carries on
    assert handed(checkout) == {"ISSUES VERIFY_DUE #842": again}


def test_s061_4_a_subject_whose_session_ended_dead_is_never_idle(checkout: Git) -> None:
    # review finding: after DEAD_STREAK deaths the dead session's hand stays for retry_hours (S-046-15);
    # past them, its subject, which the dead session never wrote on, is handed again, not held idle
    row = Finding("ISSUES", REPO, "VERIFY_DUE #842", True, (), "triage")
    dead_launch(checkout, row, Deaths(2, NOW - dt.timedelta(minutes=30)))
    seed(checkout, {"ISSUES VERIFY_DUE #842": hand(NOW, session=str(ONE))})
    claude = FakeClaude()
    later = NOW + dt.timedelta(hours=25)
    source = Source({6: [row]}, issued={842: NOW - dt.timedelta(hours=1)})
    decision = tick(checkout, source, later, cfg(Mode.HEADLESS, sweep_hours=48), claude)
    assert decision.work == (row,) and len(claude.started) == 1
    assert "idle" not in handed(checkout)["ISSUES VERIFY_DUE #842"]


def test_1447_a_question_answered_while_its_session_ran_is_handed_on_the_next_tick(checkout: Git) -> None:
    """#1447: #3 is handed at NOW; its session asks on it (needs-decision) and the maintainer
    answers before the session ends, so no walk ever sees #3 waiting. The first tick after the
    session ended drops the hand of the question's pull request and hands #3 again at once,
    instead of after retry_hours; the change check's labels tell, with no read more"""
    pulls = {3: Pull(Head(SHA, "SUCCESS"), NOW)}
    claude = FakeClaude()
    assert tick(checkout, Source({3: [PRS]}, pulls=pulls), claude=claude).work == (PRS,)
    moved = "b" * 40  # the session pushed, asked, and the answer came in, all while it ran
    answered = Pull(Head(moved, "SUCCESS"), NOW + dt.timedelta(minutes=20), asked=True)
    row = Finding("PRS_OPEN", REPO, "#3", False, ((3, moved),), "land")
    source = Source({3: [row]}, signature="answered", pulls={3: answered})
    decision = tick(checkout, source, NOW + dt.timedelta(minutes=35), claude=claude)
    assert (decision.action, decision.work) == (Action.LAUNCH, (row,))
    assert handed(checkout)["PRS_OPEN #3"]["session"] == "s2" and len(claude.launched) == 2


def test_1447_a_question_still_waiting_drops_its_hand_once_and_the_next_tick_is_quiet(checkout: Git) -> None:
    claude = FakeClaude()
    tick(checkout, Source({3: [PRS]}, pulls={3: Pull(Head(SHA, "SUCCESS"), NOW)}), claude=claude)
    waiting = Pull(Head(SHA, "SUCCESS"), NOW + dt.timedelta(minutes=10), asked=True)
    source = Source({4: [Finding("NEEDS_DECISION", REPO, "#3", False, (), "answer")]}, pulls={3: waiting})
    later = NOW + dt.timedelta(minutes=30)
    assert tick(checkout, source, later, claude=claude).action is Action.QUIET  # nothing to hand
    assert "PRS_OPEN #3" not in handed(checkout)
    source.reads.clear()
    again = tick(checkout, source, later + dt.timedelta(minutes=15), claude=claude)
    assert again.action is Action.QUIET and source.reads == ["changes"]  # no walk: the drop was a change once
    assert len(claude.launched) == 1


def test_1447_an_ended_session_that_wrote_nothing_on_a_labelled_pull_request_keeps_its_hand(checkout: Git) -> None:
    """An answered pull request, still labelled needs-decision, is handed to s1, whose session
    ends without writing on it (updatedAt before the hand): its hand stays, so the ticks after
    it ended launch no second session before retry_hours (D-87), instead of one per tick"""
    answered = Pull(Head(SHA, "SUCCESS"), NOW - dt.timedelta(hours=1), asked=True)
    claude = FakeClaude()
    source = Source({3: [PRS]}, pulls={3: answered})
    actions = [tick(checkout, source, NOW + dt.timedelta(minutes=m), claude=claude).action for m in (0, 15, 30, 45)]
    assert actions[0] is Action.LAUNCH and Action.LAUNCH not in actions[1:]
    assert len(claude.launched) == 1 and handed(checkout)["PRS_OPEN #3"]["session"] == "s1"


def test_1447_a_question_answered_and_unlabelled_while_its_session_ran_is_handed_on_the_next_tick(
    checkout: Git,
) -> None:
    """As above, with the label off by the answer's relay before the session ended, and nothing
    pushed: the head, the checks and the labels read as at the hand, and only the time the label
    came off tells. #3 is handed again once: the new hand is later than that time"""
    claude = FakeClaude()
    assert tick(checkout, Source({3: [PRS]}, pulls={3: Pull(Head(SHA, "SUCCESS"), NOW)}), claude=claude).work == (PRS,)
    off = NOW + dt.timedelta(minutes=15)
    answered = Pull(Head(SHA, "SUCCESS"), off, answered=off)
    source = Source({3: [PRS]}, signature="answered", pulls={3: answered})
    decision = tick(checkout, source, NOW + dt.timedelta(minutes=35), claude=claude)
    assert (decision.action, decision.work) == (Action.LAUNCH, (PRS,))
    assert handed(checkout)["PRS_OPEN #3"]["session"] == "s2"
    for minutes in (70, 85):
        assert tick(checkout, source, NOW + dt.timedelta(minutes=minutes), claude=claude).action is not Action.LAUNCH
    assert len(claude.launched) == 2


def test_1447_a_question_answered_before_the_hand_keeps_it(checkout: Git) -> None:
    """The label came off before #3 was handed, so the session took the answer up itself"""
    off = NOW - dt.timedelta(minutes=2)
    source = Source({3: [PRS]}, pulls={3: Pull(Head(SHA, "SUCCESS"), NOW, answered=off)})
    claude = FakeClaude()
    actions = [tick(checkout, source, NOW + dt.timedelta(minutes=m), claude=claude).action for m in (0, 15, 30)]
    assert actions[0] is Action.LAUNCH and Action.LAUNCH not in actions[1:]


def test_1447_the_change_check_reads_when_needs_decision_last_came_off() -> None:
    def off(name: str, at: str) -> dict[str, Any]:
        return {"createdAt": at, "label": {"name": name}}

    events = [
        off("needs-decision", "2026-10-27T08:00:00Z"),
        off("needs-decision", "2026-10-27T08:30:00Z"),
        off("other", "2026-10-27T08:45:00Z"),
    ]
    found = changed(graphql_answer(pulls=[pull(3), {**pull(4), "unlabelled": {"nodes": events}}]))
    at = dt.datetime(2026, 10, 27, 8, 30, tzinfo=dt.UTC)
    assert {n: p.answered for n, p in found.pulls.items()} == {3: None, 4: at}
    assert "unlabelled: timelineItems(itemTypes: [UNLABELED_EVENT]" in change_query(["pulls"])


def test_1447_the_change_check_reads_which_open_pull_requests_are_labelled_needs_decision() -> None:
    labelled = {**pull(4), "labels": {"nodes": [{"name": "needs-decision"}]}}
    found = changed(graphql_answer(pulls=[pull(3), labelled]))
    assert {n: p.asked for n, p in found.pulls.items()} == {3: False, 4: True}


def test_1447_only_the_ended_sessions_asked_pull_requests_lose_their_hands(checkout: Git) -> None:
    """D-87 as it was: a pull request the ended session didn't ask on, another session's
    asked one, and an issue subject keep their hands, so none is handed again"""
    within = NOW - dt.timedelta(hours=1)
    seed(
        checkout,
        {
            "PRS_OPEN #3": hand(within, "s1", Head(SHA, "SUCCESS")),
            "PRS_OPEN #4": hand(within, "s0", Head(SHA, "SUCCESS")),
            "ISSUES VERIFY_DUE #842": hand(within, "s1"),
        },
    )
    save_launch(state_dir(checkout) / RECORD, Launch("PRS_OPEN #3", "s1", within, item="PRS_OPEN #3"))
    rows = [Finding("PRS_OPEN", REPO, "#3 #4", False, ((3, SHA), (4, SHA)), "land")]
    pulls = {3: Pull(Head(SHA, "SUCCESS"), within), 4: Pull(Head(SHA, "SUCCESS"), within, asked=True)}
    source = Source({3: rows, 6: [Finding("ISSUES", REPO, "VERIFY_DUE #842", True, (), "triage")]}, pulls=pulls)
    decision = tick(checkout, source)
    assert decision.action is Action.UNCHANGED
    assert set(handed(checkout)) == {"PRS_OPEN #3", "PRS_OPEN #4", "ISSUES VERIFY_DUE #842"}


# -- a hand-off is read again


HANDOFF = Finding("ISSUES", REPO, "HANDOFF_DUE #4 #5", True, (), "triage")


@dataclass
class Again(Source):
    """A source whose tier 6 reads HANDOFF on the walk and again's rows on the read again"""

    again: list[Finding] = field(default_factory=list)

    def tier(self, number: int, changes: Changes) -> list[Finding]:
        read = super().tier(number, changes)
        return list(self.again) if number == 6 and self.reads.count("tier 6") > 1 else read


@pytest.mark.parametrize("dry_run", [False, True])
def test_s061_12_a_hand_off_is_read_again_and_started_for_what_is_still_due(checkout: Git, dry_run: bool) -> None:
    still = Finding("ISSUES", REPO, "HANDOFF_DUE #5", True, (), "triage")
    source = Again({6: [HANDOFF]}, again=[still, Finding("ISSUES", REPO, "NEW #4", True, (), "triage")])
    claude = FakeClaude()
    decision = tick(checkout, source, claude=claude, dry_run=dry_run)
    assert source.reads.count("tier 6") == 2
    assert (decision.action, decision.work, decision.subjects) == (Action.LAUNCH, (still,), (5,))
    if dry_run:
        assert not claude.launched and not (state_dir(checkout) / HANDED).exists()
        return
    _, text = claude.launched[0]
    assert f"- ISSUES HANDOFF_DUE {REPO}: #5 (tier 6)" in text and "#4" not in text
    assert set(handed(checkout)) == {"ISSUES HANDOFF_DUE #5"}


def test_s061_13_a_hand_off_no_longer_due_starts_nothing_and_writes_no_cursor(checkout: Git) -> None:
    source = Again({6: [HANDOFF]}, again=[])
    claude = FakeClaude()
    decision = tick(checkout, source, claude=claude)
    reason = "HANDOFF_DUE #4 #5 read again: no longer due; the next tick walks again"
    assert (decision.action, decision.reason, decision.work) == (Action.QUIET, reason, ())
    assert not claude.launched
    state = state_dir(checkout)
    assert not (state / CURSOR).exists() and not (state / HANDED).exists() and not (state / RECORD).exists()
    record = json.loads((state / TICK).read_text())
    assert (record["action"], record["reason"]) == ("QUIET", reason)
