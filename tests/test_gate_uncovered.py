"""Whole-tick cases for the branches of the tick no other test reached (spec 173, slice 16): the
sessions max_sessions no longer has room for, and reads that fail or give nothing. Each golden
record was made by the gate of v0.417.0, never by the new tick"""

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from shipmill.autonomy import Hold
from shipmill.domain.gate.change_check import Pull
from shipmill.domain.gate.credential import ClaudeAuth, Credential
from shipmill.domain.gate.gate_records import Action, End, Hand, WaitedItem
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.launch import Claimed, Launches
from shipmill.domain.gate.session_state import Deaths
from shipmill.domain.gate.walk_records import ListedMark
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.errors import ReleaseError
from shipmill.host.disk import free_space
from shipmill.host.git import Git, state_dir
from shipmill.host.hook_test import HookTest
from shipmill.item_list import Listed, Listing
from shipmill.model import Kind, Labels
from shipmill.store.host_pause import HostSeams
from shipmill.store.launches import RECORD, save_launches
from shipmill.store.walk_records import LISTED, save_listed

from .claims_hub import FakeHub
from .test_gate import FakeClaude, bg
from .test_gate import host as host_login
from .test_gate_catch_up import GATE, Repo, no_prune, repo
from .test_gate_claims import claimed, swept
from .test_gate_claims import issue as row_of
from .test_gate_claims import run as claims_run
from .test_gate_ended_hands import ENDS, HEAD, SHA
from .test_gate_ends import INIT, OK
from .test_gate_fetch_once import first as first_fetch
from .test_gate_fetch_once import tick as fetch_tick
from .test_gate_hands import seed
from .test_gate_limit_end_claims import MINE, ended, folder, found
from .test_gate_limit_end_claims import tick as limit_tick
from .test_gate_limit_end_report import FakeProgress, limit_ended
from .test_gate_live_launches import MINUTE, NEWEST, OTHER, holder, launch, logged, running, until
from .test_gate_live_pauses import LIMIT_ENDS, WORKING, Host, agents, host, pause_of, two_live
from .test_gate_live_pauses import tick as paused_tick
from .test_gate_max_sessions import headless, one_live
from .test_gate_max_sessions import tick as count_tick
from .test_gate_outside_ends import GH_LIMIT, failed, used
from .test_gate_parked_holds import BLOCKED_39, CURSOR_AT, PARKED, UPSTREAM, Bodies, Closing, kept, pr
from .test_gate_plugin import FakeRunner, plugin_host
from .test_gate_precheck import Forge, prechecker
from .test_gate_walk import LATER, NEEDS_PR, NOW, ONE, REPO, Source, cfg, dead_launch, handed
from .test_gate_walk import tick as walk_tick
from .test_sandbox_launch import checkout
from .test_session_network_end import PUSH, STOPPED, UNREACHABLE
from .test_state_from_labels import Listed4, item, listing
from .tick_cases import gate

__all__ = ["checkout", "folder", "found", "host", "repo"]  # the fixtures, imported for the tests below

HOUR = dt.timedelta(hours=1)


def claimed_live(git: Git, hub: FakeHub, *, newest_ended: bool = False) -> None:
    """gate.json as a gate at max_sessions 2 wrote it, each launch's claim 20 minutes from its end"""
    made = []
    for number, session in ((842, NEWEST), (900, OTHER)):
        claimed(hub, number, holder(session), minutes=20)
        claims = Claimed(holder(session), (number,), until(20).value)
        made.append(launch(session, f"NEW #{number}", claims=claims, worktree=git.root.absolute()))
    save_launches(state_dir(git) / RECORD, Launches(made[0], (made[1],)))
    logged(git, OTHER, *WORKING, at=NOW - MINUTE)
    logged(git, NEWEST, *(ENDS[End.OK] if newest_ended else WORKING), at=NOW - MINUTE)


# -- max_sessions lowered while sessions run


def test_a_bucket_pause_above_max_sessions_1_names_a_session_the_gate_didnt_launch(checkout: Git, host: Host) -> None:
    two_live(checkout)  # both ended: neither process runs
    for session in (NEWEST, OTHER):
        logged(checkout, session, *ENDS[End.OK], at=NOW - MINUTE)
    pause_of("bucket", host)

    decision = paused_tick(
        checkout, agents(3), host, started=running(), claude=FakeClaude([bg("x", "busy", "working")])
    )

    assert decision.action is Action.PAUSED and decision.running is None
    assert decision.reason.endswith("left to end on their own: session x, not started by the gate")


@pytest.mark.parametrize("read", ["listed", "process"])
def test_at_max_sessions_lowered_to_1_the_newest_running_renews_its_claims(checkout: Git, read: str) -> None:
    hub = FakeHub()
    claimed_live(checkout, hub)
    listed = [bg(str(NEWEST), "busy", "working")] if read == "listed" else []

    decision, launched = count_tick(
        checkout, Source(), headless(1), started=running(NEWEST, OTHER), claude=FakeClaude(listed), hub=hub
    )

    assert (decision.action, launched) == (Action.RUNNING, None)
    assert decision.running is not None and decision.running.session == str(NEWEST)
    assert "update" in hub.calls


def test_at_max_sessions_lowered_to_1_a_live_launch_holds_the_repo_once_the_newest_ended(checkout: Git) -> None:
    hub, source = FakeHub(), Source({6: [NEEDS_PR]})
    claimed_live(checkout, hub, newest_ended=True)

    decision, launched = count_tick(checkout, source, headless(1), started=running(OTHER), hub=hub)

    assert (decision.action, launched) == (Action.RUNNING, None) and source.reads == []
    assert decision.running is not None and decision.running.session == str(OTHER)


def test_a_refresh_that_lowers_max_sessions_starts_nothing_beside_the_running_session(repo: Repo) -> None:
    git = repo.git(repo.root / GATE)
    one_live(git, git.root.absolute())
    logged(git, NEWEST, *WORKING, at=NOW - MINUTE)
    head = repo.advance(1)  # what the refresh checks out holds max_sessions 1
    source, claude = Source({6: [NEEDS_PR]}), FakeClaude()

    decision, launched, _, _ = gate(
        git,
        REPO,
        lambda: headless(1 if git.sha() == head else 2),
        claude,
        lambda _: source,
        NOW,
        Hold,
        no_prune,
        refresh_checkout=True,
        login=host_login,
        started=running(NEWEST),
    )

    assert (decision.action, launched) == (Action.RUNNING, None)
    assert decision.reason.startswith("1 of 2 sessions running: session ")  # the cap read before the refresh
    assert source.reads == [] and not claude.started


@pytest.mark.parametrize("cap", [1, 2])
def test_the_pre_check_reads_sessions_that_hold_the_repo_and_runs_no_change_check(checkout: Git, cap: int) -> None:
    """At 2, one session waits on the user; at 1, the live launch of a larger max_sessions runs"""
    one_live(checkout, checkout.root.absolute())
    source, forge = Source({6: [NEEDS_PR]}), Forge()
    listed = [bg("x", "idle", "blocked")] if cap == 2 else []

    decision, launched = count_tick(
        checkout,
        source,
        headless(cap),
        started=running(NEWEST),
        claude=FakeClaude(listed),
        precheck=prechecker(forge),
    )

    assert (decision.action, launched) == (Action.WAITING if cap == 2 else Action.RUNNING, None)
    assert forge.requests != [] and source.reads == []


# -- reads


def test_a_dry_runs_listing_reads_the_items_its_pull_requests_wait_on_once(checkout: Git) -> None:
    source = Bodies({3: [PARKED]}, prs=[pr(4, ("o/lib#12",))])
    source.items[UPSTREAM] = WaitedItem(NOW - HOUR, False)

    decision = walk_tick(checkout, source, dry_run=True, walk_now=True)

    assert decision.listing is not None
    assert source.reads.count(f"waited items {UPSTREAM}") == 1


def test_a_lapsed_claim_the_last_walk_honoured_wants_the_change_check(checkout: Git) -> None:
    hub, source, forge = FakeHub(), Source({6: [row_of(842)]}), Forge()
    claimed(hub, 842, minutes=30)
    seams: dict[str, Any] = {"started": lambda pid: None, "hub": hub, "precheck": prechecker(forge)}

    assert count_tick(checkout, source, headless(1), **seams)[0].action is Action.UNCHANGED
    source.reads.clear()
    quiet, _ = count_tick(checkout, source, headless(1), now=NOW + 29 * MINUTE, **seams)
    assert quiet.action is Action.QUIET and source.reads == []
    walked, _ = count_tick(checkout, source, headless(1), now=NOW + 30 * MINUTE, **seams)

    assert walked.action is Action.LAUNCH and source.reads[0] == "changes"
    assert walked.walk is not None and walked.walk.precheck is not None and walked.walk.precheck.moved == ()


def test_a_limit_ends_report_is_written_though_the_worktrees_cant_be_read(
    checkout: Git, folder: Path, found: Credential, capsys: pytest.CaptureFixture[str]
) -> None:
    hub, progress = limit_ended(checkout, found), FakeProgress()

    def unread(git: Git, launched: dt.datetime, ended: dt.datetime) -> list[Any]:
        raise ReleaseError("git worktree list exited 128")

    decision, _ = limit_tick(
        checkout, hub, folder, found, progress=lambda: progress, unpushed=unread, clock=lambda: NOW
    )

    assert decision.action is Action.PAUSED and set(progress.written) == {842, 900}
    assert "worktrees can't be read for its limit report" in capsys.readouterr().err


def test_a_sweep_that_finds_no_lapsed_claim_of_a_closed_item_deletes_none(checkout: Git) -> None:
    hub = FakeHub()
    claimed(hub, 12)
    source = Listed4({6: [row_of(12)]}, listed=listing(item(11), item(12)))

    decision = claims_run(checkout, source, hub)

    assert decision.walk is not None and decision.walk.sweep
    assert "delete" not in hub.calls and swept(checkout).claims is None


def test_an_interactive_session_dead_at_its_streak_leaves_its_subject_handed_again_never_idle(checkout: Git) -> None:
    """Interactive, the death is on no hand, so only the dead session's name keeps the hand from
    reading idle: past retry_hours its subject, which it never wrote on, is handed again"""
    row = Finding("ISSUES", REPO, "VERIFY_DUE #842", True, (), "triage")
    dead_launch(checkout, row, Deaths(2, NOW - dt.timedelta(minutes=30)))
    seed(checkout, {"ISSUES VERIFY_DUE #842": Hand(GateSession(str(ONE)), NOW)})
    source = Source({6: [row]}, issued={842: NOW - HOUR})

    decision = walk_tick(checkout, source, NOW + 25 * HOUR, cfg(sweep_hours=48))

    assert decision.work == (row,) and "idle" not in handed(checkout)["ISSUES VERIFY_DUE #842"]


def test_2502_a_checkout_without_origins_branch_fetches_though_the_head_did_not_move(repo: Repo) -> None:
    forge = first_fetch(repo)
    repo.git().run("update-ref", "-d", "refs/remotes/origin/main")

    decision, git = fetch_tick(repo, forge, NOW + 24 * 50 * HOUR)

    assert decision.action is Action.HELD and git.count("fetch") == 1


# -- a claim at a tick that starts nothing


def test_a_session_whose_end_paused_the_host_releases_its_claims_once_the_pause_is_over(
    checkout: Git, folder: Path, found: Credential
) -> None:
    """The tick that records the end is held by the pause, and keeps the claims (S-157-1)"""
    hub = FakeHub()
    claimed(hub, 842, MINE, minutes=600)
    ended(checkout, found.token, (842,), INIT, GH_LIMIT, OK)
    seams = HostSeams(folder.parent / "host", lambda bucket: None, free_space)
    hub.calls.clear()

    def tick(now: dt.datetime) -> Action:
        flags: dict[str, Any] = {"pauses": folder, "credential": lambda: found, "host_seams": seams}
        flags["auth"] = lambda token: ClaudeAuth(None)
        return walk_tick(checkout, Source(), now, headless(1), claims=lambda: hub, **flags).action

    assert tick(NOW) is Action.PAUSED and "update" not in hub.calls
    assert tick(NOW + 3 * HOUR) is Action.QUIET and hub.calls.count("update") == 1


@pytest.mark.parametrize("taken", [True, False], ids=["another holders claim", "no claim"])
def test_a_walk_that_met_a_claim_never_says_every_hand_waits_on_the_maintainer(checkout: Git, taken: bool) -> None:
    hub = FakeHub()
    if taken:
        claimed(hub, 842)
    seed(checkout, {"PRS_OPEN #3": Hand(GateSession("s0"), NOW - 25 * HOUR, HEAD)})
    rows = {3: [Finding("PRS_OPEN", REPO, "#3", False, ((3, SHA),), "land")], 6: [row_of(842)] if taken else []}
    pulls = {3: Pull(HEAD, NOW - 26 * HOUR, asked=True)}

    decision = walk_tick(checkout, Source(rows, pulls=pulls), agents=cfg(sweep_hours=48), claims=lambda: hub)

    assert decision.action is Action.UNCHANGED
    assert ("waits on the maintainer" in decision.reason) is not taken


# -- pauses that aren't this gate's, or that nothing wrote


def test_another_credentials_limit_holds_no_tick_of_this_gate(checkout: Git, folder: Path, found: Credential) -> None:
    """The last session ran with a token the gate no longer uses, and ended at its limit"""
    ended(checkout, None, (842,), *ENDS[End.LIMIT])
    flags: dict[str, Any] = {"pauses": folder, "credential": lambda: found, "auth": lambda token: ClaudeAuth(None)}

    assert walk_tick(checkout, Source(), NOW, headless(1), **flags).action is Action.QUIET


@pytest.mark.parametrize("end", [End.GITHUB_LIMIT, End.DISK])
def test_a_dry_run_names_the_hosts_pause_a_live_launchs_end_would_write(checkout: Git, host: Host, end: End) -> None:
    two_live(checkout)
    logged(checkout, OTHER, *LIMIT_ENDS[end], at=NOW - 2 * MINUTE)
    logged(checkout, NEWEST, *ENDS[End.OK], at=NOW - MINUTE)
    host.free = 100

    decision = paused_tick(checkout, agents(3), host, started=running(), dry_run=True)

    assert decision.action is Action.PAUSED and decision.reason.startswith(f"{end.value}: ")


# -- a hooks failure that names the checkout by its real path


def test_a_hooks_failure_in_a_worktree_reached_by_a_link_pauses_no_other_gate(
    checkout: Git, tmp_path: Path, folder: Path
) -> None:
    """The failure names its real path, which is neither the link's nor the main checkout's, the plugin's project"""
    tree, link = tmp_path / "tree", tmp_path / "link"
    checkout.run("worktree", "add", "-q", "--detach", str(tree))
    link.symlink_to(tree, target_is_directory=True)
    settings = tree.resolve() / ".claude" / "settings.json"
    own = HookTest(f"{settings} sets disableAllHooks, so a session runs no hook", f"remove it from {settings}")
    seams = HostSeams(folder.parent / "host", lambda bucket: None, free_space)
    plugin = plugin_host(FakeRunner(tmp_path / "elsewhere", version=None, user="0.32.2"))

    decision = walk_tick(
        Git(link), Source({6: [row_of(842)]}), NOW, headless(1), hooks=lambda: own, plugin=plugin, host_seams=seams
    )

    assert decision.action is Action.HOOKS_FAILED
    assert not (folder.parent / "host" / "hooks_failed.json").exists()


# -- an item a linked issue's close may free


def test_a_linked_issues_close_reads_tier_6_though_the_list_shows_nothing_due(checkout: Git) -> None:
    listing39 = {39: Listed(39, Kind.ISSUE, "parked", CURSOR_AT - HOUR, Labels())}

    class Listing39(Closing):
        def listing(self) -> Listing:
            return Listing(listing39)

    source = Listing39({6: []})
    config = cfg(sweep_hours=48, state_labels=True)
    walk_tick(checkout, source, NOW, config)
    kept(checkout, {"39": BLOCKED_39})
    save_listed(state_dir(checkout) / LISTED, ListedMark(CURSOR_AT, frozenset({39})))
    source.reads.clear()
    source.closed = (40,)

    assert walk_tick(checkout, source, LATER, config).action is Action.QUIET
    assert "tier 6" in source.reads


def test_a_live_launchs_network_end_keeps_the_newests_claims_for_the_tick_its_pause_lets_on(
    checkout: Git, host: Host
) -> None:
    """S-157-1, with the newest session's own end no cause of a pause"""
    hub = FakeHub()
    claimed(hub, 842, holder(NEWEST), minutes=40)
    held = Claimed(holder(NEWEST), (842,), until(40).value)
    two_live(checkout, newest=launch(NEWEST, "NEW #842", claims=held))
    network = (INIT, used("Bash", PUSH, "toolu_01"), failed(UNREACHABLE, "toolu_01"), STOPPED)
    logged(checkout, OTHER, *network, at=NOW - 2 * MINUTE)
    logged(checkout, NEWEST, *ENDS[End.OK], at=NOW - MINUTE)
    hub.calls.clear()

    decision = paused_tick(checkout, agents(3), host, started=running(), hub=hub)

    assert decision.action is Action.PAUSED and "network" in decision.reason
    assert not {"commit", "update"} & set(hub.calls)


def test_an_item_a_live_session_claimed_itself_reads_as_the_gates_own(checkout: Git) -> None:
    """S-116-7: #900 is claimed by the live session, not by its launch, so gate.json doesn't list it, and the
    walk takes no other holder's claim for it"""
    hub = FakeHub()
    for number in (842, 900):
        claimed(hub, number, holder(NEWEST), minutes=50)
    one_live(checkout, checkout.root.absolute(), claims=Claimed(holder(NEWEST), (842,), until(50).value))
    logged(checkout, NEWEST, *WORKING, at=NOW - MINUTE)
    source = Source({6: [row_of(900)]})

    decision, _ = count_tick(checkout, source, headless(2), started=running(NEWEST), hub=hub, dry_run=True)

    assert decision.action is Action.LAUNCH and decision.work == (row_of(900),)
