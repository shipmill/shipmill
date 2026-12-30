"""Spec 173, slice 19: a tick GitHub's limit refuses ends PAUSED (S-173-29, S-155-12), and the end of any session that
pauses the host lets no claim go while the pause holds (S-173-30, S-157-1)"""

import datetime as dt
import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import gate
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import HOST, Bucket
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.claim import Claim, ClaimNumber
from shipmill.domain.gate.decision import TickDecision
from shipmill.domain.gate.gate_records import Action, End
from shipmill.domain.gate.host_pause import DISK_FLOOR, SECONDARY_HOLD, HostPause, Rate
from shipmill.domain.gate.launch import Claimed, Launches
from shipmill.domain.gate.limit_refusal import Spent, limit_refusal
from shipmill.domain.gate.session_state import Dead, Deaths
from shipmill.domain.gate.walk_records import Cursor
from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.domain.gate.watch_waits import host_paused_rows
from shipmill.forge.budget import GH_SPENT, BudgetHold, BudgetRecord, Priority
from shipmill.host.git import Git, state_dir
from shipmill.policy.autonomy import Hold
from shipmill.reconcile.tick import tick
from shipmill.store.host_pause import HostSeams, bucket_paused, load_host_pause, noted_refusal, save_host_pause
from shipmill.store.host_pauses import PAUSES, load_pauses
from shipmill.store.launches import RECORD, UNRELEASED, load_launches, load_unreleased, save_unreleased
from shipmill.store.precheck_side import GateSide
from shipmill.store.watch_host import host_pauses

from .claims_hub import FakeHub, take
from .launch_world import FIRST, only, two
from .live_world import LIMIT_ENDS, agents, two_live
from .run_world import RunWorld
from .test_gate import NO_PRUNE, FakeClaude
from .test_gate_live_launches import NEWEST, OTHER, holder, running, until
from .test_gate_live_launches import launch as live_launch
from .test_gate_live_launches import logged as live_logged
from .test_gate_walk import NOW as WHOLE_NOW
from .test_gate_walk import REPO as WHOLE_REPO
from .test_gate_walk import Source
from .test_sandbox_launch import checkout
from .tick_world import (
    HOUR,
    MINUTE,
    NOW,
    REPO,
    Failing,
    World,
    claimed,
    claims,
    config,
    ended,
    launched,
    moved,
    prechecked,
    runs,
    standing,
)

__all__ = ["checkout"]  # the fixture

RESET = NOW + HOUR
SPENT = "HTTP 403: API rate limit exceeded\n" + GH_SPENT.format(
    resource="graphql", bucket="app-7-acme", until=RESET.isoformat(timespec="seconds")
)
ADMISSION = BudgetHold(HOST, "core", Priority.TICK, RESET).line()
SECONDARY = "HTTP 403: You have exceeded a secondary rate limit"
ROOM = Rate(True, None)


# -- what an error says of the limit


def test_s173_29_shipmills_own_refusals_name_their_budget_and_its_reset() -> None:
    app = limit_refusal(ShipmillError(f"the hold can't be read: {SPENT}"))
    assert app is not None and app.spent == Spent("graphql", Bucket("app-7-acme"), RESET)
    host = limit_refusal(ShipmillError(ADMISSION))
    assert host is not None and host.spent == Spent("core", HOST, RESET)


def test_s173_29_githubs_own_words_name_no_reset_and_another_failure_is_none_of_the_limits() -> None:
    found = limit_refusal(ShipmillError(SECONDARY))
    assert found is not None and found.spent is None
    assert limit_refusal(ShipmillError("HTTP 403: Resource not accessible by integration")) is None


# -- the tick


def paused_on(text: str, break_it: Callable[[World, ShipmillError], None]) -> RunWorld:
    world = RunWorld()
    world.tick.pauses.host = world.tick.host
    break_it(moved(world.tick), ShipmillError(text))
    return world


def tier_read(world: World, error: ShipmillError) -> None:
    world.state.broken = error


def sweep_read(world: World, error: ShipmillError) -> None:
    world.files.swept_kept = None
    world.github.source = Failing(world.state, error)


@pytest.mark.parametrize("break_it", [tier_read, sweep_read])
@pytest.mark.parametrize("text", [SPENT, ADMISSION, SECONDARY])
def test_s173_29_a_read_the_limit_refuses_ends_the_tick_paused_and_counts_no_failed_sweep(
    text: str, break_it: Callable[[World, ShipmillError], None]
) -> None:
    world = paused_on(text, break_it)
    decision = world.run().decision
    assert decision.action is Action.PAUSED and decision.handing is None
    assert world.recorded().action == "PAUSED" and world.recorded().failing is None
    assert world.tick.files.failed is None and "write sweep-failed.json" not in world.seen
    assert ("pause the bucket" in world.seen) is (text == SECONDARY)
    if text != SECONDARY:
        assert "2026-10-04T13:00+00:00" in decision.reason


def test_s173_29_any_other_failed_read_still_ends_the_tick_in_error() -> None:
    world = paused_on("HTTP 502", tier_read)
    with pytest.raises(ShipmillError, match="502"):
        world.run()
    assert world.recorded().action == "ERROR"


def test_s173_29_the_refused_tick_leaves_its_pre_check_for_the_next_one() -> None:
    world = World()
    prechecked(world)
    moved(world).state.broken = ShipmillError(SPENT)
    assert ended(tick(world.ports(), world.given())).decision.action is Action.PAUSED
    assert world.precheck is not None and world.prechecks[-1] == world.precheck.kept


def test_s173_29_a_paused_tick_names_the_sessions_it_leaves_running() -> None:
    first = launched("s1")
    world = World(config(max_sessions=3))
    world.launches.kept = Launches(first, ())
    world.machine.runs["s1"] = runs(first)
    moved(world).state.broken = ShipmillError(SPENT)
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.PAUSED and "still running, left to end on their own" in found.reason


def test_s173_29_a_launch_whose_call_is_refused_starts_nothing() -> None:
    made = two()
    made.starts.refused_at = (1, ShipmillError(SPENT))
    found = only(made)
    assert (found.decision.action, found.session, found.decision.handing) == (Action.PAUSED, None, None)
    assert made.starts.begun == []


def test_s173_29_a_refusal_at_the_second_launch_keeps_the_first() -> None:
    made = two()
    made.starts.refused_at = (2, ShipmillError(SPENT))
    found = only(made)
    assert found.session == FIRST and "github_limit: " in found.decision.reason
    assert [str(start.session) for start in made.starts.begun] == [FIRST]


@pytest.mark.parametrize("at", [1, 2])
def test_s173_29_a_refused_launch_has_the_next_tick_walk_to_its_item_again(at: int) -> None:
    made = two()
    prechecked(made.world)
    before = Cursor(NOW - HOUR, "before", base_red=False)
    made.world.files.cursor_kept = before
    made.starts.refused_at = (at, ShipmillError(SPENT))
    only(made)
    assert made.world.precheck is not None
    assert made.world.prechecks[-1] == made.world.precheck.kept
    if at == 2:
        walk = made.world.files.kept_walk
        assert walk is not None and walk.cursor is not None
        assert (walk.cursor.at, walk.cursor.signature) == (before.at, before.signature)  # every change since is read
        assert walk.cursor.lapsed(NOW + 5 * MINUTE)
        assert made.hands() == {"ISSUES NEW #5": FIRST}


# -- the ten minutes' hold


def seams(folder: Path, asked: list[Bucket] | None = None) -> HostSeams:
    def rate(bucket: Bucket) -> Rate:
        if asked is not None:
            asked.append(bucket)
        return ROOM

    return HostSeams(folder, rate, lambda _: 0)


def test_s173_29_the_secondary_limits_hold_lasts_ten_minutes_whatever_the_probe_says(tmp_path: Path) -> None:
    asked: list[Bucket] = []
    host = seams(tmp_path, asked)
    pause = noted_refusal(host, REPO, HOST, NOW, False)
    assert pause == load_host_pause(tmp_path, End.GITHUB_LIMIT, HOST)
    assert pause.resets_at == NOW + SECONDARY_HOLD == NOW + 10 * MINUTE
    held = bucket_paused(host, HOST, NOW + 9 * MINUTE, False)
    assert held is not None and "until 2026-10-04T12:10+00:00" in held.reason
    assert asked == []  # not even the probe is asked
    assert bucket_paused(host, HOST, NOW + 10 * MINUTE, False) is None
    assert load_host_pause(tmp_path, End.GITHUB_LIMIT, HOST) is None  # nothing left for a later release to read
    assert [line.event for line in load_pauses(tmp_path / PAUSES)] == ["start", "lift"]


def test_s173_29_a_pause_that_holds_is_kept_and_a_dry_run_writes_none(tmp_path: Path) -> None:
    assert noted_refusal(seams(tmp_path), REPO, HOST, NOW, True).gate == REPO
    assert not any(tmp_path.iterdir())
    before = HostPause(End.GITHUB_LIMIT, "s1", NOW, RESET, bucket=HOST)
    save_host_pause(tmp_path, before)
    assert noted_refusal(seams(tmp_path), REPO, HOST, NOW, False) == before


def test_s173_29_state_watch_names_the_gate_whose_tick_was_refused(tmp_path: Path) -> None:
    noted_refusal(seams(tmp_path), REPO, HOST, NOW, False)
    [row] = host_paused_rows(host_pauses(tmp_path))
    assert (row.state, row.subject) == ("GATE_PAUSED", "github_limit")
    assert f"until 2026-10-04 12:10 UTC: GitHub's rate limit refused a call of {REPO}'s tick on host" in row.detail


@pytest.mark.parametrize("extra", [{"session": "s1", "gate": REPO}, {}, {"gate": REPO}])
def test_s173_29_a_pause_that_names_both_or_neither_or_no_end_is_refused(tmp_path: Path, extra: dict[str, str]) -> None:
    path = tmp_path / "github_limit" / "host.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"cause": "github_limit", "at": NOW.isoformat(), "bucket": "host", **extra}))
    with pytest.raises(ShipmillError, match="malformed"):
        load_host_pause(tmp_path, End.GITHUB_LIMIT, HOST)
    with pytest.raises(WatchRefused):
        host_pauses(tmp_path)


# -- a live session's claims


def two_ended(end: End, other: End = End.OK) -> World:
    """Above max_sessions 1 the newest runs on, and the two live ones ended, the first of them so"""
    first, second, third = launched("s1"), claimed(launched("s2", pid=8), 4), claimed(launched("s3", pid=9), 5)
    world = World(config(max_sessions=4))
    world.launches.kept = Launches(first, (second, third))
    world.machine.runs["s1"] = runs(first)
    world.machine.ends |= {"s2": end, "s3": other}
    world.pauses.host = world.host
    return world


HELD = {4: ("gate s2", 60), 5: ("gate s3", 60)}


@pytest.mark.parametrize("end", [End.DISK, End.GITHUB_LIMIT, End.NETWORK])
def test_s173_30_no_ended_session_lets_a_claim_go_while_the_hosts_pause_holds(end: End) -> None:
    world = two_ended(end)
    assert world.launches.kept is not None
    others = world.launches.kept.others
    hub = claims(world, *others)
    world.host.paused = "the host is paused"
    for _ in range(2):
        assert ended(tick(world.ports(), world.given())).decision.action is Action.PAUSED
        assert (standing(hub), hub.calls.count("update"), world.launches.owed) == (HELD, 0, others)
    assert world.launches.kept is not None and world.launches.kept.others == ()  # its end is recorded once
    world.host.paused = None
    tick(world.ports(), world.given())
    assert (standing(hub), world.launches.owed) == ({}, ())


def test_s173_30_an_end_that_pauses_no_host_lets_them_go_at_once() -> None:
    world = two_ended(End.LIMIT)
    assert world.launches.kept is not None
    hub = claims(world, *world.launches.kept.others)
    tick(world.ports(), world.given())
    assert (standing(hub), world.launches.owed) == ({}, ())


def test_s173_30_the_newests_end_keeps_the_live_ones_claims_too() -> None:
    world = two_ended(End.OK)
    assert world.launches.kept is not None
    hub = claims(world, *world.launches.kept.others)
    world.machine.runs.clear()
    world.sessions.dead = Dead("s1", Path("/log"), 40, False, "", Deaths(1, NOW), end=End.DISK)
    world.host.paused = "the host is paused"
    tick(world.ports(), world.given())
    assert standing(hub) == HELD


def test_s173_30_a_dry_run_keeps_no_record_and_releases_nothing() -> None:
    world = two_ended(End.DISK)
    assert world.launches.kept is not None
    hub = claims(world, *world.launches.kept.others, dry_run=True)
    tick(world.ports(), world.given(dry_run=True))
    assert (standing(hub), world.launches.owed) == (HELD, ())


def test_s173_30_the_launches_that_wait_are_kept_whole_and_want_the_change_check(tmp_path: Path) -> None:
    path, kept = tmp_path / UNRELEASED, (claimed(launched("11111111-1111-4111-8111-111111111111"), 4),)
    save_unreleased(path, kept)
    assert load_unreleased(path) == kept
    side = GateSide(tmp_path, config, None, (), NOW, lambda _: False, REPO, lambda _: None)
    assert side.session_dead()
    save_unreleased(path, ())
    assert not path.exists() and load_unreleased(path) == () and not side.session_dead()


# -- whole ticks, through the real files


class Refused(Source):
    """A state whose change check GitHub's secondary limit refuses"""

    def changes(self, since: dt.datetime | None) -> Changes:
        super().changes(since)
        raise ShipmillError(SECONDARY)


def gated(git: Git, source: Source, host: HostSeams, now: dt.datetime, sessions: int = 1, **given: Any) -> TickDecision:
    """A whole tick, by the command's own ports"""
    call = gate.Tick(git, WHOLE_REPO, lambda: agents(sessions), FakeClaude(), lambda _: source, now, Hold, NO_PRUNE)
    return gate.tick(
        replace(call, **{"login": lambda: "amy", "host_seams": host, "clock": lambda: now, **given})
    ).decision


def test_s173_29_the_ticks_inside_the_hold_read_nothing_and_the_one_after_it_does(
    checkout: Git, tmp_path: Path
) -> None:
    source, host = Refused(), seams(tmp_path / "host")
    first = gated(checkout, source, host, WHOLE_NOW)
    assert first.action is Action.PAUSED and "secondary" not in first.reason and source.reads == ["changes"]
    assert gated(checkout, source, host, WHOLE_NOW + 9 * MINUTE).reason == first.reason
    assert source.reads == ["changes"]
    good = Source()
    gated(checkout, good, host, WHOLE_NOW + 10 * MINUTE)
    assert good.reads[0] == "changes"


def test_s173_29_a_reset_the_ledger_knows_is_named_in_place_of_a_new_hold(checkout: Git, tmp_path: Path) -> None:
    host = seams(tmp_path / "host")

    class Spending(Refused):
        def changes(self, since: dt.datetime | None) -> Changes:
            BudgetRecord(host.folder / "github").spent(HOST, "core", WHOLE_NOW + HOUR, WHOLE_NOW)
            return super().changes(since)

    found = gated(checkout, Spending(), host, WHOLE_NOW)
    assert found.action is Action.PAUSED and (WHOLE_NOW + HOUR).isoformat(timespec="minutes") in found.reason
    assert load_host_pause(host.folder, End.GITHUB_LIMIT, HOST) is None


def with_free(folder: Path, free: int) -> HostSeams:
    return HostSeams(folder, lambda _: ROOM, lambda _: free)


def test_s173_30_a_whole_tick_keeps_a_live_sessions_claim_and_frees_it_once_the_disk_has_room(
    checkout: Git, tmp_path: Path
) -> None:
    hub, state = FakeHub(), state_dir(checkout)
    take(hub, Claim(ClaimNumber(900), holder(OTHER), until(40)))
    claims_900 = Claimed(holder(OTHER), (900,), until(40).value)
    two_live(checkout, other=live_launch(OTHER, "NEW #900", claims=claims_900))
    live_logged(checkout, OTHER, *LIMIT_ENDS[End.DISK], at=WHOLE_NOW - 2 * MINUTE)
    full, room = (with_free(tmp_path / "host", free) for free in (100, DISK_FLOOR))
    given = {"started": running(NEWEST), "claims": lambda: hub}
    hub.calls.clear()
    for _ in range(2):
        found = gated(checkout, Source(), full, WHOLE_NOW, 3, **given)
        assert found.action is Action.PAUSED and hub.calls == []
    kept = load_launches(state / RECORD)
    assert kept is not None and kept.others == ()
    assert [o.session for o in load_unreleased(state / UNRELEASED)] == [str(OTHER)]
    gated(checkout, Source(), room, WHOLE_NOW, 3, **given)
    assert "update" in hub.calls and not (state / UNRELEASED).exists()
