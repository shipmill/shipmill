"""#2499 (D-157): at max_sessions 1 a tick whose gate session still runs decides RUNNING from
gate.json and the process before the pre-check, so it reads no pre-check and no hold, and mints
no token unless a claim renewal is due (S-102-9), which reads the claims with the tick's read
token, the cached one while it has 30 minutes left (#2482, D-169), before writing them; a
stalled session still goes through the hold check; and the first tick after the session ended
runs the change check. A fake forge counts the pre-check's reads, each behind the tick's
TickReads as the pre-check reads them, the claims hub is made behind the same TickReads as the
CLI's _gate_claims makes it, and a settle counts the tick's settles"""

import datetime as dt
import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest

from shipmill.agents import AgentsConfig
from shipmill.app import TICK_CACHE, ProductToken, save_product_token
from shipmill.commands.gate import Prechecker
from shipmill.domain.gate.claim import Claim, ClaimNumber, Holder, Until
from shipmill.domain.gate.claim_hub import ClaimsHub
from shipmill.domain.gate.gate_records import Action, End, Reader, ReadsAs
from shipmill.domain.gate.launch import Claimed, Launch, Process
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.forge.tick_read import Settle, TickReads, settle
from shipmill.host.git import Git
from shipmill.host.git import state_dir as gate_state
from shipmill.store.gate_snapshot import SNAPSHOT
from shipmill.store.launches import RECORD, save_launch

from .claims_hub import FakeHub
from .old_tick import Decision, tick_record
from .test_app import APP_ID, FakeSigner, key_file
from .test_gate import NO_PRUNE, FakeClaude, checkout, host
from .test_gate_claims import EARLIER, claimed, headless, replace_claims, tip, until
from .test_gate_ended_hands import ENDS, logged
from .test_gate_headless import PID, STARTED
from .test_gate_precheck import WORKFLOW, Forge, Holds, at
from .test_gate_walk import NOW, ONE, REPO, Source
from .test_tick_read import WITH_APP, TickApi
from .tick_cases import gate

__all__ = ["checkout"]  # the fixture, imported for the tests below

MINE = Holder(f"gate {EARLIER}")
STALLS = replace(headless(), stall_minutes=30)  # a log silent 30 minutes is STALLED (spec 048)


def never(pid: int) -> bool:
    raise AssertionError("a held repo's session is left to a person (D-15)")


@dataclass
class Mints:
    """The tick's settles: settle runs once a tick, at its first GitHub read; with inner, the
    CLI's settle (tick_read.settle), which takes the cached read token or mints one"""

    count: int = 0
    reads: list[TickReads] = field(default_factory=list)
    inner: Settle | None = None

    def settle(self) -> tuple[ReadsAs, str | None]:
        self.count += 1
        return (ReadsAs(Reader.APP), "ghs_tick") if self.inner is None else self.inner()

    def tick(self) -> TickReads:
        found = TickReads(self.settle, {})
        self.reads.append(found)
        return found


def tick(
    git: Git,
    source: Source,
    forge: Forge,
    now: dt.datetime,
    holds: Holds,
    mints: Mints,
    hub: FakeHub,
    running: bool,
    agents: AgentsConfig | None = None,
    stop: Callable[[int], bool] | None = None,
    **seams: Any,
) -> Decision:
    reads = mints.tick()

    def transport(path: str, etag: str | None) -> tuple[int, str | None, str]:
        reads.env()  # as the pre-check does: the first read mints the tick's token
        return forge(path, etag)

    def claims() -> ClaimsHub:
        reads.env()  # as _gate_claims makes it, GhCli(top, env=reads_env()): the first read mints
        return hub

    decision, _, _, _ = gate(
        git,
        REPO,
        lambda: agents or headless(),
        FakeClaude(),
        lambda _: source,
        now,
        holds,
        NO_PRUNE,
        login=host,
        started=lambda pid: STARTED if running else None,
        new_session=lambda: ONE,
        precheck=Prechecker(transport, lambda: (WORKFLOW,), lambda: "main"),
        claims=claims,
        stop=stop,
        **seams,
    )
    return decision


def launched(git: Git, claims_until: int) -> None:
    """gate.json as the first tick's launch left it: a headless session of the gate, launched at
    NOW, the tick whose change check set checked, with its claim on #842, and no live key"""
    last = Launch("f", str(EARLIER), NOW, Process(PID, STARTED), item="NEW #842")
    save_launch(gate_state(git) / RECORD, replace_claims(last, Claimed(MINE, (842,), until(claims_until).value)))


def started_at_now(git: Git, source: Source, forge: Forge, holds: Holds, hub: FakeHub) -> None:
    """The first tick, at NOW: it runs the change check and keeps the pre-check's reads"""
    tick(git, source, forge, NOW, holds, Mints(), hub, running=False)
    assert source.reads[0] == "changes"
    source.reads.clear()
    forge.requests.clear()
    holds.calls = 0


# proves: S-173-17
def test_s103_31_a_running_tick_at_max_sessions_1_makes_no_github_request_and_mints_no_token(checkout: Git) -> None:
    source, forge, holds, mints, hub = Source(), Forge(), Holds(), Mints(), FakeHub()
    started_at_now(checkout, source, forge, holds, hub)
    claimed(hub, 842, MINE, minutes=50)
    launched(checkout, 50)
    forge.head = "h2"  # a move the pre-check would see
    decision = tick(checkout, source, forge, at(20), holds, mints, hub, running=True)
    assert decision.action is Action.RUNNING and decision.reason.startswith(f"session {EARLIER} on NEW #842")
    assert (forge.requests, holds.calls, source.reads, hub.calls, mints.count) == ([], 0, [], [], 0)


# proves: S-173-17
@pytest.mark.parametrize(("left", "minted"), [(50, []), (25, [["demo"]])])
def test_s103_32_a_running_tick_with_a_claim_due_renews_it_with_the_cached_read_token(
    checkout: Git, tmp_path: Path, left: int, minted: list[list[str]]
) -> None:
    """Amended in #2482 (D-169): the renewal reads the claims with the tick's read token, the
    cached one while it has 30 minutes left, so it mints none; one nearer its end mints once"""
    source, forge, holds, hub = Source(), Forge(), Holds(), FakeHub()
    started_at_now(checkout, source, forge, holds, hub)
    (checkout.root / ".github").mkdir()
    (checkout.root / ".github" / "shipmill.toml").write_text(WITH_APP, encoding="utf-8")
    save_product_token(gate_state(checkout) / TICK_CACHE, ProductToken("cached", at(5 + left), (REPO,), APP_ID))
    api = TickApi(now=at(5), answer={"token": "fresh"})
    key = key_file(tmp_path)
    state = gate_state(checkout)
    mints = Mints(inner=settle(checkout.root, REPO, state, key, tmp_path, lambda: at(5), FakeSigner(), api, True))
    claimed(hub, 842, MINE, minutes=20)  # under half of claim_minutes (60) away
    launched(checkout, 20)
    decision = tick(checkout, source, forge, at(5), holds, mints, hub, running=True)
    assert decision.action is Action.RUNNING
    assert tip(hub, 842)[0] == Claim(ClaimNumber(842), MINE, Until.at(at(65)))
    # the claims read with the tick's read token before the renewal writes them
    assert hub.calls[0] == "matching-refs" and "update" in hub.calls and mints.count == 1
    env = mints.reads[-1].env()
    assert api.minted() == minted and env is not None
    assert env["GH_TOKEN"] == ("cached" if not minted else "fresh")
    assert (forge.requests, holds.calls, source.reads) == ([], 0, [])


def test_a_held_repo_with_its_session_stalled_still_reads_held_and_stops_nothing(checkout: Git) -> None:
    """D-157 leaves a stalled session to the hold check, as before it: D-15 leaves a held repo's
    session to a person, so the tick reads HELD from the hold its last change check kept"""
    source, forge, holds, hub = Source(), Forge(), Holds(["#9 freeze"]), FakeHub()
    assert tick(checkout, source, forge, NOW, holds, Mints(), hub, running=False, agents=STALLS).action is Action.HELD
    launched(checkout, 50)
    decision = tick(checkout, source, forge, at(40), holds, Mints(), hub, running=True, agents=STALLS, stop=never)
    assert decision.action is Action.HELD and decision.reason.startswith("held by shipmill-hold #9")


def test_an_unheld_repo_with_its_session_stalled_stops_it_after_the_pre_check(checkout: Git) -> None:
    source, forge, holds, hub, stopped = Source(), Forge(), Holds(), FakeHub(), list[int]()

    def stop(pid: int) -> bool:
        stopped.append(pid)
        return True

    started_at_now(checkout, source, forge, holds, hub)
    launched(checkout, 50)
    decision = tick(checkout, source, forge, at(40), holds, Mints(), hub, running=True, agents=STALLS, stop=stop)
    assert (decision.action, stopped, holds.calls) == (Action.STALLED, [PID], 0)
    assert forge.requests != []  # the pre-check ran, as before D-157


def test_s103_31_a_held_repo_with_its_session_running_reads_running_and_no_hold(checkout: Git) -> None:
    source, forge, holds, mints, hub = Source(), Forge(), Holds(["#9 freeze"]), Mints(), FakeHub()
    tick(checkout, source, forge, NOW, Holds(), Mints(), hub, running=False)  # no hold yet
    launched(checkout, 50)
    decision = tick(checkout, source, forge, at(5), holds, mints, hub, running=True)
    assert decision.action is Action.RUNNING and str(EARLIER) in decision.reason
    assert (holds.calls, mints.count) == (0, 0)


def test_s103_33_the_tick_after_the_session_ended_runs_the_change_check(checkout: Git) -> None:
    source, forge, holds, mints, hub = Source(), Forge(), Holds(), Mints(), FakeHub()
    started_at_now(checkout, source, forge, holds, hub)
    claimed(hub, 842, MINE, minutes=50)
    launched(checkout, 50)
    assert tick(checkout, source, forge, at(10), holds, mints, hub, running=True).action is Action.RUNNING
    logged(checkout, str(EARLIER), *ENDS[End.OK], at=at(12))
    after = Mints()
    tick(checkout, source, forge, at(20), holds, after, hub, running=False)  # every pre-check answer 304
    assert source.reads[0] == "changes" and holds.calls == 1 and after.count == 1
    source.reads.clear()
    assert tick(checkout, source, forge, at(40), holds, Mints(), hub, running=False).action is Action.QUIET
    assert source.reads == []  # once: the change check since the launch has run


def test_a_dry_run_with_walk_lists_the_open_set_while_the_session_runs(checkout: Git) -> None:
    """#3220: a dry run with --walk goes on past RUNNING to spec 141's listing, the running
    session's item held by its live session (S-116-7), and still prints the RUNNING decision a
    real tick stops at; a dry run without --walk stops at RUNNING as D-157 says"""
    issue = Finding("ISSUES", REPO, "NEW #842", True, (), "triage")
    source, forge, holds, hub = Source({6: [issue]}), Forge(), Holds(), FakeHub()
    started_at_now(checkout, source, forge, holds, hub)
    claimed(hub, 842, MINE, minutes=50)
    launched(checkout, 50)
    reading = {"number": 842, "state": "NEW", "note": "", "title": "issue 842", "updated": NOW.isoformat()}
    snapshot = {"flags": ["--trusted-only"], "triage": {"842": reading}}
    (gate_state(checkout) / SNAPSHOT).write_text(json.dumps(snapshot), encoding="utf-8")
    plain = tick(checkout, source, forge, at(20), holds, Mints(), hub, running=True, dry_run=True)
    assert plain.action is Action.RUNNING and plain.listing is None and source.reads == []
    decision = tick(checkout, source, forge, at(20), holds, Mints(), hub, running=True, dry_run=True, walk_now=True)
    assert decision.action is Action.RUNNING and decision.reason.startswith(f"session {EARLIER} on NEW #842")
    record = json.loads(json.dumps(tick_record(decision, None, (), (), True)))
    assert {"schema", "items", "split"} <= set(record) and record["action"] == "RUNNING"
    held = {i["number"]: i for i in record["items"]}[842]
    assert (held["walk"], held["session"]) == ("running", str(EARLIER))


def ran_with(git: Git, source: Source, forge: Forge, hub: FakeHub) -> None:
    """Issues #842 and #843 open, the gate's session running on #842 with its claim on it"""
    claimed(hub, 842, MINE, minutes=50)
    launched(git, 50)
    found = {
        str(n): {"number": n, "state": "NEW", "note": "", "title": f"i{n}", "updated": NOW.isoformat()}
        for n in (842, 843)
    }
    (gate_state(git) / SNAPSHOT).write_text(
        json.dumps({"flags": ["--trusted-only"], "triage": found}), encoding="utf-8"
    )


TWO = [Finding("ISSUES", REPO, f"NEW #{n}", True, (), "triage") for n in (842, 843)]


def test_a_dry_run_with_walk_past_running_hands_nothing_and_renews_no_claim(checkout: Git) -> None:
    """#3220, S-141-1: the listing's decision is the dry run's own, and the item the walk would
    hand next reads due, not hand, since a running session leaves the tick no room"""
    source, forge, holds, hub = Source({6: TWO}), Forge(), Holds(), FakeHub()
    started_at_now(checkout, source, forge, holds, hub)
    ran_with(checkout, source, forge, hub)
    before = tip(hub, 842)
    plain = tick(checkout, source, forge, at(5), holds, Mints(), hub, running=True, dry_run=True)
    decision = tick(checkout, source, forge, at(5), holds, Mints(), hub, running=True, dry_run=True, walk_now=True)
    assert (decision.action, decision.reason, decision.work) == (plain.action, plain.reason, plain.work)
    record = json.loads(json.dumps(tick_record(decision, None, (), (), True)))
    assert [(i["number"], i["walk"]) for i in record["items"]] == [(842, "running"), (843, "due")]
    assert tip(hub, 842) == before  # no claim renewed or released


def test_a_dry_run_with_walk_keeps_a_held_repo_whose_session_runs_running(checkout: Git) -> None:
    """#3220, D-157: a held repo whose session runs reads RUNNING, so the hold the dry run's walk
    meets yields to it, its listing none, as a held repo's dry run lists none"""
    source, forge, hub = Source({6: TWO}), Forge(), FakeHub()
    tick(checkout, source, forge, NOW, Holds(), Mints(), hub, running=False)  # no hold yet
    ran_with(checkout, source, forge, hub)
    holds = Holds(["#9 freeze"])
    plain = tick(checkout, source, forge, at(5), holds, Mints(), hub, running=True, dry_run=True)
    decision = tick(checkout, source, forge, at(5), holds, Mints(), hub, running=True, dry_run=True, walk_now=True)
    assert plain.action is Action.RUNNING and decision.listing is None
    assert (decision.action, decision.reason, decision.work) == (plain.action, plain.reason, plain.work)
