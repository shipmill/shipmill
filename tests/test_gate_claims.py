"""Spec 102: the gate honours other holders' claims in its walk, claims each subject before it
launches, renews its session's claims while it works, and releases them once it ended. GitHub's
claim refs are test_claims.py's FakeHub, in memory"""

import datetime as dt
import json
import subprocess
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.agents import AgentsConfig, Mode
from shipmill.autonomy import Hold
from shipmill.claims import (
    HOLDER_ENV,
    Claim,
    ClaimNumber,
    Holder,
    Until,
    claim,
    read_claims,
    take,
)
from shipmill.errors import ReleaseError
from shipmill.findings import Finding
from shipmill.gate import RECORD, Action, Claimed, Decision, Launch, Process, gate, load_launch, save_launch, state_dir
from shipmill.github import RefTip
from shipmill.gitrepo import Git
from shipmill.walk import CURSOR, HANDED, SWEEP, Cursor, End, Hand, Handed, Swept

from .test_claims import Commit, FakeHub
from .test_gate import NO_PRUNE, FakeClaude, bg, checkout, host
from .test_gate_ended_hands import ENDS, logged
from .test_gate_headless import PID, STARTED
from .test_gate_walk import INCIDENT, LAND_DUE, NOW, ONE, REPO, Source, cfg
from .test_github_claims import Repo, endpoint
from .test_state_from_labels import Listed4, item, listing

__all__ = ["checkout"]  # the fixture, imported for the tests below

GATE = f"gate {ONE}"  # the holder a launch here claims as
OTHER = Holder("8d6e3a1b-2c4f-4e5d-9a7b-0c1d2e3f4a5b")  # a session started by hand
EARLIER = uuid.UUID("22222222-2222-4222-8222-222222222222")  # the gate's last session


def issue(*numbers: int, state: str = "NEW") -> Finding:
    return Finding("ISSUES", REPO, " ".join([state, *(f"#{n}" for n in numbers)]), True, (), "triage")


def until(minutes: int) -> Until:
    return Until.at(NOW + dt.timedelta(minutes=minutes))


def claimed(hub: FakeHub, number: int, holder: Holder = OTHER, minutes: int = 30) -> None:
    """A claim on number already on GitHub, its writes left out of hub.calls"""
    take(hub, Claim(ClaimNumber(number), holder, until(minutes)))
    hub.calls.clear()


def tip(hub: FakeHub, number: int) -> tuple[Claim | None, tuple[str, ...]]:
    """The claim on number and its commit's parents"""
    sha = hub.refs[f"refs/shipmill/claims/{number}"]
    return Claim.parse(hub.commits[sha].message), hub.commits[sha].parents


def headless(claim_minutes: int = 60) -> AgentsConfig:
    return cfg(Mode.HEADLESS, claim_minutes=claim_minutes)


def run(
    git: Git,
    source: Source,
    hub: FakeHub | None,
    *,
    now: dt.datetime = NOW,
    agents: AgentsConfig | None = None,
    claude: FakeClaude | None = None,
    started: Callable[[int], str | None] = lambda pid: None,
    dry_run: bool = False,
) -> Decision:
    decision, _, _, _ = gate(
        git,
        REPO,
        lambda: agents or headless(),
        claude or FakeClaude(),
        lambda _: source,
        now,
        Hold,
        NO_PRUNE,
        dry_run=dry_run,
        login=host,
        started=started,
        new_session=lambda: ONE,
        claims=None if hub is None else (lambda: hub),
    )
    return decision


def second(tmp_path: Path) -> Git:
    """Another gate's checkout of the same repo, on another host"""
    root = tmp_path / "other" / "demo"
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    git = Git(root)
    git.run("remote", "add", "origin", "https://github.com/romamo/demo.git")
    return git


@dataclass
class Raced(FakeHub):
    """GitHub as a gate saw it when its walk read the claims: seen, the refs then, while its
    writes meet the refs as they are now"""

    seen: list[RefTip] = field(default_factory=list)

    def matching_refs(self, prefix: str) -> list[RefTip]:
        self.calls.append("matching-refs")
        return list(self.seen)


# -- S-102-3: of two gates on one tick, exactly one starts a session


def test_s102_3_of_two_gates_that_read_no_claim_only_the_first_to_create_the_ref_launches(
    checkout: Git, tmp_path: Path
) -> None:
    hub = Raced()
    first, other = FakeClaude(), FakeClaude()
    assert run(checkout, Source({6: [issue(842)]}), hub, claude=first).action is Action.LAUNCH
    assert len(first.started) == 1
    hub.calls.clear()

    late = second(tmp_path)
    decision = run(late, Source({6: [issue(842)]}), hub, claude=other)

    assert hub.calls == ["matching-refs", "commit", "create"]  # read no claim, then the create got 422
    assert (decision.action, decision.reason) == (
        Action.QUIET,
        "#842 claimed by another holder meanwhile; the next tick walks again",
    )
    assert decision.work == () and not other.started and not other.stopped
    assert not (state_dir(late) / CURSOR).exists() and not (state_dir(late) / HANDED).exists()
    assert tip(hub, 842)[0] == Claim(ClaimNumber(842), Holder(GATE), until(60))  # the first gate's


def test_s102_3_a_subject_claimed_meanwhile_is_cut_and_the_rest_launch(checkout: Git) -> None:
    hub = Raced()
    claimed(hub, 842)  # written after the walk's read, which saw no claim
    claude = FakeClaude()

    decision = run(checkout, Source({6: [issue(842, 900)]}), hub, claude=claude)

    assert (decision.action, decision.work, decision.subjects) == (Action.LAUNCH, (issue(900),), (900,))
    assert list(json.loads((state_dir(checkout) / HANDED).read_text())) == ["ISSUES NEW #900"]
    assert tip(hub, 842)[0] == Claim(ClaimNumber(842), OTHER, until(30))  # the other holder's, untouched
    launch = load_launch(state_dir(checkout) / RECORD)
    assert launch is not None and launch.claims == Claimed(Holder(GATE), (900,), until(60).value)


# -- S-102-4, S-102-5: another holder's live claim takes its subject


def test_s102_4_a_subject_another_holder_claims_is_cut_from_the_item(checkout: Git) -> None:
    hub = FakeHub()
    claimed(hub, 842)
    claude = FakeClaude()

    decision = run(checkout, Source({6: [issue(842, 900)]}), hub, claude=claude)

    assert (decision.action, decision.work, decision.subjects) == (Action.LAUNCH, (issue(900),), (900,))
    assert "#842" not in claude.started[0][1]
    assert set(hub.refs) == {"refs/shipmill/claims/842", "refs/shipmill/claims/900"}
    assert tip(hub, 842)[0] == Claim(ClaimNumber(842), OTHER, until(30))  # untouched


def test_s102_4_with_every_subject_claimed_the_tick_is_unchanged_naming_the_first_claim(checkout: Git) -> None:
    hub = FakeHub()
    claimed(hub, 842)
    claude = FakeClaude()

    decision = run(checkout, Source({4: [issue(842, state="DECIDED")], 6: [issue(842)]}), hub, claude=claude)

    assert decision.action is Action.UNCHANGED and not claude.started
    assert decision.reason.startswith(
        f"every item was taken; the first, ISSUES DECIDED #842, is claimed by {OTHER} until {until(30)}; read tiers"
    )
    assert hub.calls == ["matching-refs", "messages"]  # read once for the walk, written never
    assert json.loads((state_dir(checkout) / HANDED).read_text()) == {}


def test_s102_4_the_gates_own_last_sessions_claim_is_never_another_holders(checkout: Git) -> None:
    hub = FakeHub()
    mine = Holder(f"gate {EARLIER}")
    claimed(hub, 842, mine)
    last = Launch("f", str(EARLIER), NOW - dt.timedelta(hours=2), Process(PID, STARTED))
    save_launch(state_dir(checkout) / RECORD, replace_claims(last, Claimed(mine, (842,), until(30).value)))
    logged(checkout, str(EARLIER), *ENDS[End.OK], at=NOW - dt.timedelta(minutes=2))

    decision = run(checkout, Source({6: [issue(842)]}), hub, dry_run=True)  # a dry run releases nothing

    assert decision.action is Action.LAUNCH
    assert not {"commit", "create", "update"} & set(hub.calls)


def replace_claims(launch: Launch, claims: Claimed) -> Launch:
    return Launch(
        launch.fingerprint,
        launch.session,
        launch.at,
        launch.process,
        launch.deaths,
        launch.item,
        launch.stopped,
        launch.credential,
        launch.sandboxed,
        claims,
    )


def test_s102_5_a_claim_shipmill_claim_wrote_keeps_the_gate_from_handing_its_issue(checkout: Git) -> None:
    hub = FakeHub()
    by_hand = claim(hub, Claim(ClaimNumber(842), OTHER, until(60)), NOW)  # `shipmill claim 842`
    assert by_hand.code == 0
    hub.calls.clear()
    claude = FakeClaude()

    decision = run(checkout, Source({6: [issue(842)]}), hub, claude=claude)

    assert decision.action is Action.UNCHANGED and not claude.started
    assert f"is claimed by {OTHER} until {until(60)}" in decision.reason


def test_s102_4_the_land_windows_head_another_holder_claims_is_taken_until_the_claim_lapses(checkout: Git) -> None:
    """#3383: LAND_DUE names its pull request by its subject alone, and is held as any subject is"""
    hub = FakeHub()
    claimed(hub, 5)
    claude = FakeClaude()

    decision = run(checkout, Source({3: [LAND_DUE]}), hub, claude=claude)

    assert decision.action is Action.UNCHANGED and not claude.started
    assert decision.reason.startswith(
        f"every item was taken; the first, LAND_DUE #5, is claimed by {OTHER} until {until(30)}; read tiers"
    )
    cursor = Cursor.load(state_dir(checkout) / CURSOR)
    assert cursor is not None and cursor.claims_until == until(30).value  # S-102-7: its lapse is a change


# -- S-102-6: a lapsed claim holds nothing


def test_s102_6_a_lapsed_claims_subject_is_handed_and_taken_over_on_the_lapsed_commit(checkout: Git) -> None:
    hub = FakeHub()
    claimed(hub, 842, minutes=-1)
    lapsed = hub.refs["refs/shipmill/claims/842"]
    claude = FakeClaude()

    decision = run(checkout, Source({6: [issue(842)]}), hub, claude=claude)

    assert decision.action is Action.LAUNCH and len(claude.started) == 1
    found, parents = tip(hub, 842)
    assert found == Claim(ClaimNumber(842), Holder(GATE), until(60))
    assert parents == (lapsed,)
    assert hub.calls == ["matching-refs", "messages", "commit", "update"]


# -- S-102-7: cursor.json's claims_until


def test_s102_7_the_cursor_records_claims_until_and_a_tick_at_it_walks_again(checkout: Git) -> None:
    hub = FakeHub()
    claimed(hub, 842, minutes=30)
    claimed(hub, 900, minutes=45)
    source = Source({6: [issue(842), issue(900, state="NEEDS_PR")]})

    assert run(checkout, source, hub).action is Action.UNCHANGED
    cursor = Cursor.load(state_dir(checkout) / CURSOR)
    assert cursor is not None and cursor.claims_until == until(30).value  # the earliest of the two
    assert json.loads((state_dir(checkout) / CURSOR).read_text())["claims_until"] == until(30).value.isoformat()

    source.reads.clear()
    before = run(checkout, source, hub, now=NOW + dt.timedelta(minutes=29))
    assert before.action is Action.QUIET and before.reason.startswith("no change since")
    assert source.reads == ["changes"]

    claude = FakeClaude()
    at = run(checkout, source, hub, now=NOW + dt.timedelta(minutes=30), claude=claude)
    assert at.action is Action.LAUNCH and at.work == (issue(842),)
    assert "tier 6" in source.reads


def test_s102_7_a_cursor_without_claims_until_loads_and_saves_as_before(checkout: Git) -> None:
    path = state_dir(checkout) / CURSOR
    Cursor(NOW, "sig").save(path)
    assert json.loads(path.read_text()) == {"at": NOW.isoformat(), "signature": "sig"}
    assert Cursor.load(path) == Cursor(NOW, "sig")


# -- S-102-8: a launch claims its subjects first, and its session's env names the holder


def test_s102_8_a_land_due_launch_claims_its_pull_request_and_a_lost_race_starts_nothing(
    checkout: Git, tmp_path: Path
) -> None:
    hub, claude = Raced(), FakeClaude()

    assert run(checkout, Source({3: [LAND_DUE]}), hub, claude=claude).action is Action.LAUNCH

    assert "refs/shipmill/claims/5" in hub.refs
    assert tip(hub, 5)[0] == Claim(ClaimNumber(5), Holder(GATE), until(60))
    (env,) = claude.envs
    assert env is not None and env[HOLDER_ENV] == GATE
    late, other = second(tmp_path), FakeClaude()
    decision = run(late, Source({3: [LAND_DUE]}), hub, claude=other)
    assert (decision.action, decision.reason) == (
        Action.QUIET,
        "#5 claimed by another holder meanwhile; the next tick walks again",
    )
    assert not other.started


def test_s102_8_a_launch_claims_each_subject_as_gate_session_and_the_env_carries_the_holder(checkout: Git) -> None:
    hub = FakeHub()
    claude = FakeClaude()

    decision = run(checkout, Source({6: [issue(842, 900)]}), hub, agents=headless(claim_minutes=90), claude=claude)

    assert decision.action is Action.LAUNCH
    for n in (842, 900):
        assert tip(hub, n) == (Claim(ClaimNumber(n), Holder(GATE), until(90)), ())
    (env,) = claude.envs
    assert env is not None and env[HOLDER_ENV] == GATE
    launch = load_launch(state_dir(checkout) / RECORD)
    assert launch is not None and launch.claims == Claimed(Holder(GATE), (842, 900), until(90).value)


def test_s102_8_an_interactive_launch_claims_too_its_holder_an_id_of_the_gates(checkout: Git) -> None:
    hub = FakeHub()
    claude = FakeClaude()

    decision = run(checkout, Source({6: [issue(842)]}), hub, agents=cfg(), claude=claude)

    assert decision.action is Action.LAUNCH and len(claude.launched) == 1
    assert claude.envs == [{HOLDER_ENV: GATE}]
    assert tip(hub, 842)[0] == Claim(ClaimNumber(842), Holder(GATE), until(60))


def test_s102_8_a_dry_run_reads_the_claims_and_writes_none(checkout: Git) -> None:
    hub = FakeHub()
    claimed(hub, 900)
    claude = FakeClaude()

    decision = run(checkout, Source({6: [issue(842, 900)]}), hub, claude=claude, dry_run=True)

    assert (decision.action, decision.subjects) == (Action.LAUNCH, (842,))
    assert hub.calls == ["matching-refs", "messages"]
    assert set(hub.refs) == {"refs/shipmill/claims/900"} and not claude.started


def test_s102_8_an_item_without_subjects_claims_nothing(checkout: Git) -> None:
    hub = FakeHub()
    claude = FakeClaude()

    assert run(checkout, Source({1: [INCIDENT]}), hub, claude=claude).action is Action.LAUNCH
    assert hub.calls == [] and claude.envs == [None]


# -- S-102-9: renewal while the session works, release once it ended


def working(git: Git, claims: Claimed) -> None:
    """gate.json naming a headless session of the gate, launched 10 minutes ago, with claims"""
    last = Launch("f", str(EARLIER), NOW - dt.timedelta(minutes=10), Process(PID, STARTED), item="NEW #842")
    save_launch(state_dir(git) / RECORD, replace_claims(last, claims))


def test_s102_9_a_still_working_tick_renews_the_claims_less_than_half_the_lease_away(checkout: Git) -> None:
    hub = FakeHub()
    mine = Holder(f"gate {EARLIER}")
    claimed(hub, 842, mine, minutes=20)
    claimed(hub, 900, mine, minutes=50)  # renewed by the session's own `shipmill claim` since
    old = hub.refs["refs/shipmill/claims/842"]
    working(checkout, Claimed(mine, (842, 900), until(20).value))

    decision = run(checkout, Source(), hub, started=lambda pid: STARTED)

    assert decision.action is Action.RUNNING
    assert tip(hub, 842) == (Claim(ClaimNumber(842), mine, until(60)), (old,))
    assert tip(hub, 900)[0] == Claim(ClaimNumber(900), mine, until(50))  # further out: left
    launch = load_launch(state_dir(checkout) / RECORD)
    assert launch is not None and launch.claims == Claimed(mine, (842, 900), until(60).value)


def test_s102_9_a_still_working_tick_with_the_claims_far_from_their_until_reads_nothing(checkout: Git) -> None:
    hub = FakeHub()
    mine = Holder(f"gate {EARLIER}")
    claimed(hub, 842, mine, minutes=31)
    working(checkout, Claimed(mine, (842,), until(31).value))

    assert run(checkout, Source(), hub, started=lambda pid: STARTED).action is Action.RUNNING
    assert run(checkout, Source(), hub, started=lambda pid: STARTED, dry_run=True).action is Action.RUNNING
    assert hub.calls == []


def test_s102_9_an_interactive_tick_whose_session_claude_lists_as_running_renews_too(checkout: Git) -> None:
    hub = FakeHub()
    mine = Holder(f"gate {EARLIER}")
    claimed(hub, 842, mine, minutes=20)
    last = Launch("f", "a", NOW - dt.timedelta(minutes=10), None, item="NEW #842")
    save_launch(state_dir(checkout) / RECORD, replace_claims(last, Claimed(mine, (842,), until(20).value)))

    decision = run(checkout, Source(), hub, agents=cfg(), claude=FakeClaude([bg("a", "busy", "working")]))

    assert decision.action is Action.RUNNING
    assert tip(hub, 842)[0] == Claim(ClaimNumber(842), mine, until(60))
    launch = load_launch(state_dir(checkout) / RECORD)
    assert launch is not None and launch.claims == Claimed(mine, (842,), until(60).value)


def test_s102_4_a_subject_a_claim_takes_loses_its_past_retry_hand(checkout: Git) -> None:
    """Accepted on #2144: another holder works it now, so its old hand, error back-off with it,
    leaves handed.json, and only the claim's lapse is a change"""
    hub = FakeHub()
    claimed(hub, 842)
    key = "ISSUES NEW #842"
    old = Hand(str(EARLIER), NOW - dt.timedelta(days=3), ended=End.ERROR, errors=1, until=NOW - dt.timedelta(days=1))
    Handed({key: old}).save(state_dir(checkout) / HANDED)

    decision = run(checkout, Source({6: [issue(842)]}), hub)

    assert decision.action is Action.UNCHANGED
    assert key not in json.loads((state_dir(checkout) / HANDED).read_text())


def test_s102_9_the_tick_that_records_the_sessions_end_releases_its_claims(checkout: Git) -> None:
    hub = FakeHub()
    mine = Holder(f"gate {EARLIER}")
    claimed(hub, 842, mine, minutes=40)
    claimed(hub, 900, minutes=40)  # another holder's: left alone
    held = hub.refs["refs/shipmill/claims/842"]
    working(checkout, Claimed(mine, (842,), until(40).value))
    logged(checkout, str(EARLIER), *ENDS[End.OK], at=NOW - dt.timedelta(minutes=2))

    decision = run(checkout, Source(), hub)  # its process is gone

    assert decision.action is Action.QUIET
    assert tip(hub, 842) == (Claim(ClaimNumber(842), mine, Until.at(NOW)), (held,))  # lapses at once
    assert tip(hub, 900)[0] == Claim(ClaimNumber(900), OTHER, until(40))
    launch = load_launch(state_dir(checkout) / RECORD)
    assert launch is not None and launch.claims is None
    assert "claims" not in json.loads((state_dir(checkout) / RECORD).read_text())
    hub.calls.clear()
    run(checkout, Source(), hub, now=NOW + dt.timedelta(minutes=1))
    assert "update" not in hub.calls  # released once


def test_s102_9_gate_json_refuses_malformed_claims(checkout: Git) -> None:
    path = state_dir(checkout) / RECORD
    working(checkout, Claimed(Holder(GATE), (842,), until(30).value))
    data = json.loads(path.read_text())
    for bad in (
        {"holder": GATE, "numbers": [], "until": NOW.isoformat()},  # no number
        {"holder": " x", "numbers": [1], "until": NOW.isoformat()},  # no holder
        {"holder": GATE, "numbers": [1], "until": (NOW + dt.timedelta(seconds=5)).isoformat()},  # not to the minute
        {"holder": GATE, "numbers": [1]},
    ):
        path.write_text(json.dumps(data | {"claims": bad}), encoding="utf-8")
        with pytest.raises(ReleaseError, match="malformed"):
            load_launch(path)


# -- S-102-10: reads only when an item has subjects, and how


def test_s102_10_a_walk_that_meets_no_item_with_subjects_reads_no_claims(checkout: Git) -> None:
    hub = FakeHub()
    claimed(hub, 842)
    assert run(checkout, Source({1: [INCIDENT]}), hub).action is Action.LAUNCH
    run(checkout, Source({}, signature="next"), hub, now=NOW + dt.timedelta(minutes=15))
    assert hub.calls == []


def test_s102_10_a_walk_reads_the_claims_once_however_many_items_have_subjects(checkout: Git) -> None:
    hub = FakeHub()
    for n in (4, 5, 7):
        claimed(hub, n)
    source = Source({4: [issue(4, state="DECIDED")], 6: [issue(5), issue(7, state="NEEDS_PR")]})
    assert run(checkout, source, hub).action is Action.UNCHANGED
    assert hub.calls == ["matching-refs", "messages"]


def test_s102_10_the_claims_read_is_one_paged_rest_list_and_a_graphql_query_per_100(tmp_path: Path) -> None:
    repo = Repo(tmp_path)
    commits = {}
    refs = {}
    for n in range(1, 102):
        sha = f"{n:040x}"
        commits[sha] = {"message": Claim(ClaimNumber(n), OTHER, until(30)).message}
        refs[f"refs/shipmill/claims/{n}"] = sha
    repo.state({"refs": refs, "commits": commits})

    reads = read_claims(repo.hub)

    assert len(reads) == 101 and all(r.claim is not None for r in reads)
    calls = repo.calls()
    assert [endpoint(c) for c in calls] == ["git/matching-refs/shipmill/claims/", "graphql query", "graphql query"]
    assert "--paginate" in calls[0]["args"]


# -- the CLI's factory gives None where the repo has no writer of claims (D-54)


def test_s102_8_a_factory_that_gives_no_hub_reads_and_writes_no_claim(checkout: Git) -> None:
    """`shipmill gate` on a repo with no App and no host identity: no writer of claims, so the
    tick launches as before spec 102, its session's env carrying no holder"""
    asked: list[str] = []

    def no_writer() -> None:
        asked.append("asked")

    claude = FakeClaude()
    decision, _, _, _ = gate(
        checkout,
        REPO,
        headless,
        claude,
        lambda _: Source({6: [issue(842)]}),
        NOW,
        Hold,
        NO_PRUNE,
        login=host,
        new_session=lambda: ONE,
        claims=no_writer,
    )

    assert decision.action is Action.LAUNCH and len(claude.started) == 1 and asked == ["asked"]
    (env,) = claude.envs
    assert env is None or HOLDER_ENV not in env
    launch = load_launch(state_dir(checkout) / RECORD)
    assert launch is not None and launch.claims is None


# -- S-102-18: a sweep deletes the lapsed claims of closed items


CLOSED_LAPSED = "refs/shipmill/claims/10"
KEPT = {f"refs/shipmill/claims/{n}" for n in (11, 12, 13, 14)}


def five_claims(hub: FakeHub) -> None:
    """#10 lapsed and closed, #11 lapsed and open, #12 live and open, #13 unreadable and closed,
    #14 live and closed; its writes left out of hub.calls"""
    claimed(hub, 10, minutes=-5)
    claimed(hub, 11, minutes=-5)
    claimed(hub, 12)
    claimed(hub, 14)
    hub.commits["a" * 40] = Commit("not a claim", ())
    hub.refs["refs/shipmill/claims/13"] = "a" * 40


def open_items() -> Listed4:
    """Tier 6 hands #12, which another holder's live claim takes; #11 and #12 are open"""
    return Listed4({6: [issue(12)]}, listed=listing(item(11), item(12)))


def swept(git: Git) -> Swept:
    found = Swept.load(state_dir(git) / SWEEP)
    assert found is not None
    return found


def test_s102_18_a_sweep_deletes_the_lapsed_claims_of_closed_items_and_keeps_the_rest(checkout: Git) -> None:
    hub = FakeHub()
    five_claims(hub)
    source = open_items()

    decision = run(checkout, source, hub)  # no sweep.json: the sweep is due

    assert decision.action is Action.UNCHANGED and decision.walk is not None and decision.walk.sweep
    assert set(hub.refs) == KEPT
    assert hub.calls == ["matching-refs", "messages", "delete"]  # the walk's one claims read, then the delete
    assert source.reads.count("list") == 1  # the walk's own list read, nothing more
    assert swept(checkout).claims == "deleted 1 of 1 lapsed claim of closed items"


def test_s102_18_a_tick_that_doesnt_sweep_deletes_no_claim(checkout: Git) -> None:
    hub = FakeHub()
    five_claims(hub)
    Swept(NOW, (), None).save(state_dir(checkout) / SWEEP)  # swept this minute: none is due
    source = open_items()

    decision = run(checkout, source, hub)

    assert decision.walk is not None and not decision.walk.sweep and "sweep" not in source.reads
    assert hub.calls == ["matching-refs", "messages"] and CLOSED_LAPSED in hub.refs


def test_s102_18_a_dry_run_sweep_deletes_no_claim(checkout: Git) -> None:
    hub = FakeHub()
    five_claims(hub)

    decision = run(checkout, open_items(), hub, dry_run=True)

    assert decision.walk is not None and decision.walk.sweep
    assert hub.calls == ["matching-refs", "messages"] and CLOSED_LAPSED in hub.refs


def test_s102_18_a_sweep_whose_walk_reads_no_claims_reads_none_to_delete(checkout: Git) -> None:
    hub = FakeHub()
    five_claims(hub)
    source = Listed4({1: [INCIDENT]}, listed=listing(item(11), item(12)))

    decision = run(checkout, source, hub)

    assert decision.action is Action.LAUNCH and decision.walk is not None and decision.walk.sweep
    assert hub.calls == [] and CLOSED_LAPSED in hub.refs
    assert swept(checkout).claims is None


def test_s102_18_a_failed_delete_is_a_line_in_sweep_json_and_fails_nothing(checkout: Git) -> None:
    hub = FakeHub(delete_refused=frozenset({CLOSED_LAPSED}))
    five_claims(hub)

    decision = run(checkout, open_items(), hub)

    assert decision.action is Action.UNCHANGED
    assert CLOSED_LAPSED in hub.refs
    line = swept(checkout).claims
    assert line is not None and line.startswith(
        f"deleted 0 of 1 lapsed claim of closed items; not deleted: #10: updateRefs deleting {CLOSED_LAPSED} failed"
    )


def test_s102_18_a_repo_with_no_writer_of_claims_deletes_none(checkout: Git) -> None:
    hub = FakeHub()
    five_claims(hub)

    decision, _, _, _ = gate(
        checkout,
        REPO,
        headless,
        FakeClaude(),
        lambda _: open_items(),
        NOW,
        Hold,
        NO_PRUNE,
        login=host,
        new_session=lambda: ONE,
        claims=lambda: None,
    )

    assert decision.walk is not None and decision.walk.sweep
    assert hub.calls == [] and CLOSED_LAPSED in hub.refs
    assert swept(checkout).claims is None
