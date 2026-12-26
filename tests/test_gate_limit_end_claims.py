"""Spec 157: the tick that records a gate session's end releases its claims before spec 089's
credential pause decides the tick, so a limit end gives the session's items back at once, and
it releases every claim whose holder is the session's, not only gate.json's numbers. The
bucket's and the host's pauses, read before any GitHub read, still release none. GitHub's
claim refs are claims_hub.py's FakeHub, in memory"""

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from shipmill.agents import Mode
from shipmill.autonomy import Hold
from shipmill.domain.gate.claim import Claim, ClaimNumber, Holder, Until
from shipmill.domain.gate.credential import ClaudeAuth, Credential, Token
from shipmill.domain.gate.gate_records import Action, End
from shipmill.domain.gate.host_pause import HostPause
from shipmill.domain.gate.launch import Claimed, Launch, Process
from shipmill.domain.gate.preflight_pause import Preflight, PreflightPause
from shipmill.domain.reference import ItemRef
from shipmill.github_budget import Bucket
from shipmill.host.claude import credential_id
from shipmill.host.disk import free_space
from shipmill.host.git import Git, state_dir
from shipmill.ops.claim import Outcome, claim
from shipmill.store.credential_pauses import load_pause
from shipmill.store.host_pause import HostSeams, save_host_pause
from shipmill.store.launches import RECORD, load_launch, save_launch
from shipmill.store.preflight_pauses import start_preflight

from .claims_hub import Commit, FakeHub, take
from .old_tick import Decision
from .test_gate import NO_PRUNE, FakeClaude, checkout, host
from .test_gate_claims import EARLIER, OTHER, claimed, issue, tip, until
from .test_gate_ended_hands import ENDS, logged
from .test_gate_ends import INIT, OK
from .test_gate_headless import PID, STARTED
from .test_gate_live_launches import MINUTE, NEWEST, running
from .test_gate_live_launches import OTHER as OTHER_LIVE
from .test_gate_live_launches import holder as live_holder
from .test_gate_live_launches import launch as live_launch
from .test_gate_live_launches import logged as live_logged
from .test_gate_live_launches import until as live_until
from .test_gate_live_pauses import LIMIT_ENDS, Host, two_live
from .test_gate_live_pauses import agents as live_agents
from .test_gate_live_pauses import tick as live_tick
from .test_gate_outside_ends import GH_LIMIT
from .test_gate_pause import token_at
from .test_gate_walk import NOW, ONE, REPO, Source, cfg
from .tick_cases import gate

__all__ = ["checkout"]  # the fixture, imported for the tests below

MINE = Holder(f"gate {EARLIER}")  # the ended session's holder
ENDED = NOW - dt.timedelta(minutes=2)  # when its log was last written


def ended(git: Git, credential: Token | None, numbers: tuple[int, ...], *events: object) -> None:
    """gate.json naming a headless session of the gate launched 10 minutes ago with its claims on
    numbers, run with credential, and its log ending with events; its process is gone"""
    last = Launch(
        "f",
        str(EARLIER),
        NOW - dt.timedelta(minutes=10),
        Process(PID, STARTED),
        item="NEW #842",
        credential=credential_id(credential),
        claims=Claimed(MINE, numbers, until(40).value),
    )
    save_launch(state_dir(git) / RECORD, last)
    logged(git, str(EARLIER), *events, at=ENDED)


def tick(
    git: Git, hub: FakeHub, folder: Path, found: Credential, now: dt.datetime = NOW, **seams: Any
) -> tuple[Decision, FakeClaude]:
    """A headless tick of the gate, its credential found and its pauses under folder"""
    claude = FakeClaude()
    seams.setdefault("auth", lambda token: ClaudeAuth(None))
    decision, _, _, _ = gate(
        git,
        REPO,
        lambda: cfg(Mode.HEADLESS),
        claude,
        lambda _: Source({6: [issue(950)]}),
        now,
        Hold,
        NO_PRUNE,
        login=host,
        started=lambda pid: None,
        new_session=lambda: ONE,
        claims=lambda: hub,
        pauses=folder,
        credential=lambda: found,
        **seams,
    )
    return decision, claude


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "state" / "shipmill" / "claude"


@pytest.fixture
def found(tmp_path: Path) -> Credential:
    return token_at(tmp_path / "claude-token")


def test_s157_1_a_limit_ends_tick_reads_paused_and_releases_the_sessions_claims(
    checkout: Git, folder: Path, found: Credential
) -> None:
    hub = FakeHub()
    claimed(hub, 842, MINE, minutes=40)
    held = hub.refs["refs/shipmill/claims/842"]
    ended(checkout, found.token, (842,), *ENDS[End.LIMIT])

    decision, claude = tick(checkout, hub, folder, found)

    assert decision.action is Action.PAUSED and not claude.started
    pause = load_pause(folder, credential_id(found.token))
    assert pause is not None and pause.cause is End.LIMIT and pause.holds  # the credential's pause it wrote
    assert tip(hub, 842) == (Claim(ClaimNumber(842), MINE, Until.at(NOW)), (held,))  # lapses at the write
    launch = load_launch(state_dir(checkout) / RECORD)
    assert launch is not None and launch.claims is None
    taken = claim(hub, ItemRef(REPO, 842), OTHER, until(60), NOW + dt.timedelta(minutes=1))
    assert taken.outcome is Outcome.CLAIMED  # `shipmill claim 842` by another holder takes it

    hub.calls.clear()
    again, _ = tick(checkout, hub, folder, found, NOW + dt.timedelta(minutes=5))
    assert again.action is Action.PAUSED
    assert hub.calls == []  # released once: a later PAUSED tick reads and writes no claim
    assert tip(hub, 842)[0] == Claim(ClaimNumber(842), OTHER, until(60))


def test_s157_1_a_tick_held_by_the_buckets_pause_releases_none(checkout: Git, folder: Path, found: Credential) -> None:
    hub = FakeHub()
    claimed(hub, 842, MINE, minutes=40)
    ended(checkout, found.token, (842,), *ENDS[End.LIMIT])
    seams = HostSeams(folder.parent / "host", lambda bucket: None, free_space)
    bucket = Bucket.of_gate(None, REPO)
    resets = NOW + dt.timedelta(hours=1)
    save_host_pause(seams.folder, HostPause(End.GITHUB_LIMIT, "another-gates-session", ENDED, resets, bucket=bucket))

    decision, _ = tick(checkout, hub, folder, found, host_seams=seams)

    assert decision.action is Action.PAUSED and decision.reason.startswith("github_limit: ")
    assert hub.calls == []  # no GitHub read, no release (D-124)
    assert tip(hub, 842)[0] == Claim(ClaimNumber(842), MINE, until(40))


def test_s157_1_a_tick_held_by_the_hosts_pause_releases_none(checkout: Git, folder: Path, found: Credential) -> None:
    hub = FakeHub()
    claimed(hub, 842, MINE, minutes=40)
    ended(checkout, found.token, (842,), *ENDS[End.LIMIT])
    seams = HostSeams(folder.parent / "host", lambda bucket: None, free_space)
    named = credential_id(found.token)
    assert start_preflight(seams.folder, PreflightPause(Preflight.CLAUDE, named, ENDED, "romamo/other", "out", "fix"))

    def logged_out(token: Token | None) -> ClaudeAuth:
        return ClaudeAuth("claude auth status says not logged in", token=None if token is None else token.path)

    decision, _ = tick(checkout, hub, folder, found, host_seams=seams, auth=logged_out)

    assert decision.action is Action.PAUSED and decision.reason.startswith("claude_auth: ")
    assert not {"commit", "update"} & set(hub.calls)  # D-167: the host's pause releases none
    assert tip(hub, 842)[0] == Claim(ClaimNumber(842), MINE, until(40))


def test_s157_1_a_github_limit_end_pausing_the_bucket_on_its_tick_releases_none(
    checkout: Git, folder: Path, found: Credential
) -> None:
    """The bucket's pause a github_limit end writes on the tick that records it holds that tick
    as one already on disk would: the release waits for the first tick it lets read GitHub"""
    hub = FakeHub()
    claimed(hub, 842, MINE, minutes=40)
    ended(checkout, found.token, (842,), INIT, GH_LIMIT, OK)
    seams = HostSeams(folder.parent / "host", lambda bucket: None, free_space)

    decision, _ = tick(checkout, hub, folder, found, host_seams=seams)

    assert decision.action is Action.PAUSED and decision.reason.startswith("github_limit: ")
    assert not {"commit", "update"} & set(hub.calls)
    assert tip(hub, 842)[0] == Claim(ClaimNumber(842), MINE, until(40))
    launch = load_launch(state_dir(checkout) / RECORD)
    assert launch is not None and launch.claims is not None  # kept for the tick that releases them


@pytest.mark.parametrize("end", [End.GITHUB_LIMIT, End.DISK])
def test_s157_1_a_live_launchs_end_pausing_the_host_on_the_tick_holds_the_newests_release_too(
    checkout: Git, tmp_path: Path, end: End
) -> None:
    """S-116-13: a live launch's github_limit or disk end writes the host's pause on the tick that
    records it, which holds that tick as the newest launch's own end would: the newest's claims
    wait for the first tick the pause lets read GitHub"""
    hub = FakeHub()
    take(hub, Claim(ClaimNumber(842), live_holder(NEWEST), live_until(40)))
    claims = Claimed(live_holder(NEWEST), (842,), live_until(40).value)
    two_live(checkout, newest=live_launch(NEWEST, "NEW #842", claims=claims))
    live_logged(checkout, OTHER_LIVE, *LIMIT_ENDS[end], at=NOW - 2 * MINUTE)
    live_logged(checkout, NEWEST, *ENDS[End.OK], at=NOW - MINUTE)
    host = Host(tmp_path / "state" / "shipmill" / "claude", tmp_path / "state" / "shipmill" / "host", free=100)
    hub.calls.clear()

    decision = live_tick(checkout, live_agents(3), host, started=running(), hub=hub)

    assert decision.action is Action.PAUSED
    assert not {"commit", "update"} & set(hub.calls)
    assert tip(hub, 842)[0] == Claim(ClaimNumber(842), live_holder(NEWEST), live_until(40))


@pytest.mark.parametrize("end", [End.LIMIT, End.OK])
def test_s157_2_the_ending_tick_releases_every_claim_of_the_sessions_holder_and_leaves_another_holders(
    checkout: Git, folder: Path, found: Credential, end: End
) -> None:
    hub = FakeHub()
    claimed(hub, 842, OTHER, minutes=40)  # one of gate.json's numbers, taken over by another holder
    claimed(hub, 900, MINE, minutes=40)  # taken by the session itself: not in gate.json's numbers
    claimed(hub, 901, MINE, minutes=-5)  # lapsed: holds nothing, so nothing to release
    hub.commits["f" * 40] = Commit("not a claim", ())
    hub.refs["refs/shipmill/claims/903"] = "f" * 40  # unreadable: left alone
    own = hub.refs["refs/shipmill/claims/900"]
    lapsed = hub.refs["refs/shipmill/claims/901"]
    ended(checkout, found.token, (842,), *ENDS[end])

    decision, _ = tick(checkout, hub, folder, found)

    assert decision.action is (Action.PAUSED if end is End.LIMIT else Action.LAUNCH)
    assert tip(hub, 900) == (Claim(ClaimNumber(900), MINE, Until.at(NOW)), (own,))
    assert tip(hub, 842)[0] == Claim(ClaimNumber(842), OTHER, until(40))
    assert hub.refs["refs/shipmill/claims/901"] == lapsed
    assert hub.refs["refs/shipmill/claims/903"] == "f" * 40
    assert hub.calls.count("matching-refs") == 1  # one read of the claims, the walk's reused


def test_s157_2_a_dry_run_releases_none(checkout: Git, folder: Path, found: Credential) -> None:
    hub = FakeHub()
    claimed(hub, 900, MINE, minutes=40)
    ended(checkout, found.token, (842,), *ENDS[End.LIMIT])

    decision, _ = tick(checkout, hub, folder, found, dry_run=True)

    assert decision.action is Action.PAUSED
    assert not {"commit", "create", "update"} & set(hub.calls)
    assert tip(hub, 900)[0] == Claim(ClaimNumber(900), MINE, until(40))
