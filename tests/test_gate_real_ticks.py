"""Whole-tick cases for what real gates did and no other test held (spec 173, slice 16): found in two weeks of
gates' own journals, each made up anew here with test data. Each golden record was made by the gate of
v0.417.0, never by the new tick"""

import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill.agents import Mode
from shipmill.autonomy import Autonomy, Hold
from shipmill.domain.gate.change_check import Changes, Pull
from shipmill.domain.gate.gate_records import End, Head, Reader, ReadsAs, Switch
from shipmill.domain.gate.session_launch import Session
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.errors import ReleaseError
from shipmill.forge.tick_read import AS_APP, TickReads
from shipmill.gate import Action, Decision
from shipmill.host.git import Git
from shipmill.roles import resolve
from shipmill.version import Version

from .claims_hub import FakeHub
from .test_gate import FakeClaude
from .test_gate import host as host_login
from .test_gate_catch_up import GATE, Repo, no_prune, repo
from .test_gate_ended_hands import ENDS, prs
from .test_gate_in_flight import answering
from .test_gate_live_launches import MINUTE, Stops, logged
from .test_gate_max_sessions import FIRST, SECOND, ids
from .test_gate_max_sessions import tick as sessions_tick
from .test_gate_not_taken import keep, reading, readings
from .test_gate_pause import token_at
from .test_gate_walk import INCIDENT, NEEDS_PR, NOW, REPO, Source, cfg, graphql_answer
from .test_gate_walk import tick as walk_tick
from .test_sandbox_launch import checkout
from .tick_cases import gate

__all__ = ["checkout", "repo"]  # the fixtures, imported for the tests below

HOUR = dt.timedelta(hours=1)
SHA = "a" * 40
HEADLESS = cfg(Mode.HEADLESS)
WORKING = ENDS[End.OK][:1]  # a log a running session wrote: its init alone
CONNECT = "error connecting to api.github.com: check your internet connection or https://githubstatus.com"
TLS = 'Post "https://api.github.com/graphql": net/http: TLS handshake timeout'
TIMEOUT = 'Get "https://api.github.com/repos/romamo/demo": dial tcp 192.0.2.1:443: i/o timeout'


def alive(pid: int) -> str:
    return "x"


def gone(pid: int) -> None:
    return None


@dataclass
class Failing(Source):
    """A state read whose reads named in broken fail with their error"""

    broken: dict[str, str] = field(default_factory=dict)

    def said(self, read: str) -> None:
        if (error := self.broken.get(read)) is not None:
            self.reads.append(f"{read} failed")
            raise ReleaseError(error)

    def changes(self, since: dt.datetime | None) -> Changes:
        self.said("changes")
        return super().changes(since)

    def tier(self, number: int, changes: Changes) -> list[Finding]:
        self.said(f"tier {number}")
        return super().tier(number, changes)

    def sweep(self, changes: Changes) -> list[Finding]:
        self.said("sweep")
        return super().sweep(changes)


class Unlisted(FakeClaude):
    """Claude Code, whose sessions can't be listed"""

    def sessions(self, workspace: Path, repo: str) -> list[Session]:
        raise ReleaseError("claude agents --json timed out after 60 s")


@dataclass
class Offline(FakeHub):
    """GitHub's refs, out of reach for the calls named in broken"""

    broken: tuple[str, ...] = ()

    def create_commit(self, message: str, parents: Sequence[str]) -> str:
        if "commit" in self.broken:
            raise ReleaseError(f"gh api repos/{REPO}/git/commits failed: {CONNECT}")
        return super().create_commit(message, parents)

    def matching_refs(self, prefix: str) -> list[Any]:
        if "matching-refs" in self.broken:
            raise ReleaseError(f"gh api repos/{REPO}/git/matching-refs failed: {CONNECT}")
        return super().matching_refs(prefix)


def tick(
    git: Git, source: Source, now: dt.datetime = NOW, *, started: Callable[[int], str | None] = alive, **flags: Any
) -> Decision:
    decision, _ = sessions_tick(git, source, flags.pop("agents", HEADLESS), started=started, now=now, **flags)
    return decision


# -- a tick after an ERROR


@pytest.mark.parametrize("after", ["launch", "unchanged", "running", "dead"])
def test_a_tick_after_a_failed_one_goes_on_from_what_the_failed_one_left(checkout: Git, after: str) -> None:
    row = NEEDS_PR
    source = Failing({6: [row]}, signature="same")
    if after != "launch":  # the session the failed tick stands after
        assert tick(checkout, source).action is Action.LAUNCH
    if after == "unchanged":
        logged(checkout, FIRST, *ENDS[End.OK], at=NOW + MINUTE)
    if after == "running":
        logged(checkout, FIRST, *WORKING, at=NOW + 25 * MINUTE)
        with pytest.raises(ReleaseError, match="timed out"):
            tick(checkout, source, NOW + 15 * MINUTE, claude=Unlisted())
    else:
        source.broken, source.signature = {"changes": f"gh api graphql failed: {CONNECT}"}, "moved"
        with pytest.raises(ReleaseError, match="error connecting"):
            tick(checkout, source, NOW + 15 * MINUTE, started=gone)

    source.broken = {}
    decision = tick(
        checkout,
        source,
        NOW + 30 * MINUTE,
        started=alive if after == "running" else gone,
        new_session=ids(SECOND),
    )

    expected = {
        "launch": Action.LAUNCH,
        "unchanged": Action.UNCHANGED,
        "running": Action.RUNNING,
        "dead": Action.SESSION_DEAD,
    }
    assert decision.action is expected[after]


@pytest.mark.parametrize("read", ["tier 6", "sweep"])
def test_a_tick_after_a_failed_tier_or_sweep_reads_it_again(checkout: Git, read: str) -> None:
    source = Failing({6: [NEEDS_PR]}, broken={read: f"gh api graphql failed: {TLS}"})
    with pytest.raises(ReleaseError, match="TLS handshake timeout"):
        tick(checkout, source)
    source.broken = {}
    source.reads.clear()

    assert tick(checkout, source, NOW + 15 * MINUTE).action is Action.LAUNCH
    assert read in source.reads


# -- a read, or a claim's write, fails for want of a network


@pytest.mark.parametrize("error", [CONNECT, TLS, TIMEOUT], ids=["connect", "tls", "timeout"])
@pytest.mark.parametrize("read", ["changes", "tier 3", "sweep"])
def test_a_read_that_fails_for_want_of_a_network_ends_the_tick(checkout: Git, read: str, error: str) -> None:
    source = Failing({6: [NEEDS_PR]}, broken={read: f"gh api graphql failed (exit 1): {error}"})
    claude = FakeClaude()

    with pytest.raises(ReleaseError):
        tick(checkout, source, claude=claude)

    assert not claude.started


@pytest.mark.parametrize("call", ["matching-refs", "commit"])
def test_a_claim_that_fails_for_want_of_a_network_starts_nothing(checkout: Git, call: str) -> None:
    claude = FakeClaude()

    with pytest.raises(ReleaseError, match="error connecting"):
        tick(checkout, Source({6: [NEEDS_PR]}), claude=claude, hub=Offline(broken=(call,)))

    assert not claude.started


def test_a_fetch_that_fails_for_want_of_a_network_ends_the_tick(repo: Repo) -> None:
    git = repo.git(repo.root / GATE)
    git.run("remote", "set-url", "origin", str(repo.root / "gone" / "romamo" / "demo.git"))
    source = Source({6: [NEEDS_PR]})

    with pytest.raises(ReleaseError):
        refreshed(git, source)

    assert source.reads == []


def refreshed(git: Git, source: Source, now: dt.datetime = NOW) -> Decision:
    decision, _, _, _ = gate(
        git,
        REPO,
        lambda: HEADLESS,
        FakeClaude(),
        lambda _: source,
        now,
        Hold,
        no_prune,
        refresh_checkout=True,
        login=host_login,
        started=gone,
        new_session=lambda: FIRST,
    )
    return decision


# -- a running session on something other than a new issue

UNBLOCKED = Finding("ISSUES", REPO, "UNBLOCKED #12", True, (), "triage")
TIERS = {"ISSUES": 6, "PRS_OPEN": 3, "BOT_FAILED": 2, "NOT_PUBLISHED": 2, "BASE_RED": 2, "WORK_BRANCH_STALE": 2}


def of_kind(row: Finding, **found: Any) -> Source:
    """A state read that holds row in the tier that reads its kind, or in the sweep"""
    tier = TIERS.get(row.kind, TIERS.get(row.state))
    return Source(swept=[row], **found) if tier is None else Source({tier: [row]}, **found)


PLAN = Finding("ISSUES", REPO, "PLAN_DUE #13", True, (), "triage")
BOT = Finding("BOT_FAILED", REPO, "run 7", True, (), "watch")


@pytest.mark.parametrize("row", [prs(3, 4, 5), UNBLOCKED, PLAN, BOT], ids=["pulls", "unblocked", "plan", "bot"])
def test_a_running_session_names_its_item_and_renews_its_claims(checkout: Git, row: Finding) -> None:
    hub = FakeHub()
    pulls = {n: Pull(Head(SHA, "SUCCESS"), NOW - HOUR) for n in (3, 4, 5)}
    source = of_kind(row, pulls=pulls)
    assert tick(checkout, source, hub=hub).action is Action.LAUNCH
    logged(checkout, FIRST, *WORKING, at=NOW + 40 * MINUTE)
    hub.calls.clear()

    decision = tick(checkout, source, NOW + 45 * MINUTE, hub=hub)

    assert decision.action is Action.RUNNING and decision.running is not None
    assert decision.running.item == row.brief()
    assert ("update" in hub.calls) is (row is not BOT)


# -- the checkout has tracked changes


def test_a_checkout_with_tracked_changes_ends_the_tick_with_its_fix_until_they_go(repo: Repo) -> None:
    git, source = repo.git(repo.root / GATE), Source({6: [NEEDS_PR]})
    ignored = git.root / ".gitignore"
    kept = ignored.read_text(encoding="utf-8")
    ignored.write_text("changed by hand\n", encoding="utf-8")

    for minutes in (0, 15):
        with pytest.raises(ReleaseError, match="has tracked changes"):
            refreshed(git, source, NOW + minutes * MINUTE)
    assert source.reads == []

    ignored.write_text(kept, encoding="utf-8")
    assert refreshed(git, source, NOW + 30 * MINUTE).action is Action.LAUNCH


# -- from RUNNING to something else


@pytest.mark.parametrize("then", ["unchanged", "stalled", "error", "paused", "dead", "held"])
def test_a_tick_after_running_says_what_became_of_the_session(checkout: Git, tmp_path: Path, then: str) -> None:
    agents = cfg(Mode.HEADLESS, stall_minutes=30)
    source, stops = Failing({6: [NEEDS_PR]}, signature="same"), Stops()
    found = token_at(tmp_path / "token")
    tick(checkout, source, agents=agents, credential=lambda: found, pauses=tmp_path / "pauses")
    logged(checkout, FIRST, *WORKING, at=NOW + 10 * MINUTE)
    assert tick(checkout, source, NOW + 15 * MINUTE, agents=agents).action is Action.RUNNING

    later = NOW + (25 if then == "paused" else 60) * MINUTE
    seen: dict[str, Any] = {"agents": agents, "credential": lambda: found, "pauses": tmp_path / "pauses"}
    flags = seen | {"stop": stops, "new_session": ids(SECOND)}
    end = {"unchanged": End.OK, "paused": End.LIMIT, "held": End.OK}.get(then)
    if end is not None:
        logged(checkout, FIRST, *ENDS[end], at=NOW + 20 * MINUTE)
    if then == "unchanged":
        source.signature = "moved"
    if then == "error":
        source.broken = {"changes": f"gh api graphql failed: {TIMEOUT}"}
        with pytest.raises(ReleaseError, match="i/o timeout"):
            tick(checkout, source, later, started=gone, **flags)
        return
    if then == "held":
        decision = held_tick(checkout, source, later)
    else:
        decision = tick(checkout, source, later, started=alive if then == "stalled" else gone, **flags)

    expected = {
        "unchanged": Action.UNCHANGED,
        "stalled": Action.STALLED,
        "paused": Action.PAUSED,
        "dead": Action.SESSION_DEAD,
        "held": Action.HELD,
    }
    assert decision.action is expected[then]


def held_tick(git: Git, source: Source, now: dt.datetime) -> Decision:
    decision, _, _, _ = gate(
        git,
        REPO,
        lambda: HEADLESS,
        FakeClaude(),
        lambda _: source,
        now,
        lambda: Hold(("#50 Payments are down",)),
        no_prune,
        login=host_login,
        started=gone,
    )
    return decision


def test_a_dead_sessions_item_starts_again_and_the_next_tick_says_running(checkout: Git) -> None:
    source, claude = Source({6: [NEEDS_PR]}), FakeClaude()
    tick(checkout, source, claude=claude)
    first, claude.pid = claude.pid, claude.pid + 1

    def started(pid: int) -> str | None:
        return None if pid == first else "x"

    dead = tick(checkout, source, NOW + 15 * MINUTE, started=started, claude=claude, new_session=ids(SECOND))
    assert dead.action is Action.SESSION_DEAD and len(claude.started) == 2
    logged(checkout, SECOND, *WORKING, at=NOW + 29 * MINUTE)

    running = tick(checkout, source, NOW + 30 * MINUTE, started=started, claude=claude)

    assert running.action is Action.RUNNING and running.running is not None
    assert running.running.session == str(SECOND)


# -- a claim's ref moved under the tick


def test_a_renewal_whose_ref_another_writer_moved_ends_as_the_claims_rule_says(checkout: Git) -> None:
    hub, source = FakeHub(), Source({6: [NEEDS_PR]})
    tick(checkout, source, hub=hub)
    logged(checkout, FIRST, *WORKING, at=NOW + 40 * MINUTE)
    hub.race = hub.create_commit("another writer's claim", ())
    hub.calls.clear()

    decision = tick(checkout, source, NOW + 45 * MINUTE, hub=hub)

    assert decision.action is Action.RUNNING and "update" in hub.calls


# -- the App can't be reached


def test_with_the_app_out_of_reach_the_tick_reads_as_the_host_and_the_next_as_the_app(checkout: Git) -> None:
    source = Source({6: [NEEDS_PR]}, signature="same")
    why = ReadsAs(Reader.HOST, "GET /app: <urlopen error [Errno 8] nodename nor servname provided, or not known>")
    for minutes, identity in ((0, why), (15, AS_APP)):

        def settled(found: ReadsAs = identity) -> tuple[ReadsAs, str | None]:
            return found, None if found is why else "not-a-token"

        reads = TickReads(settled)

        def changes(_: object, reads: TickReads = reads) -> Source:
            reads.env()
            return source

        decision, _, _, _ = gate(
            checkout,
            REPO,
            lambda: HEADLESS,
            FakeClaude(),
            changes,
            NOW + minutes * MINUTE,
            Hold,
            no_prune,
            login=host_login,
            started=gone,
            new_session=lambda: FIRST if minutes == 0 else SECOND,  # noqa: B023
            reads=reads,
        )
        assert decision.reads_as == identity


# -- launches of the kinds no other case starts

ISSUE_STATES = (
    "LEGACY",
    "REVISIT",
    "SUSPECT_CLOSE",
    "MARKER_MALFORMED",
    "UNREAD",
    "VERIFY_CLOSED",
    "HOLD_UNLINKED",
)
KINDS = [
    *(Finding("ISSUES", REPO, f"{state} #21", True, (), "triage") for state in ISSUE_STATES),
    *(
        Finding(state, REPO, detail, True, (), "watch")
        for state, detail in (
            ("UPSTREAM_DUE", "#22 romamo/lib#5"),
            ("FEEDBACK_DUE", "2 discussions"),
            ("NOT_PUBLISHED", "v1.2.0"),
            ("BASE_RED", "main at aaaaaaa"),
            ("DIRECTION_PENDING", "#23"),
            ("WORK_BRANCH_STALE", "claude/old"),
        )
    ),
]


@pytest.mark.parametrize("row", KINDS, ids=lambda row: row.brief().split(" #")[0])
def test_each_kind_real_gates_launched_on_is_walked_to_its_launch(checkout: Git, row: Finding) -> None:
    claude = FakeClaude()
    decision = tick(checkout, of_kind(row), claude=claude, hub=FakeHub())
    assert decision.action is Action.LAUNCH and decision.work == (row,) and len(claude.started) == 1


@pytest.mark.parametrize("land", [Autonomy.ACT, Autonomy.PROPOSE, Autonomy.OBSERVE])
def test_an_agents_draft_starts_a_session_as_the_landing_level_allows(checkout: Git, land: Autonomy) -> None:
    row = Finding("AGENT_DRAFT", REPO, "#7", False, ((7, SHA),), "land")
    source = Source({3: [row]}, pulls={7: Pull(Head(SHA, "SUCCESS"), NOW - HOUR)})
    decision = tick(checkout, source, agents=cfg(Mode.HEADLESS, land), hub=FakeHub())
    assert decision.action is (Action.QUIET if land is Autonomy.OBSERVE else Action.LAUNCH)


# -- the waiting line and the counts by state


def test_every_state_an_open_issue_can_wait_in_is_counted(checkout: Git) -> None:
    states = ("TRIAGED", "UPSTREAM", "UPSTREAM_UNOWNED", "LEGACY", "REVISIT", "UNTRUSTED", "NEEDS_DECISION", "BLOCKED")
    keep(checkout, readings(*(reading(30 + i, state) for i, state in enumerate(states))), NOW)

    decision = walk_tick(checkout, Source(), agents=cfg(land=Autonomy.OBSERVE), roles=resolve)

    assert decision.action is Action.QUIET and "; waiting: " in decision.reason


# -- the version switch failed


@pytest.mark.parametrize(
    "error",
    [
        "uvx shipmill==9000.1.0 --version failed (exit 1): No solution found when resolving tool dependencies",
        "uvx shipmill==9000.1.0 --version didn't answer within 30 s",
    ],
    ids=["no such version", "no answer"],
)
def test_a_switch_that_failed_is_recorded_and_the_tick_runs_on(checkout: Git, error: str) -> None:
    switched = Switch(Version.parse("9000.0.0"), Version.parse("9000.1.0"), error)
    decision = walk_tick(checkout, Source({1: [INCIDENT]}), switched=switched)
    assert decision.action is Action.LAUNCH and decision.switched == switched


# -- the last landed pull request, days ago


def test_a_quiet_line_says_the_last_landing_in_days(checkout: Git) -> None:
    answer = graphql_answer(landed=[(770, "2026-10-22T09:00:00Z")])
    assert "last landed #770 5 days ago" in walk_tick(checkout, answering(answer)).reason
