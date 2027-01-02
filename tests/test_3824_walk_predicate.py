"""Issue 3824, step 3: `Predicate`, whether a build row may start (the questions limit, the stack bases, the claim
clause and the room under wip), and `read_tier`, the one read of a tier's rows"""

import datetime as dt

from shipmill.domain.gate.change_check import Changes, Marker
from shipmill.domain.gate.claim import Claim, ClaimNumber, Holder, Until
from shipmill.domain.gate.gate_records import Hand, Handed, WaitedItem
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.item_identity import subject_key
from shipmill.domain.gate.start import Held, OpenPull, Room, clauses
from shipmill.domain.gate.start_record import Hold, Start
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.walked import Picked
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.clause import Clause, HoldState, Kind
from shipmill.domain.reference import ItemRef
from shipmill.reconcile.walk import Predicate, TierRows, read_tier
from shipmill.reconcile.walk_state import WalkState

NOW = dt.datetime(2027, 1, 1, 12, tzinfo=dt.UTC)
RETRY = dt.timedelta(hours=4)
REPO = "acme/app"
NEEDS_PR = WatchRow("ISSUES", REPO, "NEEDS_PR #7 #8", True, (), "triage")
BASE = Hold(Kind.BLOCKER, f"{REPO}#10", HoldState.OPEN, pr=12)  # #10 in progress through its open pull request #12
BLOCKED = WatchRow("ISSUES_OPEN", REPO, "BLOCKED #7", False, start=((7, Start("UNBLOCKED", (BASE,))),))
CLAIM = Claim(ClaimNumber(7), Holder("someone"), Until(NOW + dt.timedelta(minutes=30)))


class Met:
    """The held subjects a predicate records in the walk's trace"""

    def __init__(self) -> None:
        self.found: list[tuple[int, WatchRow, int, tuple[Clause, ...]]] = []

    def __call__(self, n: int, row: WatchRow, tier: int, held: tuple[Held, ...]) -> None:
        self.found.append((n, row, tier, clauses(held)))


def state(**keys: object) -> WalkState:
    return WalkState(NOW, RETRY, **keys)  # type: ignore[arg-type]


def test_a_free_build_row_starts_whole_and_holds_nothing() -> None:
    met = Met()
    found = Predicate(state(), met=met)
    assert found.starts(NEEDS_PR) == NEEDS_PR
    assert found.state.held == {} and met.found == []
    assert found.wip_held() is None


def test_a_build_row_naming_no_issue_never_starts() -> None:
    assert Predicate(state()).starts(WatchRow("ISSUES", REPO, "NEEDS_PR", True, (), "triage")) is None


def test_the_questions_limit_reached_holds_every_build_subject_and_names_it_held_back() -> None:
    met = Met()
    found = Predicate(state(questions=1, asked=(3,)), met=met)
    assert found.starts(NEEDS_PR) is None
    assert {n: clauses(h) for n, h in found.state.held.items()} == {7: (Clause.QUESTIONS,), 8: (Clause.QUESTIONS,)}
    assert found.state.back == {7, 8}
    assert met.found == [(7, NEEDS_PR, 6, (Clause.QUESTIONS,)), (8, NEEDS_PR, 6, (Clause.QUESTIONS,))]
    assert found.state.met == {subject_key(NEEDS_PR, 7), subject_key(NEEDS_PR, 8)}


def test_a_held_subject_s_idle_hand_due_after_idle_days_drops_and_any_other_keeps_its_mark() -> None:
    due = Hand(GateSession("s1"), NOW - dt.timedelta(days=3), idle=True)
    handed = Handed({subject_key(NEEDS_PR, 7): due})
    found = Predicate(state(questions=1, asked=(3,), idle_days=2), handed=handed)
    assert found.starts(NEEDS_PR) is None
    assert found.state.freed == {subject_key(NEEDS_PR, 7)}
    assert found.state.met == {subject_key(NEEDS_PR, 8)}


def test_a_blocked_candidate_on_a_base_in_stack_on_is_a_build_row() -> None:
    found = Predicate(state(), (OpenPull(12, "feat/10-base", False, False),))
    [stack] = found.stacks(BLOCKED)
    assert (stack.kind, stack.detail, stack.start) == ("ISSUES UNBLOCKED", "UNBLOCKED #7 stack on #12", BLOCKED.start)
    assert found.starts(stack) == stack


def test_a_blocked_candidate_whose_base_is_not_in_stack_on_is_held_by_its_blocker() -> None:
    met = Met()
    for pulls in ((), (OpenPull(12, "a..b", False, False),), (OpenPull(12, "feat/10-base", True, False),)):
        found = Predicate(state(), pulls, met=met)  # no base read, an unsafe branch, a fork: none is a stack base
        assert found.stacks(BLOCKED) == []
        tier = TierRows((BLOCKED,), (BLOCKED,), ())
        assert found.rows(tier, 6) == []
        assert {n: clauses(h) for n, h in found.state.held.items()} == {7: (Clause.BLOCKER,)}
    assert met.found == [(7, BLOCKED, 6, (Clause.BLOCKER,))] * 3


def test_a_stack_whose_base_waits_on_an_answer_is_held_by_stack() -> None:
    found = Predicate(state(), (OpenPull(12, "feat/10-base", False, True),))
    assert found.rows(TierRows((BLOCKED,), (BLOCKED,), ()), 6) == []
    assert {n: clauses(h) for n, h in found.state.held.items()} == {7: (Clause.STACK,)}


def test_no_room_under_wip_holds_every_build_subject_and_names_the_room() -> None:
    found = Predicate(state(wip=1, flying=(11,)))
    assert found.starts(NEEDS_PR) is None
    assert {n: clauses(h) for n, h in found.state.held.items()} == {7: (Clause.WIP,), 8: (Clause.WIP,)}
    assert found.wip_held() == Room(1, (11,), 0)


def test_the_room_left_under_wip_takes_the_first_subjects_and_holds_the_rest() -> None:
    found = Predicate(state(wip=2, flying=(11,)))
    assert found.under_wip(NEEDS_PR, [7, 8]) == [7]
    assert {n: clauses(h) for n, h in found.state.held.items()} == {8: (Clause.WIP,)}
    found.state.pick(Picked(NEEDS_PR, 6), (7,))
    assert found.wip_held() is None  # a build row is handed


def test_the_wip_cut_leaves_other_rows_and_a_walk_without_wip_alone() -> None:
    other = WatchRow("ISSUES", REPO, "NEW #7 #8", True, (), "triage")
    assert Predicate(state(wip=1, flying=(11,))).under_wip(other, [7, 8]) == [7, 8]
    assert Predicate(state()).under_wip(NEEDS_PR, [7, 8]) == [7, 8]


def test_a_build_subject_s_claim_holds_it_by_the_claim_clause_and_any_other_s_claim_is_returned() -> None:
    reads: list[int] = []

    def claimed() -> dict[int, Claim]:
        reads.append(1)
        return {7: CLAIM}

    found = Predicate(state(claimed=claimed))
    assert found.claim_of(NEEDS_PR, 7) == CLAIM and found.claim_of(NEEDS_PR, 8) is None
    assert {n: clauses(h) for n, h in found.state.held.items()} == {7: (Clause.CLAIM,)}
    assert reads == [1]
    landing = Predicate(state(claimed=claimed))
    assert landing.claim_of(WatchRow("PRS_OPEN", REPO, "#7", False), 7) == CLAIM and landing.state.held == {}


# -- read_tier


class Tiers:
    """A source whose tiers are given rows, counting each tier's read"""

    def __init__(self, tiers: dict[int, list[WatchRow]]) -> None:
        self.tiers = tiers
        self.reads: list[int] = []

    def changes(self, since: dt.datetime | None) -> Changes:
        return Changes("rows", forced=True)

    def issues(self, numbers: object) -> dict[int, dt.datetime]:
        return {}

    def waited(self, numbers: object) -> dict[int, Marker]:
        return {}

    def waited_items(self, items: object) -> dict[ItemRef, WaitedItem]:
        return {}

    def tier(self, number: int, changes: Changes) -> list[WatchRow]:
        self.reads.append(number)
        return list(self.tiers.get(number, []))

    def sweep(self, changes: Changes) -> list[WatchRow]:
        return []


INCIDENT = WatchRow("INCIDENT_OPEN", "#9", "staging is down", True, (), "resolve #9")
STALLED = WatchRow("BOT_STALLED", "release.yml", "no run since Monday", True, (), "rerun")
UPGRADE = WatchRow("UPGRADE_PENDING", REPO, "0.480.0", True, (), "upgrade")
PLANS = WatchRow("PLANS", REPO, "PLAN_DUE G-1", True, (), "intake")
PLAN_OPEN = WatchRow("PLAN_OPEN", REPO, "#30", False)
DECIDED = WatchRow("ISSUES", REPO, "DECIDED #4", True, (), "triage")


def swept(*rows: WatchRow) -> Swept:
    return Swept(NOW, rows, None)


def test_a_tier_a_walk_reads_from_github_is_read_once_with_the_sweep_s_rows_of_it() -> None:
    source = Tiers({2: [WatchRow("BOT_FAILED", "release.yml", "failure", True, (), "rerun")]})
    found = read_tier(2, source, Changes("rows"), swept(STALLED, UPGRADE))
    assert source.reads == [2]
    assert found.found == (*source.tiers[2], STALLED) and found.mine == found.found
    assert found.own == tuple(source.tiers[2])


def test_a_tier_the_sweep_alone_gives_is_never_read_from_github() -> None:
    source = Tiers({5: [INCIDENT]})
    found = read_tier(5, source, Changes("rows"), swept(STALLED, UPGRADE))
    assert source.reads == [] and found == TierRows((), (UPGRADE,), (UPGRADE,))


def test_a_tier_s_read_takes_an_earlier_tier_s_kind_and_the_sweep_s_rows_only_in_their_own_tier() -> None:
    source = Tiers({6: [NEEDS_PR, DECIDED, INCIDENT]})
    found = read_tier(6, source, Changes("rows"), swept(STALLED))
    assert found.own == (NEEDS_PR, DECIDED, INCIDENT) and found.mine == (NEEDS_PR, DECIDED, INCIDENT)
    later = read_tier(1, Tiers({1: []}), Changes("rows"), swept(STALLED))
    assert later == TierRows((), (), ())  # tier 2's swept BOT_STALLED is no row of tier 1


def test_tier_7_names_the_plans_waiting_on_the_maintainer_as_rows_and_no_item() -> None:
    found = read_tier(7, Tiers({}), Changes("rows"), swept(PLANS, PLAN_OPEN))
    assert found.found == (PLANS, PLAN_OPEN) and found.mine == (PLANS,)
    assert read_tier(6, Tiers({}), Changes("rows"), swept(PLAN_OPEN)).found == ()
