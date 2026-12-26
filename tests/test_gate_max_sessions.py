"""Spec 116 (#2212): [agents] max_sessions as a count. At the cap a tick decides RUNNING naming
each live session and makes no change check; under it the tick walks on until it holds as many
untaken items as there is room, never hands a live session's work, and launches one session per
item, one subject each above 1. The process table and GitHub's claim refs are injected, and the
fake source of test_gate_walk logs the change check and every tier read"""

import datetime as dt
import uuid
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill import history as journal
from shipmill.agents import AgentsConfig, Mode
from shipmill.autonomy import Hold
from shipmill.domain.gate.claim import Claim, ClaimNumber
from shipmill.domain.gate.credential import Token
from shipmill.domain.gate.gate_records import Action, Hand, Handed
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.item_identity import item_key
from shipmill.domain.gate.launch import Claimed, Launch, Launches
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.errors import ReleaseError
from shipmill.host.git import Git
from shipmill.host.git import state_dir as state_of
from shipmill.host.sandbox import Sandbox
from shipmill.store.gate_records import HANDED, load_handed, save_handed
from shipmill.store.launches import RECORD, load_launches, save_launches

from .claims_hub import FakeHub, take
from .old_tick import Decision
from .test_gate import NO_PRUNE, FakeClaude, bg, host
from .test_gate_headless import STARTED
from .test_gate_live_launches import MINUTE, NEWEST, OTHER, holder, launch, running, until
from .test_gate_precheck import Forge, prechecker
from .test_gate_walk import DECIDED, INCIDENT, LAND_DUE, NEEDS_PR, NOW, PRS, REPO, Source, cfg
from .test_sandbox_launch import checkout
from .tick_cases import gate

# the fixture, imported for the tests below: a clone with a commit, since each launch above
# max_sessions 1 adds a worktree at it (S-116-10)
__all__ = ["checkout"]

FIRST = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
SECOND = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
THIRD = uuid.UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
NEW_TWO = Finding("ISSUES", REPO, "NEW #5 #6", True, (), "triage")
NEW_ONE = Finding("ISSUES", REPO, "NEW #5", True, (), "triage")
NEW_SIX = Finding("ISSUES", REPO, "NEW #6", True, (), "triage")


def headless(max_sessions: int) -> AgentsConfig:
    return cfg(Mode.HEADLESS, max_sessions=max_sessions)


def ids(*sessions: uuid.UUID) -> Callable[[], uuid.UUID]:
    """new_session for a tick that starts these sessions, in order"""
    found: Iterator[uuid.UUID] = iter(sessions)
    return lambda: next(found)


@dataclass
class Seen(FakeClaude):
    """FakeClaude that records, as each headless session starts, the hands handed.json holds and
    the claims GitHub's refs hold for it, so a test can tell what came before its start"""

    state: Path | None = None
    hub: FakeHub | None = None
    before: list[tuple[set[str], set[str]]] = field(default_factory=list)

    def start(
        self,
        workspace: Path,
        name: str,
        text: str,
        session: uuid.UUID,
        log: Path,
        env: Mapping[str, str] | None = None,
        token: Token | None = None,
        *,
        maintainer: str,
        sandbox: Sandbox | None = None,
    ) -> int:
        assert self.state is not None
        hands = load_handed(self.state / HANDED).hands
        mine = {k for k, h in hands.items() if h.session == str(session)}
        refs = set() if self.hub is None else {r for r in self.hub.refs if self._held(r, session)}
        self.before.append((mine, refs))
        return FakeClaude.start(
            self, workspace, name, text, session, log, env, token, maintainer=maintainer, sandbox=sandbox
        )

    def _held(self, ref: str, session: uuid.UUID) -> bool:
        assert self.hub is not None
        claim = Claim.parse(self.hub.commits[self.hub.refs[ref]].message)
        return claim is not None and claim.holder == holder(session)


def tick(
    git: Git,
    source: Source,
    agents: AgentsConfig,
    *,
    started: Callable[[int], str | None],
    claude: FakeClaude | None = None,
    new_session: Callable[[], uuid.UUID] | None = None,
    now: dt.datetime = NOW,
    hub: FakeHub | None = None,
    **flags: Any,
) -> tuple[Decision, str | None]:
    """One tick; its sessions, unless given, FIRST, SECOND, and THIRD in order"""
    decision, launched, _, _ = gate(
        git,
        REPO,
        lambda: agents,
        claude or FakeClaude(),
        lambda _: source,
        now,
        Hold,
        NO_PRUNE,
        login=host,
        started=started,
        new_session=ids(FIRST, SECOND, THIRD) if new_session is None else new_session,
        claims=None if hub is None else (lambda: hub),
        **flags,
    )
    return decision, launched


def two_live(git: Git, root: Path) -> None:
    """gate.json as a gate at max_sessions above 1 wrote it: NEWEST on NEW #842, OTHER on NEW #900"""
    save_launches(
        state_of(git) / RECORD,
        Launches(launch(NEWEST, "NEW #842", worktree=root), (launch(OTHER, "NEW #900", worktree=root),)),
    )


def one_live(git: Git, root: Path, *, claims: Claimed | None = None) -> None:
    """gate.json as a gate at max_sessions above 1 wrote it, with NEWEST its one live launch"""
    save_launches(state_of(git) / RECORD, Launches(launch(NEWEST, "NEW #842", claims=claims, worktree=root), ()))


def hands(git: Git) -> Mapping[str, Hand]:
    return load_handed(state_of(git) / HANDED).hands


# -- S-116-6: at the cap RUNNING, naming each; under it the change check and the walk


def test_s116_6_at_the_cap_a_tick_decides_running_naming_each_live_session_and_makes_no_change_check(
    checkout: Git,
) -> None:
    two_live(checkout, checkout.root.absolute())
    source, claude = Source({6: [NEEDS_PR]}), FakeClaude()

    decision, launched = tick(checkout, source, headless(2), started=running(NEWEST, OTHER), claude=claude)

    assert (decision.action, launched) == (Action.RUNNING, None)
    assert decision.reason == (
        "2 of 2 sessions running: session 11111111 on NEW #842, running 20 min;"
        " session 22222222 on NEW #900, running 20 min"
    )
    assert decision.running is not None and decision.running.session == str(NEWEST)
    assert source.reads == [] and not claude.started  # no change check, no tier, no session


def test_s116_6_a_session_the_gate_didnt_launch_counts_toward_the_cap(checkout: Git) -> None:
    one_live(checkout, checkout.root.absolute())
    source = Source({6: [NEEDS_PR]})
    claude = FakeClaude([bg("x", "busy", "working")])

    decision, launched = tick(checkout, source, headless(2), started=running(NEWEST), claude=claude)

    assert (decision.action, launched) == (Action.RUNNING, None)
    assert decision.reason == (
        "2 of 2 sessions running: session 11111111 on NEW #842, running 20 min; session x, not started by the gate"
    )
    assert source.reads == [] and not claude.started


def test_s116_6_under_the_cap_the_tick_goes_on_to_the_change_check_and_the_walk(checkout: Git) -> None:
    one_live(checkout, checkout.root.absolute())
    source, claude = Source({6: [NEEDS_PR]}), FakeClaude()

    decision, launched = tick(checkout, source, headless(2), started=running(NEWEST), claude=claude)

    assert (decision.action, launched) == (Action.LAUNCH, str(FIRST))
    assert source.reads[0] == "changes" and "tier 6" in source.reads
    assert decision.reason.endswith("; 1 of 2 sessions running: session 11111111 on NEW #842, running 20 min")
    found = load_launches(state_of(checkout) / RECORD)
    assert found is not None and found.newest.session == str(FIRST)
    assert [o.session for o in found.others] == [str(NEWEST)]  # the live one stays live beside it


def test_s116_6_the_pre_check_runs_the_change_check_under_the_cap_and_none_at_it(checkout: Git) -> None:
    source, forge = Source({6: [NEEDS_PR]}), Forge()
    claude = FakeClaude()
    sessions = ids(FIRST, SECOND, THIRD)
    alive = lambda pid: STARTED  # noqa: E731  every session the gate starts runs on
    flags: dict[str, Any] = {"precheck": prechecker(forge)}

    first, _ = tick(checkout, source, headless(2), started=alive, claude=claude, new_session=sessions, **flags)
    assert first.action is Action.LAUNCH and len(claude.started) == 1  # 1 of 2: the one item
    source.tiers[6] = [NEW_ONE, NEEDS_PR]
    source.updated = (5,)  # the change check reads #5 as new since the cursor
    forge.updated(NOW + 10 * MINUTE, 5)
    source.reads.clear()

    second, _ = tick(
        checkout,
        source,
        headless(2),
        started=alive,
        claude=claude,
        new_session=sessions,
        now=NOW + 15 * MINUTE,
        **flags,
    )
    assert second.action is Action.LAUNCH and source.reads[0] == "changes"  # under the cap: the change check
    assert len(claude.started) == 2 and second.work == (NEW_ONE,)  # #7 is the live session's
    forge.updated(NOW + 18 * MINUTE)
    source.reads.clear()

    third, _ = tick(
        checkout,
        source,
        headless(2),
        started=alive,
        claude=claude,
        new_session=sessions,
        now=NOW + 20 * MINUTE,  # before stall_minutes: neither session's log is written here
        **flags,
    )
    assert third.action is Action.RUNNING and third.reason.startswith("2 of 2 sessions running: ")
    assert source.reads == [] and len(claude.started) == 2  # at the cap: no change check


# -- S-116-7: a live session's work is taken, in every tier, whatever retry_hours says


def test_s116_7_a_live_sessions_subject_and_item_are_never_handed_again_whatever_retry_hours_says(
    checkout: Git,
) -> None:
    root = checkout.root.absolute()
    newest = launch(NEWEST, "NEW #842", worktree=root)
    other = Launch(item_key(INCIDENT), str(OTHER), NOW - 20 * MINUTE, launch(OTHER, "x").process, worktree=root)
    save_launches(state_of(checkout) / RECORD, Launches(newest, (other,)))
    past = NOW - dt.timedelta(hours=30)  # past retry_hours (24)
    save_handed(state_of(checkout) / HANDED, Handed({"ISSUES NEEDS_PR #7": Hand(GateSession(str(NEWEST)), past)}))
    # #7 in tier 4 too, as another kind; the incident, OTHER's by its fingerprint, in tier 1
    decided = Finding("ISSUES", REPO, "DECIDED #7", True, (), "triage")
    source, claude = Source({1: [INCIDENT], 4: [decided], 6: [NEEDS_PR]}), FakeClaude()

    decision, launched = tick(checkout, source, headless(3), started=running(NEWEST, OTHER), claude=claude)

    assert (decision.action, launched) == (Action.UNCHANGED, None) and not claude.started
    first = f"every item was handed; the first, {INCIDENT.brief()} (tier 1), went to session {OTHER};"
    assert decision.reason.startswith(first)
    assert {"tier 1", "tier 4", "tier 6"} <= set(source.reads)
    assert hands(checkout)["ISSUES NEEDS_PR #7"] == Hand(
        GateSession(str(NEWEST)), past
    )  # kept past retry_hours while it lives


def test_s116_7_a_claim_held_by_a_live_session_of_the_gates_own_reads_as_handed(checkout: Git) -> None:
    hub = FakeHub()
    take(hub, Claim(ClaimNumber(7), holder(NEWEST), until(30)))
    one_live(checkout, checkout.root.absolute(), claims=Claimed(holder(NEWEST), (7,), until(30).value))
    source, claude = Source({6: [NEEDS_PR]}), FakeClaude()

    decision, launched = tick(checkout, source, headless(2), started=running(NEWEST), claude=claude, hub=hub)

    assert (decision.action, launched) == (Action.UNCHANGED, None) and not claude.started
    assert f"went to session {NEWEST}" in decision.reason and "claimed by" not in decision.reason
    assert Claim.parse(hub.commits[hub.refs["refs/shipmill/claims/7"]].message) == Claim(
        ClaimNumber(7), holder(NEWEST), until(30)
    )  # the live session's claim: not released


def test_s116_7_the_live_sessions_hand_records_no_end_while_it_runs(checkout: Git) -> None:
    one_live(checkout, checkout.root.absolute())
    save_handed(
        state_of(checkout) / HANDED, Handed({"ISSUES NEW #842": Hand(GateSession(str(NEWEST)), NOW - 20 * MINUTE)})
    )

    tick(checkout, Source({6: [NEEDS_PR]}), headless(2), started=running(NEWEST))

    assert hands(checkout)["ISSUES NEW #842"] == Hand(
        GateSession(str(NEWEST)), NOW - 20 * MINUTE
    )  # no end: its log has none yet


# #3383: LAND_DUE names its pull request by its subject, `#5`, and is held as a PRS_OPEN row's is
PRS_FIVE = Finding("PRS_OPEN", REPO, "#5", True, (), "land")


@pytest.mark.parametrize("by", ["hand", "claim"])
def test_s116_7_the_queues_head_a_live_session_holds_is_never_handed_as_land_due(checkout: Git, by: str) -> None:
    claims = Claimed(holder(NEWEST), (5,), until(30).value) if by == "claim" else None
    one_live(checkout, checkout.root.absolute(), claims=claims)
    if by == "hand":
        save_handed(
            state_of(checkout) / HANDED, Handed({"PRS_OPEN #5": Hand(GateSession(str(NEWEST)), NOW - 20 * MINUTE)})
        )
    claude = FakeClaude()

    decision, launched = tick(checkout, Source({3: [LAND_DUE]}), headless(2), started=running(NEWEST), claude=claude)

    assert (decision.action, launched) == (Action.UNCHANGED, None) and not claude.started
    first = f"every item was handed; the first, {LAND_DUE.brief()} (tier 3), went to session {NEWEST};"
    assert decision.reason.startswith(first)


def test_s116_7_the_pull_request_a_live_land_due_session_lands_is_never_handed_as_prs_open(checkout: Git) -> None:
    hub, claude = FakeHub(), FakeClaude()

    def alive(pid: int) -> str:
        return STARTED

    _, launched = tick(checkout, Source({3: [LAND_DUE]}), headless(2), started=alive, claude=claude, hub=hub)
    assert launched == str(FIRST)

    source = Source({3: [PRS_FIVE]}, signature="its queued label came off")
    decision, again = tick(
        checkout,
        source,
        headless(2),
        started=alive,
        claude=claude,
        hub=hub,
        now=NOW + 5 * MINUTE,
        new_session=ids(SECOND),
    )

    assert (decision.action, again) == (Action.UNCHANGED, None) and len(claude.started) == 1
    assert f"went to session {FIRST}" in decision.reason


def test_s116_8_one_walk_hands_a_pull_request_once_as_land_due_or_prs_open(checkout: Git) -> None:
    claude = FakeClaude()
    source = Source({3: [LAND_DUE, PRS_FIVE]})

    decision, _ = tick(checkout, source, headless(3), started=lambda pid: STARTED, claude=claude)

    assert decision.action is Action.LAUNCH and decision.work == (LAND_DUE,)
    assert len(claude.started) == 1


# -- S-116-8: the walk holds room items; one session each, in walk order, claimed and recorded first


def test_s116_8_with_room_r_the_walk_stops_at_r_untaken_items_and_launches_one_session_each_in_order(
    checkout: Git,
) -> None:
    hub = FakeHub()
    claude = Seen(state=state_of(checkout), hub=hub)
    source = Source({1: [INCIDENT], 3: [PRS], 4: [DECIDED], 6: [NEEDS_PR]})

    decision, launched = tick(checkout, source, headless(3), started=lambda pid: STARTED, claude=claude, hub=hub)

    assert decision.action is Action.LAUNCH and launched == str(FIRST)
    assert "tier 6" not in source.reads  # the walk held 3 items by tier 4
    assert [s for _, _, s, _ in claude.started] == [FIRST, SECOND, THIRD]
    assert decision.work == (INCIDENT,)
    also = f"; also session {str(SECOND)[:8]} on {PRS.brief()} (tier 3)"
    assert decision.reason.endswith(f"{also}; also session {str(THIRD)[:8]} on {DECIDED.brief()} (tier 4)")
    assert {k: h.session for k, h in hands(checkout).items()} == {
        item_key(INCIDENT): str(FIRST),
        "PRS_OPEN #3": str(SECOND),
        "ISSUES DECIDED #4": str(THIRD),
    }
    # each one's claim and hand were written before its session started
    assert claude.before == [
        ({item_key(INCIDENT)}, set()),  # an incident names no subject: nothing to claim
        ({"PRS_OPEN #3"}, {"refs/shipmill/claims/3"}),
        ({"ISSUES DECIDED #4"}, {"refs/shipmill/claims/4"}),
    ]
    found = load_launches(state_of(checkout) / RECORD)
    assert found is not None and found.newest.session == str(THIRD)
    assert [o.session for o in found.others] == [str(FIRST), str(SECOND)]


@dataclass
class FailsSecond(FakeClaude):
    """FakeClaude whose second headless start fails, as a `claude -p` that can't be spawned"""

    def start(
        self,
        workspace: Path,
        name: str,
        text: str,
        session: uuid.UUID,
        log: Path,
        env: Mapping[str, str] | None = None,
        token: Token | None = None,
        *,
        maintainer: str,
        sandbox: Sandbox | None = None,
    ) -> int:
        if self.started:
            raise ReleaseError("claude -p could not be started")
        return FakeClaude.start(
            self, workspace, name, text, session, log, env, token, maintainer=maintainer, sandbox=sandbox
        )


def test_s116_8_a_launch_whose_session_didnt_start_leaves_no_hand_for_it(checkout: Git) -> None:
    source, claude = Source({1: [INCIDENT], 6: [NEEDS_PR]}), FailsSecond()

    with pytest.raises(ReleaseError, match="could not be started"):
        tick(checkout, source, headless(2), started=lambda pid: STARTED, claude=claude)

    assert {k: h.session for k, h in hands(checkout).items()} == {item_key(INCIDENT): str(FIRST)}  # S-046-11
    found = load_launches(state_of(checkout) / RECORD)
    assert found is not None and found.newest.session == str(FIRST)


def test_s116_8_a_tick_beside_live_sessions_journals_no_end_for_live_or_just_launched_sessions(
    checkout: Git,
) -> None:
    # proves: S-113-3
    state = state_of(checkout)
    journalled = state / journal.SESSIONS_JOURNAL
    claude = FakeClaude()
    alive = lambda pid: STARTED  # noqa: E731  every session the gate starts runs on
    at = [NOW + k * MINUTE for k in range(4)]

    first, _ = tick(checkout, Source({6: [NEW_TWO]}), headless(3), started=alive, claude=claude, clock=lambda: at[0])
    assert first.action is Action.LAUNCH and len(claude.started) == 2  # FIRST on #5, SECOND on #6
    [line] = journal.load_ticks(state / journal.TICKS)
    assert (line.session, line.item) == (str(FIRST), NEW_ONE.brief())  # its item, though gate.json's newest is SECOND

    source = Source({1: [INCIDENT], 6: [NEW_TWO]})
    quiet, _ = tick(checkout, source, headless(3), started=alive, claude=claude, now=at[1], clock=lambda: at[1])
    assert quiet.action is Action.QUIET and quiet.history_error is None  # nothing changed, beside two live sessions
    assert journal.load_sessions(journalled) == {}  # FIRST and SECOND still run: no end yet

    second, _ = tick(
        checkout,
        source,
        headless(3),
        started=alive,
        claude=claude,
        new_session=ids(THIRD),
        now=at[2],
        clock=lambda: at[2],
        walk_now=True,
    )
    assert second.action is Action.LAUNCH and len(claude.started) == 3  # THIRD on the incident, beside both
    assert journal.load_sessions(journalled) == {}  # FIRST, SECOND, and THIRD all still run: no end yet

    fourth = uuid.UUID("dddddddd-dddd-4ddd-8ddd-dddddddddddd")
    tick(
        checkout,
        Source({}),
        headless(3),
        started=lambda pid: None,  # every session's process is gone
        claude=claude,
        new_session=ids(fourth),
        now=at[3],
        clock=lambda: at[3],
    )
    # the journalled launches get their ends once they end
    assert {str(FIRST), str(THIRD)} <= set(journal.load_sessions(journalled))


def test_s116_8_a_tick_that_launched_two_sessions_journals_an_end_for_each(checkout: Git) -> None:
    # proves: S-113-3 (#2340)
    state = state_of(checkout)
    journalled = state / journal.SESSIONS_JOURNAL
    claude = FakeClaude()

    first, _ = tick(
        checkout, Source({6: [NEW_TWO]}), headless(2), started=lambda pid: STARTED, claude=claude, clock=lambda: NOW
    )
    assert first.action is Action.LAUNCH and len(claude.started) == 2  # FIRST on #5, SECOND on #6
    assert journal.load_sessions(journalled) == {}  # both just started: no end yet

    later = NOW + MINUTE
    ended, _ = tick(
        checkout, Source({}), headless(2), started=lambda pid: None, claude=claude, now=later, clock=lambda: later
    )
    assert (ended.action, ended.history_error) == (Action.QUIET, None)  # both ended: a settled tick

    found = journal.load_sessions(journalled)
    assert {s: e.item for s, e in found.items()} == {str(FIRST): NEW_ONE.brief(), str(SECOND): NEW_SIX.brief()}
    assert len((journalled).read_text(encoding="utf-8").splitlines()) == 2  # one line each


def test_s116_8_the_tiers_ending_first_launches_as_many_as_they_held(checkout: Git) -> None:
    source, claude = Source({6: [NEEDS_PR]}), FakeClaude()

    decision, _ = tick(checkout, source, headless(3), started=lambda pid: STARTED, claude=claude)

    assert decision.action is Action.LAUNCH and len(claude.started) == 1 and decision.reason.count("also") == 0


def test_s116_8_with_room_1_the_walk_stops_at_the_first_untaken_item(checkout: Git) -> None:
    one_live(checkout, checkout.root.absolute())
    source, claude = Source({1: [INCIDENT], 6: [NEEDS_PR]}), FakeClaude()

    decision, _ = tick(checkout, source, headless(2), started=running(NEWEST), claude=claude)

    assert decision.action is Action.LAUNCH and decision.work == (INCIDENT,) and len(claude.started) == 1
    assert "tier 1" in source.reads and "tier 2" not in source.reads  # stopped at it: no tier below was read


# -- S-116-9: one subject per session above 1; the whole cut item at 1


def test_s116_9_above_1_an_item_is_cut_to_its_first_untaken_subject_and_the_next_goes_to_the_next_launch(
    checkout: Git,
) -> None:
    claude = FakeClaude()

    decision, _ = tick(checkout, Source({6: [NEW_TWO]}), headless(2), started=lambda pid: STARTED, claude=claude)

    assert decision.action is Action.LAUNCH and decision.work == (NEW_ONE,) and decision.subjects == (5,)
    assert [s for _, _, s, _ in claude.started] == [FIRST, SECOND]
    assert {k: h.session for k, h in hands(checkout).items()} == {
        "ISSUES NEW #5": str(FIRST),
        "ISSUES NEW #6": str(SECOND),
    }
    assert decision.reason.endswith(f"; also session {str(SECOND)[:8]} on {NEW_SIX.brief()} (tier 6)")


def test_s116_9_with_room_1_above_1_only_the_first_untaken_subject_is_handed(checkout: Git) -> None:
    one_live(checkout, checkout.root.absolute())
    claude = FakeClaude()

    decision, _ = tick(checkout, Source({6: [NEW_TWO]}), headless(2), started=running(NEWEST), claude=claude)

    assert decision.work == (NEW_ONE,) and len(claude.started) == 1
    assert set(hands(checkout)) == {"ISSUES NEW #5"}  # #6 stays untaken for the next launch


def test_s116_9_at_max_sessions_1_the_cut_item_keeps_every_untaken_subject(checkout: Git) -> None:
    claude = FakeClaude()

    decision, _ = tick(checkout, Source({6: [NEW_TWO]}), headless(1), started=lambda pid: STARTED, claude=claude)

    assert decision.work == (NEW_TWO,) and decision.subjects == () and len(claude.started) == 1
    assert {k: h.session for k, h in hands(checkout).items()} == {
        "ISSUES NEW #5": str(FIRST),
        "ISSUES NEW #6": str(FIRST),
    }
