"""#4028 (S-009-62 to S-009-65, S-011-14): whether the gate is stuck or waits is one rule over the action its last tick
recorded. A wait for a retry is a notice with its items and its time, the same whatever line that tick wrote, and the
next work and the last landed say their times"""

import datetime as dt
import re
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.commands import factory
from shipmill.commands.status import Config
from shipmill.domain.gate.change_check import Pull as ChangedPull
from shipmill.domain.gate.credential_pause import CAUSES, CredentialPause, holding
from shipmill.domain.gate.decision import walk_decided
from shipmill.domain.gate.gate_records import (
    TICK_ACTIONS,
    Action,
    End,
    Failing,
    Hand,
    Handed,
    Head,
    InFlight,
    Landed,
    TickRecord,
    WalkRun,
)
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.hand_items import items_now
from shipmill.domain.gate.host_pause import HOST_CAUSES, refused_until
from shipmill.domain.gate.item_identity import hand_subject, item_key
from shipmill.domain.gate.preflight_pause import ENDED, Preflight, PreflightPause
from shipmill.domain.gate.status_report import Problem, ProblemKind, Report, StatusVerdict, TakenBy, Work, WorkKind
from shipmill.domain.gate.status_schema import schema
from shipmill.domain.gate.taken_again import Again, AgainOn, KeptItems, hands_again
from shipmill.domain.gate.tick_place import PAUSED, PLACES, TickPlace, pause_cause, place_of
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.walked import Walked
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.gate.watch_waits import idle_rows, retry_rows
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import Rollup
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import NEEDS_DECISION, Labels
from shipmill.domain.items.listing import Blocker, Listed, Listing
from shipmill.domain.items.listing import Source as ListSource
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.reference import ItemRef
from shipmill.ops.host_checks import GateState, gate_check, with_again
from shipmill.ops.status_report import Facts, Issue, Row, report
from shipmill.policy.gate_job import Gate
from shipmill.reconcile.walk import WalkInput, walk
from shipmill.store.gate_job import with_tick
from shipmill.store.gate_records import HANDED, TICK, save_handed, save_tick
from shipmill.store.kept_report import save_report
from tests.status_said import lines, notices, problems, valid
from tests.test_3843_status_from_kept import GATED, REPORT_READ, gate_here, issue, no_live
from tests.test_gate_walk import Source, cfg
from tests.test_s169_status import NOW as HOST_NOW
from tests.test_s169_status import REPO as HOST_REPO
from tests.test_s169_status import checkout, shipmill
from tests.test_status_picture import NOW, OPEN_PULL, REPO, facts, gate, job


def timed(at: dt.datetime) -> Again:
    return Again(AgainOn.TIME, at, held=at)


HOUR = dt.timedelta(hours=1)
DAY = 24 * HOUR
FIRST, SECOND = NOW + 14 * HOUR, NOW + 20 * HOUR
RETRIES = {"ISSUES UNBLOCKED #3430": timed(FIRST), "ISSUES NEEDS_PR #4014": timed(SECOND)}
OPEN = (Issue(3430, "UNBLOCKED"), Issue(4014, "NEEDS_PR"))
SPENT = "ISSUES acme/web (tier 6) was handed to session fef1; retried after 2026-10-08T02:00"


def hand(at: dt.datetime, **changed: object) -> Hand:
    return replace(Hand(GateSession("s0"), at, ended=End.OK), **changed)  # type: ignore[arg-type]


def hand_of(**changed: object) -> Hand:
    return hand(NOW, **changed)


ASKED = Labels.of(["needs-decision"])
LINE = Blocker(REPO, 9, False, None, ListSource.LINE)
CLOSED = Blocker(REPO, 9, True, NOW + HOUR)


def ref(number: int) -> ItemRef:
    return ItemRef(REPO, number)


def after(action: str, reason: str = "why", *, failing: bool = False, **changed: object) -> Gate:
    """A gate whose last tick recorded action, as tick.json and the log both have it"""
    record = TickRecord(NOW, action, reason, "the fix" if failing else None, Failing(NOW, 1) if failing else None)
    line = f"shipmill: {reason}" if action == "ERROR" else f"{action}: {reason}"
    found = gate(job=job(last=line, failed=action == "ERROR", last_exit="2" if failing else "0"), tick=record)
    return replace(found, **changed)  # type: ignore[arg-type]


def waiting(action: str, reason: str, **changed: object) -> Facts:
    return facts(gate=after(action, reason, again=RETRIES), issues=OPEN, **changed)


# -- the table (S-009-62) ----------------------------------------------------------------------


def test_s009_62_every_action_a_tick_records_has_its_place() -> None:
    assert PLACES.keys() | {Action.PAUSED.value} == TICK_ACTIONS
    assert Action.PAUSED.value not in PLACES  # its cause says


def test_s009_62_every_cause_of_a_pause_has_its_place() -> None:
    assert PAUSED.keys() == {c.value for c in (*CAUSES, *HOST_CAUSES, *Preflight)}


def test_s009_62_each_pause_writes_its_cause_first() -> None:
    for cause in CAUSES:
        pause = CredentialPause(cause, "s0", NOW)
        said = holding(pause, "login", None, None, None, HOUR, NOW)
        assert said is not None and pause_cause(said) == cause.value
    for preflight in Preflight:
        key = "login" if preflight in (Preflight.CLAUDE, Preflight.REFUSED) else "host"
        session = "s0" if preflight in ENDED else None
        written = PreflightPause(preflight, key, NOW, REPO, "down", "fix it", session=session)
        assert pause_cause(written.reason()) == preflight.value
    assert pause_cause(refused_until("GitHub refused a call", NOW)) == End.GITHUB_LIMIT.value
    assert pause_cause("hooks_failed: uv isn't on PATH") is None


@pytest.mark.parametrize(
    ("found", "verdict", "state"),
    [
        (after("ERROR", failing=True), StatusVerdict.STUCK, GateState.FAILING),
        (after("STALLED"), StatusVerdict.STUCK, GateState.STALLED),
        (after("SESSION_DEAD"), StatusVerdict.STUCK, GateState.FAILING),  # none started after it
        (after("HOOKS_FAILED", failing=True), StatusVerdict.STUCK, GateState.FAILING),  # a failed tick, whichever
        (gate(job=job(last_run=NOW - 5 * HOUR)), StatusVerdict.STUCK, GateState.STALLED),  # it should run and doesn't
        (gate(job=job(last="error: x", failed=True)), StatusVerdict.STUCK, GateState.FAILING),  # no tick recorded it
        (after("CLAUDE_AUTH", failing=True), StatusVerdict.WAITS_ON_YOU, GateState.FAILING),
        (after("GITHUB_AUTH", failing=True), StatusVerdict.WAITS_ON_YOU, GateState.FAILING),
        (after("PLUGIN_MISSING", failing=True), StatusVerdict.WAITS_ON_YOU, GateState.FAILING),
        (after("WAITING"), StatusVerdict.WAITS_ON_YOU, GateState.FAILING),
        *(
            (after("PAUSED", f"{cause}: x"), StatusVerdict.WAITS_ON_YOU, GateState.FAILING)
            for cause, place in PAUSED.items()
            if place is TickPlace.YOURS
        ),
        (after("PAUSED", "limit: x"), StatusVerdict.IDLE, GateState.ON),
        (after("PAUSED", "github_limit: x"), StatusVerdict.IDLE, GateState.ON),
        (after("PAUSED", "a cause no release knew: x"), StatusVerdict.IDLE, GateState.ON),
        (after("UNCHANGED"), StatusVerdict.IDLE, GateState.ON),
        *((after(a), StatusVerdict.IDLE, GateState.ON) for a in ("QUIET", "HELD", "PYPI_WAIT")),
        *((after(a), StatusVerdict.WORKING, GateState.ON) for a in ("RUNNING", "LAUNCH")),  # its session runs
    ],
)
def test_s009_62_status_and_factory_give_a_tick_the_same_answer(
    found: Gate, verdict: StatusVerdict, state: GateState
) -> None:
    check = gate_check(found, REPO, NOW, "shipmill")
    assert (report(facts(gate=found)).verdict, check.state) == (verdict, state)
    assert check.ok is (verdict in (StatusVerdict.IDLE, StatusVerdict.WORKING))
    # the log's line alone, as after a tick that left no record, reads the same, save a failing run's count
    if found.tick is not None and found.tick.failing is None:
        bare = gate_check(replace(found, tick=None), REPO, NOW, "shipmill")
        assert (bare.state, bare.ok) == (check.state, check.ok)


@pytest.mark.parametrize(
    "reason",
    [
        "same findings as session s0; retried after 2026-10-08T09:00",
        "same findings as session s0, which wrote nothing on it; it waits for a change",
        "claimed by another holder until 2026-10-07T13:00",
        "x; every handed item waits on the maintainer: #3 waits on acme/web#40",
        "a wording no release has written yet: STUCK, failed, dead",
    ],
)
def test_s009_62_a_spent_walk_waits_whatever_its_words(reason: str) -> None:
    check = gate_check(after("UNCHANGED", reason), REPO, NOW, "shipmill")
    assert (check.ok, check.state, check.fixes) == (True, GateState.ON, ())
    assert reason not in check.value and place_of("UNCHANGED", reason) is TickPlace.WAITS


# -- the wait (S-009-63) -----------------------------------------------------------------------


def test_s009_63_the_waiting_items_and_their_time_are_fields_and_one_sentence() -> None:
    found = report(waiting("UNCHANGED", SPENT))
    assert found.verdict is StatusVerdict.READY and found.machinery.ok
    assert found.machinery.notices == (
        Problem(
            ProblemKind.RETRIED_ITEM,
            "the gate handed out work that is still open and waits before it takes it again:"
            " #3430 after 2026-10-08 02:00Z; #4014 after 2026-10-08 08:00Z",
            refs=(ref(3430), ref(4014)),
            retry_at=FIRST,
        ),
    )
    check = gate_check(after("UNCHANGED", SPENT, again=RETRIES), REPO, NOW, "shipmill")
    assert check.value.startswith(
        "waiting: all it found was handed out; taken again: #3430 after 2026-10-08 02:00Z; #4014 after 2026-10-08 08"
    )


def test_s009_63_the_same_items_give_the_same_answer_whatever_line_the_tick_wrote() -> None:
    """The issue's Check: the two ticks of 2027-01-01, 20:02 UNCHANGED and 20:07 QUIET"""
    spent, quiet = (report(waiting(a, r)) for a, r in (("UNCHANGED", SPENT), ("QUIET", "nothing needs an agent")))
    assert spent == quiet and spent.verdict is quiet.verdict


def test_s009_63_a_spent_walk_with_no_item_to_name_still_says_it_waits() -> None:
    assert notices(report(facts(gate=after("UNCHANGED", SPENT)))) == [
        "the gate is waiting: all it found was handed out"
    ]
    idle = Row("GATE_IDLE", "ISSUES NEW #7", "idle since", False)
    assert len(notices(report(facts(idle, gate=after("UNCHANGED", SPENT))))) == 1  # its own row says it


def test_s009_63_an_item_in_backoff_is_named_once_with_its_time() -> None:
    row = Row("GATE_RETRY", "ISSUES UNBLOCKED #3430", "after 2026-10-08 02:00 UTC: 1 error ends in a row", False)
    found = report(facts(row, gate=after("UNCHANGED", SPENT, again=RETRIES), issues=OPEN)).machinery.notices
    assert [(n.kind, n.refs, n.retry_at) for n in found] == [
        (ProblemKind.RETRIED_ITEM, (ref(4014),), SECOND),
        (ProblemKind.RETRIED_ITEM, (ref(3430),), FIRST),
    ]


def test_s009_63_a_problem_beside_the_wait_still_decides() -> None:
    stale = after("UNCHANGED", SPENT, again=RETRIES)
    found = report(facts(gate=replace(stale, job=replace(job(last=f"UNCHANGED: {SPENT}"), last_run=NOW - 5 * HOUR))))
    assert found.verdict is StatusVerdict.STUCK and "the gate last ran 5 h ago" in problems(found)[0]


# -- the next work (S-009-64) ------------------------------------------------------------------


def test_s009_64_each_item_the_gate_wont_take_yet_says_when_it_can() -> None:
    found = waiting("QUIET", "nothing")
    assert {w.ref: (w.taken_by, w.retry_at) for w in report(found).next.items} == {
        ref(3430): (TakenBy.GATE, FIRST),
        ref(4014): (TakenBy.GATE, SECOND),
    }
    text = "\n".join(lines(found))
    assert "issues/3430 (the gate takes it again after 2026-10-08 02:00Z)" in text
    assert "issues/4014 (the gate takes it again after 2026-10-08 08:00Z)" in text


@pytest.mark.parametrize(
    ("changed", "again"),
    [
        ({"issues": [Issue(3430, "NEEDS_PR")]}, RETRIES),  # its state changed since, so the walk takes it anew
        ({}, {"ISSUES UNBLOCKED #3430": Again(AgainOn.NOW)}),
        ({}, {}),  # never handed out, or never read
    ],
)
def test_s009_64_an_item_the_gate_can_take_now_has_no_time(changed: dict[str, object], again: dict[str, Again]) -> None:
    found = facts(gate=gate(again=again), **({"issues": OPEN[:1]} | changed))
    (work,) = report(found).next.items
    assert (work.taken_by, work.retry_at) == (TakenBy.GATE, None)


def test_s009_64_a_pull_request_handed_whole_or_by_its_number_has_its_time() -> None:
    due = made("LAND_DUE", "#8", "queued", "land it", named=(8,))
    for row, key in ((due, item_key(due)), (made("PRS_OPEN", REPO, "#8", "land it", named=(8,)), "PRS_OPEN #8")):
        (work,) = report(facts(row, pulls=[OPEN_PULL], gate=gate(again={key: timed(FIRST)}))).next.items
        assert (work.ref, work.retry_at) == (ref(8), FIRST)
    both = facts(
        due,
        made("PRS_OPEN", REPO, "#8", "land it", named=(8,)),
        pulls=[OPEN_PULL],
        gate=gate(again={"PRS_OPEN #8": timed(FIRST)}),
    )
    assert [w.retry_at for w in report(both).next.items] == [None]  # the queue's row hands it now


def test_s009_64_only_what_the_gate_takes_has_a_time() -> None:
    off = facts(gate=gate(job=job(loaded=False), again=RETRIES), issues=OPEN)
    assert [(w.taken_by, w.retry_at) for w in report(off).next.items] == [(TakenBy.NOBODY, None)] * 2
    build = Work(ref(1), "t", WorkKind.BUILD, TakenBy.GATE)
    for taken, on, at, when, match in (
        (TakenBy.SESSION, AgainOn.TIME, NOW, "w", "time goes with gate"),
        (TakenBy.GATE, AgainOn.CHANGE, NOW, "w", "change goes with nobody"),
        (TakenBy.GATE, AgainOn.TIME, None, "w", "at a time has it"),
        (TakenBy.GATE, AgainOn.NOW, NOW, "w", "waits to take again has a time"),
        (TakenBy.GATE, AgainOn.UNKNOWN, None, None, "in words"),
        (TakenBy.GATE, AgainOn.MAINTAINER, None, "w", "never waits for a person"),
    ):
        with pytest.raises(ValueError, match=match):
            replace(build, taken_by=taken, retry_on=on, retry_at=at, retry_when=when)


# -- what this host keeps, and the command (S-009-65) --------------------------------------------


def test_s009_64_the_gates_hands_are_read_from_its_own_record(tmp_path: Path) -> None:
    assert with_tick(gate(), tmp_path).hands == {}
    hands = {"ISSUES NEW #1": hand(NOW)}
    save_handed(tmp_path / HANDED, Handed(hands))
    assert with_tick(gate(), tmp_path).hands == hands


def broken(tmp_path: Path, **changed: object) -> Gate:
    (tmp_path / HANDED).write_text("[]", encoding="utf-8")
    found = with_tick(gate(), tmp_path)
    assert found.hands is None and found.hands_error is not None
    return replace(found, **changed)  # type: ignore[arg-type]


def test_s009_62_a_broken_record_of_the_hands_fails_a_loaded_job_and_keeps_the_ticks_own_cause(tmp_path: Path) -> None:
    fine = gate_check(broken(tmp_path), REPO, NOW, "shipmill")
    assert (fine.ok, fine.state) == (False, GateState.FAILING) and "handed.json" in fine.value
    off = gate_check(broken(tmp_path, job=job(loaded=False)), REPO, NOW, "shipmill")
    assert (off.ok, off.state, off.stuck) == (True, GateState.OFF, ())  # #2592: the maintainer's choice
    dead = after("SESSION_DEAD", "the last 3 ended dead; fix: claude logs s1")
    both = gate_check(broken(tmp_path, job=dead.job, tick=dead.tick), REPO, NOW, "shipmill")
    assert both.value.startswith("sessions end dead; ERROR: ") and both.fixes[0] == "claude logs s1"


def test_s009_62_the_ticks_own_cause_comes_before_its_exit() -> None:
    """S-048-13: a stalled session's tick that exited other than 0 is stalled, as gate-walk.md says"""
    stalled = after("STALLED", "session s1 wrote nothing for 40 min; fix: claude stop s1")
    check = gate_check(replace(stalled, job=replace(job(last=f"STALLED: {SPENT}"), last_exit="1")), REPO, NOW, "x")
    own = gate_check(replace(stalled, job=replace(stalled.job or job(), last_exit="1")), REPO, NOW, "x")
    assert own.state is GateState.STALLED and own.fixes[0] == "claude stop s1" and "failed: exit 1" in own.value
    assert check.state is GateState.FAILING  # the log went on: the record is no longer its last tick


# -- the one rule of when an item is taken again, which the walk hands by (S-009-63) ---------------

KEY = "ISSUES NEW #5"
RETRY = DAY


def listed(number: int = 5, updated: dt.datetime = NOW - 2 * DAY, **changed: object) -> Listed:
    return replace(Listed(number, Kind.ISSUE, "t", updated, Labels()), **changed)  # type: ignore[arg-type]


def said(
    given: Hand, item: Listed | None, now: dt.datetime = NOW + HOUR, days: int = 3, key: str = KEY
) -> Again | None:
    """What a reader says of a hand at now, by the list read then"""
    kept = KeptItems(Listing({} if item is None else {item.number: item}), now)
    return hands_again({key: given}, kept, now, RETRY, days).get(key)


def walked(given: Hand, updated: dt.datetime, now: dt.datetime, days: int) -> Walked:
    source = Source({6: [made("ISSUES", REPO, "NEW #5", "triage it")]}, issued={5: updated})
    swept = Swept(now, (), None)
    return walk(WalkInput(source, source.changes(None), swept, Handed({KEY: given}), now, RETRY, True, idle_days=days))


@pytest.mark.parametrize("days", [0, 3])
@pytest.mark.parametrize("updated", [NOW - 2 * DAY, NOW + dt.timedelta(minutes=9)], ids=["unchanged", "changed"])
@pytest.mark.parametrize(
    "given",
    [
        Hand(GateSession("s0"), NOW, ended=End.OK),
        Hand(GateSession("s0"), NOW, ended=End.OK, idle=True),
        Hand(GateSession("s0"), NOW, ended=End.OK, wake=True),
        Hand(GateSession("s0"), NOW, ended=End.ERROR, errors=1, until=NOW + 2 * HOUR),
    ],
    ids=["ok", "idle", "wake", "error"],
)
def test_s009_63_the_walk_does_what_the_reader_said(given: Hand, updated: dt.datetime, days: int) -> None:
    """The answer for a time is the walk's: nothing just before it, the item at it; and for no time, never"""
    again = said(given, listed(updated=updated), days=days)
    assert again is not None
    if again.at is None:
        assert again.on is AgainOn.CHANGE
        for later in (RETRY, 3 * DAY, 90 * DAY):
            found = walked(given, updated, NOW + later, days)
            assert found.item is None and found.hand is not None and found.hand.idle
    else:
        assert walked(given, updated, again.at - dt.timedelta(minutes=1), days).item is None
        assert walked(given, updated, again.at, days).item is not None


@pytest.mark.parametrize(
    ("given", "item", "now", "on", "at"),
    [
        (hand_of(), listed(), NOW + HOUR, AgainOn.TIME, NOW + 3 * DAY),  # F-2: not its retry time
        (hand_of(), listed(updated=NOW + HOUR), NOW + 2 * HOUR, AgainOn.TIME, NOW + DAY),
        (hand_of(), listed(updated=NOW + HOUR), NOW + 2 * DAY, AgainOn.NOW, None),
        (hand_of(), listed(updated=NOW + HOUR, labels=ASKED), NOW + 2 * HOUR, AgainOn.TIME, NOW + DAY),  # no label says
        (hand_of(), listed(), NOW, AgainOn.UNKNOWN, None),  # the list is no newer than the hand
        (hand_of(idle=True), listed(), NOW, AgainOn.TIME, NOW + 3 * DAY),  # a walk found it unchanged
        (hand_of(idle=True, waits=ItemRef(REPO, 9)), listed(), NOW + HOUR, AgainOn.CHANGE, None),
        (hand_of(), listed(blockers=(LINE,)), NOW + HOUR, AgainOn.UNKNOWN, None),  # its marker wasn't read
        (hand_of(), listed(blockers=(CLOSED,)), NOW + 2 * HOUR, AgainOn.NOW, None),  # spec 168
    ],
)
def test_s009_63_when_an_item_is_taken_again(
    given: Hand, item: Listed, now: dt.datetime, on: AgainOn, at: dt.datetime | None
) -> None:
    again = said(given, item, now)
    assert again is not None and (again.on, again.at) == (on, at)


def test_s009_63_a_pull_request_reads_by_its_head_and_its_conflict() -> None:
    given = hand_of(head=Head("a" * 40, "SUCCESS"))
    pull = listed(kind=Kind.PULL, head="a" * 40, rollup=Rollup.SUCCESS)
    key = "PRS_OPEN #5"
    found = [
        said(given, one, NOW + 2 * HOUR, key=key)
        for one in (
            pull,
            replace(pull, conflicts=True),  # D-168: never idle
            replace(pull, head="b" * 40),  # pushed, its checks finished
            replace(pull, labels=Labels.of(["role:maintainer"])),  # its row says whose it is, never a label
        )
    ]
    idle = Again(AgainOn.TIME, NOW + 3 * DAY, held=NOW + DAY)
    assert found == [idle, timed(NOW + DAY), Again(AgainOn.NOW), idle]


def test_s009_63_a_closed_item_has_no_say() -> None:
    assert said(hand_of(), None) is None
    assert hands_again({KEY: hand_of()}, KeptItems(), NOW, RETRY, 3) == {KEY: Again(AgainOn.UNKNOWN, held=NOW + DAY)}
    assert hands_again({"0123456789abcdef": hand_of()}, KeptItems(), NOW, RETRY, 3) == {
        "0123456789abcdef": timed(NOW + DAY)
    }


def test_s009_63_an_update_after_the_hand_is_a_change_though_the_list_is_older() -> None:
    old, hands = Listing({5: listed()}), {KEY: hand_of()}
    for updated, again in ((NOW + HOUR, timed(NOW + DAY)), (NOW - DAY, Again(AgainOn.UNKNOWN, held=NOW + DAY))):
        kept = KeptItems(old, NOW - HOUR, {5: updated})
        assert hands_again(hands, kept, NOW + 2 * HOUR, RETRY, 3) == {KEY: again}


@pytest.mark.parametrize(
    ("again", "line"),
    [
        (Again(AgainOn.CHANGE), "#5 once it changes"),
        (Again(AgainOn.CHANGE, waits=ItemRef("acme/web", 40)), "#5 once it or acme/web#40 changes"),
        (Again(AgainOn.MAINTAINER), "#5 once the maintainer answers or acts"),
        (Again(AgainOn.UNKNOWN), "#5 on the next walk if it changed since, else at a time not known here"),
        (
            Again(AgainOn.UNKNOWN, held=FIRST),
            "#5 after 2026-10-08 02:00Z if it changed since, else at a time not known here",
        ),
        (Again(AgainOn.NOW), "#5 on the next walk"),
        (timed(FIRST), "#5 after 2026-10-08 02:00Z"),
        (Again(AgainOn.TIME, FIRST, idle=True), "#5 after 2026-10-08 02:00Z, or once it changes"),
        (
            Again(AgainOn.TIME, SECOND, held=FIRST),
            "#5 after 2026-10-08 08:00Z, or once it changes and 2026-10-08 02:00Z is past",
        ),
        (Again(AgainOn.CHANGE, held=FIRST), "#5 once it changes, but not before 2026-10-08 02:00Z"),
    ],
)
def test_s009_63_the_gate_line_says_what_each_item_waits_for(again: Again, line: str) -> None:
    check = gate_check(after("UNCHANGED", SPENT, again={KEY: again}), REPO, NOW, "shipmill")
    assert check.value.startswith(f"waiting: all it found was handed out; taken again: {line}, launchd")


def test_s009_63_the_time_is_never_a_closed_items() -> None:
    """F-1: the gate line named the first time of every hand, a closed item's too"""
    hands = {"ISSUES NEW #4": hand_of(ended=End.ERROR, errors=1, until=NOW + 2 * HOUR), KEY: hand_of(wake=True)}
    found = with_again(
        after("UNCHANGED", SPENT, hands=hands), KeptItems(Listing({5: listed()}), NOW + HOUR), NOW + HOUR
    )
    assert found.again == {KEY: Again(AgainOn.CHANGE, held=NOW + DAY)}


@pytest.mark.parametrize(
    ("again", "taken", "why", "kind"),
    [
        (Again(AgainOn.CHANGE), TakenBy.NOBODY, "again once it changes", ProblemKind.SET_ASIDE_ITEM),
        (Again(AgainOn.CHANGE, held=FIRST), TakenBy.NOBODY, "not before 2026-10-08 02:00", ProblemKind.SET_ASIDE_ITEM),
        (Again(AgainOn.CHANGE, waits=ref(9)), TakenBy.NOBODY, f"or {REPO}#9 changes", ProblemKind.SET_ASIDE_ITEM),
        (Again(AgainOn.UNKNOWN), TakenBy.GATE, None, ProblemKind.RETRIED_ITEM),
    ],
)
def test_s009_64_an_item_taken_again_at_no_known_time_says_so(
    again: Again, taken: TakenBy, why: str | None, kind: ProblemKind
) -> None:
    found = facts(gate=after("UNCHANGED", SPENT, again={KEY: again}), issues=[Issue(5, "NEW")])
    done = report(found)
    (work,), (notice,) = done.next.items, done.machinery.notices
    assert (work.taken_by, work.retry_on, work.retry_at) == (taken, again.on, again.held)
    assert work.why is None if why is None else why in (work.why or "")
    assert (notice.kind, notice.refs, notice.retry_at) == (kind, (ref(5),), None)
    assert again.said in "\n".join(lines(found)) and again.said in notice.what


# -- whose step an item is, which its row says and never a label (the grid, S-009-63) -------------

REPLIED = made("PRS_OPEN", REPO, "#8", "land it", named=(8,))  # asked, its reply in, or the maintainer's by label alone
NEW_ROW = made("ISSUES", REPO, "NEW #8", "triage it")
DECIDED = made("ISSUES", REPO, "DECIDED #8", "take the answer")
ROWS = {  # a row, its tier, the item's labels, and its state or None for a pull request
    "replied": (REPLIED, 3, ASKED, None),
    "unassigned": (REPLIED, 3, Labels.of(["role:maintainer"]), None),
    "decided": (DECIDED, 4, ASKED, "DECIDED"),
    "new": (NEW_ROW, 6, Labels(), "NEW"),
}
HANDS = {
    "ok": hand_of(head=None),
    "running": hand_of(ended=None),
    "idle": hand_of(idle=True),
    "waits": hand_of(idle=True, waits=ref(9)),
    "wake": hand_of(wake=True),
    "error": hand_of(ended=End.ERROR, errors=1, until=NOW + 2 * HOUR),
}
MOMENTS = [NOW + HOUR, NOW + 3 * HOUR, NOW + DAY, NOW + 3 * DAY, NOW + 9 * DAY]


@pytest.mark.parametrize("days", [0, 3, 7])
@pytest.mark.parametrize("moved", [False, True], ids=["unchanged", "changed"])
@pytest.mark.parametrize("given", HANDS.values(), ids=HANDS)
@pytest.mark.parametrize("case", ROWS.values(), ids=ROWS)
def test_s009_63_no_reader_says_an_item_waits_that_the_walk_hands_out(
    case: tuple[WatchRow, int, Labels, str | None], given: Hand, moved: bool, days: int
) -> None:
    """`next` and the gate line against what the real walk does at that moment, each way"""
    row, tier, labels, state = case
    updated = NOW + dt.timedelta(minutes=30) if moved else NOW - 2 * DAY
    head = Head("a" * 40, "SUCCESS")
    had = given if state is not None else replace(given, head=head)
    key = f"{row.kind} #8"
    for now in MOMENTS:
        pulls = {} if state is not None else {8: ChangedPull(head, updated, asked=NEEDS_DECISION in labels)}
        marks = {8: ref(9)} if had.waits is not None else {}
        source = Source({tier: [row]}, issued={8: updated}, pulls=pulls, named=marks)
        found = walk(
            WalkInput(
                source, source.changes(None), Swept(now, (), None), Handed({key: had}), now, RETRY, True, idle_days=days
            )
        )
        kind = Kind.PULL if state is None else Kind.ISSUE
        item = listed(8, updated, kind=kind, labels=labels)
        item = item if state is not None else replace(item, head=head.sha, rollup=Rollup.SUCCESS)
        triaged = [] if state is None else [triage_row(8, state, "agent")]
        placed = items_now([row], triaged, {8: True} if state is None else {}, lambda: ["roman"])
        agents = replace(gate().agents or cfg(), idle_days=days)
        read = with_again(gate(agents=agents, hands={key: had}), KeptItems(Listing({8: item}), now), now, placed)
        open_ = {"pulls": [OPEN_PULL]} if state is None else {"issues": [Issue(8, state)]}
        (work,) = report(facts(row, gate=read, now=now, **open_)).next.items
        waits = work.retry_on is not AgainOn.NOW
        assert waits is (found.item is None), (now, work, read.again)
        assert (work.taken_by is TakenBy.NOBODY) is (work.retry_on is AgainOn.CHANGE)
        assert not waits or work.retry_at is None or work.retry_at > now


# a time `taken_again` says, or one a watch row says in its own words (S-092-14), by its minute
SAID_TIME = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d)(?:Z| UTC)")


@pytest.mark.parametrize("days", [0, 3, 7])
@pytest.mark.parametrize("given", HANDS.values(), ids=HANDS)
def test_4032_the_log_the_quiet_line_and_the_idle_row_give_the_time_next_gives(given: Hand, days: int) -> None:
    """#4032's Check: for the same hand, at each moment, the gate's log line, the QUIET line's `handed:` and the
    GATE_IDLE row give the time `next` gives, each reading nothing of the pull request since the hand, as `next`
    does with no list read after it"""
    head = Head("a" * 40, "SUCCESS")
    had, key, updated = replace(given, head=head), "PRS_OPEN #8", NOW - 2 * DAY
    hands = {key: had}
    agents = replace(gate().agents or cfg(), idle_days=days)
    for now in MOMENTS:
        placed = items_now([REPLIED], [], {8: True}, lambda: ["roman"])
        read = with_again(gate(agents=agents, hands=hands), KeptItems(), now, placed)
        (work,) = report(facts(REPLIED, gate=read, now=now, pulls=[OPEN_PULL])).next.items
        times = set(SAID_TIME.findall(work.retry_when or ""))
        # the log: the line of a walk that hands nothing, the hand it names held or marked idle by it
        marks = {8: ref(9)} if had.waits is not None else {}
        source = Source({3: [REPLIED]}, issued={8: updated}, pulls={8: ChangedPull(head, updated)}, named=marks)
        swept = Swept(now, (), None)
        found = walk(WalkInput(source, source.changes(None), swept, Handed(hands), now, RETRY, True, idle_days=days))
        if found.item is None:
            assert found.hand is not None
            line = walk_decided(found, WalkRun(True, found.tiers, False), (), RETRY, True).reason
            said = "it waits for a change" if found.hand.idle else f"retried {work.retry_when}"
            assert said in line and set(SAID_TIME.findall(line)) <= times, (now, line, work)
        # the QUIET line
        flight = InFlight((), (), (8,), None, result=None).holding(Handed(hands), frozenset(), now, RETRY, days)
        until = next((h.until for h in flight.handed if h.until is not None), None)
        timed_ = work.retry_on in (AgainOn.TIME, AgainOn.UNKNOWN) and work.retry_at is not None
        assert until == (work.retry_at if timed_ else None), (now, flight.handed, work)
        # the GATE_IDLE row, after its `idle since <time> (<age> ago): `
        for row in idle_rows(hands, now, days, {}, RETRY):
            assert set(SAID_TIME.findall(row.detail.partition("): ")[2])) <= times, (now, row.detail, work)
            assert ("on the next walk" in row.detail) is (work.retry_on is AgainOn.NOW), (now, row.detail, work)


def triage_row(number: int, state: str, holder: str, **changed: object) -> TriageRow:
    return replace(TriageRow(number, state, "t", "", 6, 1, holder, None), **changed)  # type: ignore[arg-type]


PARKED = made("PRS_PARKED", REPO, "WITH_PERSON #8 @rita", people=((8, ("@rita",)),))
TO_MERGE = made("PRS_PARKED", REPO, "TO_MERGE #8", to_merge=(8,))
QUESTION = made("NEEDS_DECISION", REPO, "#8", "answer", named=(8,))
ON_RITA = Again(AgainOn.PERSON, who="@rita")


def test_s009_63_an_items_row_says_whose_step_it_is() -> None:
    again = {KEY: timed(FIRST), "PRS_OPEN #8": timed(FIRST), "0123456789abcdef": timed(FIRST)}
    yours = Again(AgainOn.MAINTAINER)
    for rows, issues, labelled, mine, found in (
        ([], [], False, "roman", {}),  # nobody placed #5; #8 is open and no agent's row names it
        ([QUESTION], [], False, "roman", {"PRS_OPEN #8": yours}),
        ([TO_MERGE], [], False, "roman", {"PRS_OPEN #8": yours}),
        ([PARKED], [], True, "Rita", {"PRS_OPEN #8": yours}),
        ([PARKED], [], True, "roman", {"PRS_OPEN #8": ON_RITA}),  # labelled human, and another's
        ([PARKED], [], False, "rita", {"PRS_OPEN #8": ON_RITA}),  # another role's
        ([REPLIED], [], True, "roman", {"PRS_OPEN #8": timed(FIRST)}),  # the walk takes it by its row
        ([], [triage_row(5, "NEEDS_DECISION", "maintainer")], False, "roman", {KEY: yours}),
        ([], [triage_row(5, "NEEDS_PR", "agent")], False, "roman", {KEY: None}),  # its state changed: taken anew
    ):
        kept = items_now(rows, issues, {8: labelled}, lambda mine=mine: [mine]).again(again)  # type: ignore[misc]
        want = {KEY: timed(FIRST), "0123456789abcdef": timed(FIRST), **found}
        assert kept == {k: a for k, a in want.items() if a is not None}, (rows, issues)
    assert ON_RITA.said == "once @rita answers or acts"
    with pytest.raises(ValueError, match="a name goes with"):
        Again(AgainOn.PERSON)


@pytest.mark.parametrize("login", ["", "rita"])
def test_s009_63_factory_asks_github_for_no_maintainer(login: str) -> None:
    """The config or the gate's own name says; else the parked pull request's login stands for itself"""
    found = factory.maintainers_of(Config(None, None), factory.Host(maintainer=login))
    assert [str(m).removeprefix("@") for m in found] == ([login] if login else [])


def test_s009_63_an_idle_item_has_one_wording_in_next_and_its_notice() -> None:
    """F-4: with idle_days its notice said "until it changes" while `next` named the time"""
    row = Row("GATE_IDLE", KEY, "idle since 2026-10-07 12:00 UTC: waits for a change", False)
    for again in (Again(AgainOn.TIME, FIRST, idle=True), Again(AgainOn.CHANGE, idle=True)):
        found = report(facts(row, gate=gate(again={KEY: again}), issues=[Issue(5, "NEW")]))
        (work,), (notice,) = found.next.items, found.machinery.notices
        assert work.retry_when == again.said and notice.what.endswith(f": #5, and the gate takes it again {again.said}")
        assert notice.retry_at == again.at


# -- one item, one waiter and one time over the whole answer (S-009-63) -----------------------------

DRAFT = made("AGENT_DRAFT", REPO, "#8", "finish it", named=(8,))
DUE = made("LAND_DUE", "#8", "queued", "land it")
VETO = made("VETOED", REPO, "#8", "take the veto", named=(8,))
PLACED: dict[str, tuple[list[WatchRow], str | None, bool]] = {  # its rows, its state (None: a pull request), walked
    "replied": ([REPLIED], None, True),
    "draft": ([DRAFT], None, True),
    "due": ([DUE], None, True),
    "due and open": ([DUE, REPLIED], None, True),
    "vetoed": ([VETO], None, True),
    "another's": ([PARKED], None, False),
    "to merge": ([TO_MERGE], None, False),
    "asked": ([QUESTION], None, False),
    "new": ([NEW_ROW], "NEW", True),
    "decided": ([DECIDED], "DECIDED", True),
    "blocked": ([], "BLOCKED", False),
    "issue asked": ([], "NEEDS_DECISION", False),
}
TIERS = {"PRS_OPEN": 3, "AGENT_DRAFT": 3, "LAND_DUE": 3, "VETOED": 4}


def keys_held(rows: list[WatchRow], state: str | None) -> tuple[str, ...]:
    """Every key the item may have a hand under: of its rows now, and of the row it had before"""
    now = [item_key(r) if r.state == "LAND_DUE" else f"{r.kind} #8" for r in rows]
    return tuple(dict.fromkeys((*now, "PRS_OPEN #8" if state is None else "ISSUES NEW #8", "VETOED #8")))


WAITER = re.compile(r"once (@\w+|the maintainer) answers or acts")
SAID_AT = SAID_TIME  # #4032: a GATE_RETRY row's own words say its time ` UTC`, as `taken_again` says it `Z`


def one_story(found: Report) -> None:
    """Each item stands in one place, and a notice that names it gives its waiter and its times alone"""
    yours = {w.ref: "the maintainer" for w in found.waits_on_you.items if w.ref is not None}
    theirs = {w.ref: w.waits_for for w in found.waits_on_others.items}
    work = {w.ref: w for w in found.next.items if w.ref is not None}
    assert len({*yours, *theirs, *work}) == len(yours) + len(theirs) + len(work)
    for said in (*found.machinery.problems, *found.machinery.notices):
        (about,) = said.refs or (ref(8),)  # a grid's answer is about one item
        waiter = yours.get(about, theirs.get(about))
        assert all(who == waiter for who in WAITER.findall(said.what)), (said, waiter)
        mine = work.get(about)
        times = [] if mine is None else SAID_AT.findall(mine.retry_when or "")
        assert set(SAID_AT.findall(said.what)) <= set(times), (said, mine)
        assert said.retry_at is None or (mine is not None and said.retry_at == mine.retry_at), (said, mine)
        assert "takes it again" not in said.what or mine is None or mine.retry_when is not None


@pytest.mark.parametrize("days", [0, 3])
@pytest.mark.parametrize("moved", [False, True], ids=["unchanged", "changed"])
@pytest.mark.parametrize("given", HANDS.values(), ids=HANDS)
@pytest.mark.parametrize("case", PLACED.values(), ids=PLACED)
def test_s009_63_no_item_has_two_waiters_or_two_times(
    case: tuple[list[WatchRow], str | None, bool], given: Hand, moved: bool, days: int
) -> None:
    rows, state, walked_ = case
    updated = NOW + dt.timedelta(minutes=30) if moved else NOW - 2 * DAY
    head = Head("a" * 40, "SUCCESS")
    had = given if state is not None else replace(given, head=head)
    held = keys_held(rows, state)
    holder = {"BLOCKED": "nobody", "NEEDS_DECISION": "maintainer"}.get(state or "", "agent")
    triaged = [] if state is None else [triage_row(8, state, holder)]
    item = listed(8, updated, kind=Kind.PULL if state is None else Kind.ISSUE)
    item = item if state is not None else replace(item, head=head.sha, rollup=Rollup.SUCCESS)
    pull = replace(OPEN_PULL, maintainer=True)
    open_ = {"pulls": [pull]} if state is None else {"issues": [Issue(8, state, holder=Holder(holder))]}
    agents = replace(gate().agents or cfg(), idle_days=days)
    if had.idle:
        held = tuple(k for k in held if hand_subject(k) is not None)  # a whole item is never idle
    for keys in (*((k,) for k in held), held):  # a hand under each key alone, then all of them
        hands = {k: replace(had, at=had.at - n * HOUR) for n, k in enumerate(keys)}
        for now in MOMENTS:
            placed = items_now(rows, triaged, {8: True} if state is None else {}, lambda: ["roman"])
            spent = after("UNCHANGED", SPENT, agents=agents, hands=hands)
            read = with_again(spent, KeptItems(Listing({8: item}), now), now, placed)
            waits = [*idle_rows(hands, now, days, {}), *retry_rows(hands, {}, now)]
            found = report(facts(*rows, *waits, gate=replace(read, tick=None), now=now, **open_))
            one_story(found)
            one_story(report(facts(*rows, gate=read, now=now, **open_)))
            if not walked_:
                assert not found.next.items
                continue
            tiers: dict[int, list[WatchRow]] = {}
            for r in rows:
                tiers.setdefault(TIERS.get(r.state, 4 if state == "DECIDED" else 6), []).append(r)
            pulls = {} if state is not None else {8: ChangedPull(head, updated)}
            marks = {8: ref(9)} if had.waits is not None else {}
            source = Source(tiers, issued={8: updated}, pulls=pulls, named=marks)
            swept = Swept(now, (), None)
            handed = walk(
                WalkInput(source, source.changes(None), swept, Handed(hands), now, RETRY, True, idle_days=days)
            )
            (work,) = found.next.items
            assert (work.retry_on in (None, AgainOn.NOW)) is (handed.item is not None), (now, hands, work)


def test_s009_64_the_schema_says_who_takes_each_wait() -> None:
    on = schema()["$defs"]["work"]["properties"]["retry_on"]  # type: ignore[index,call-overload]
    assert on["enum"] == ["now", "time", "change", "unknown", None]  # type: ignore[index,call-overload]
    assert "so taken_by is nobody" in on["description"]  # type: ignore[index,call-overload,operator]


def test_s009_63_the_help_of_only_names_what_the_gate_check_reads(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        factory.run(["--help"])
    assert "handed.json" in capsys.readouterr().out


def waiting_host(tmp_path: Path, record: TickRecord) -> Path:
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    save_tick(state / TICK, record)
    held = hand(HOST_NOW - HOUR, ended=End.ERROR, errors=1, until=HOST_NOW + 23 * HOUR)
    save_handed(state / HANDED, Handed({"ISSUES NEW #4": held}))
    save_report(state, replace(REPORT_READ, rows=(), issues=(issue(4, "NEW"),), pulls=()))
    return root


def test_s009_65_the_answer_has_each_time_in_json_and_in_text(tmp_path: Path) -> None:
    ticked = HOST_NOW - dt.timedelta(minutes=5)
    flight = InFlight(landed=Landed(2, HOST_NOW - 3 * HOUR))
    root = waiting_host(tmp_path, TickRecord(ticked, "QUIET", "nothing", None, None, in_flight=flight))
    given, _ = no_live(tmp_path)
    answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    valid(answer)
    again = (HOST_NOW + 23 * HOUR).isoformat()
    assert [(w["ref"], w["retry_at"]) for w in answer["next"]["items"]] == [(f"{HOST_REPO}#4", again)]
    (notice,) = [n for n in answer["machinery"]["notices"] if n["kind"] == "retried_item"]
    assert (notice["refs"], notice["retry_at"]) == ([f"{HOST_REPO}#4"], again)
    assert answer["last_landed"]["recorded_at"] == ticked.isoformat()
    text = shipmill(given, "--repo", str(root), "status", "--text").out
    assert f", as recorded {ticked:%Y-%m-%d %H:%M}Z" in text
    part = shipmill(given, "--repo", str(root), "status", "--section", "machinery", "--json").answer
    assert part["machinery"] == answer["machinery"]


def test_s009_65_a_record_of_an_older_release_reads_as_not_known(tmp_path: Path) -> None:
    """A journal line with no time, and no hands: no time is made up"""
    root = waiting_host(tmp_path, TickRecord(HOST_NOW, "UNCHANGED", SPENT, None, None))
    state = root / ".git" / "shipmill"
    (state / HANDED).unlink()
    flight = '{"ci": [], "landing": [], "failing": [], "landed": {"number": 2, "at": "2026-10-01T00:00:00+00:00"}'
    (state / "ticks.jsonl").write_text(f'{{"in_flight": {flight}, "result": null}}}}\n', encoding="utf-8")
    given, _ = no_live(tmp_path)
    answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    valid(answer)
    assert (answer["last_landed"]["ref"], answer["last_landed"]["recorded_at"]) == (f"{HOST_REPO}#2", None)
    assert [w["retry_at"] for w in answer["next"]["items"]] == [None]
