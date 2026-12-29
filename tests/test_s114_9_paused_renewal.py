"""D-238 (#3666): a tick whose GitHub bucket is paused (a holding github_limit pause, the bucket at its tick reserve,
or GitHub's outage) still renews its working sessions' claims as S-102-9 says, at the write's reserve, then ends
PAUSED as S-114-9 says, with no pre-check read, no hold read and no walk"""

import datetime as dt
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from shipmill.commands.gate import Machine
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.claim_hub import RefTip
from shipmill.domain.gate.gate_records import Action, Reader, ReadsAs
from shipmill.domain.gate.launch import Launch, Launches
from shipmill.forge.budget import PRIORITY_ENV, REFUSED_EXIT, SHIMS, BudgetRecord, Priority, reading_of, write_shim
from shipmill.forge.tick_read import TickReads
from shipmill.ops.claim import read_claims
from shipmill.policy.autonomy import Hold
from shipmill.reconcile.claims import TickClaims
from shipmill.reconcile.tick import tick

from . import write_world
from .claims_hub import FakeHub
from .gate_wiring import wiring
from .tick_world import MINUTE, NOW, World, claimed, claims, config, ended, launched, prechecked, runs, standing

PAUSES = (
    "github_limit: GitHub's rate limit paused app-1-acme until 12:40 UTC",
    "github_limit: the core budget of app-1-acme is at its tick reserve until 12:40 UTC",
    "github_auth: GitHub didn't answer the App check (HTTP 502)",
)
NOT_REACHED = {"pre-check", "hold", "the host's own pauses", "refresh", "change check", "list", "tier 6"}


def paused(world: World, reason: str, *launches: Launch) -> tuple[FakeHub, FakeHub]:
    """The world's bucket paused for reason, with a pre-check and a hold that would end the tick if read; its claim
    refs as the launches wrote them, in the hub at the write's reserve, and the tick's own hub beside it"""
    prechecked(world)
    world.github.holding = Hold(("#9 stop",))
    world.pauses.host, world.host.early = world.host, reason
    urgent = claims(world, *launches)
    own = FakeHub()
    world.claims = TickClaims(lambda: own, world.timed, NOW, False, lambda: urgent)
    return own, urgent


# proves: S-102-9, S-114-9
@pytest.mark.parametrize("reason", PAUSES)
def test_s102_9_s114_9_a_paused_tick_renews_its_working_sessions_claims_at_the_writes_reserve(reason: str) -> None:
    world, last = World(), claimed(launched(), 3, minutes=10)
    world.launches.kept = Launches(last)
    world.machine.runs["s1"] = runs(last)
    own, urgent = paused(world, reason, last)
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.reason) == (Action.PAUSED, reason)
    assert standing(urgent) == {3: ("gate s1", 60)} and own.calls == []
    assert world.launches.kept is not None and world.launches.kept.newest.claims is not None
    assert world.launches.kept.newest.claims.until == NOW + 60 * MINUTE
    assert not NOT_REACHED & set(world.seen)


class Refusing(FakeHub):
    """GitHub refusing the renewal at one of its steps"""

    def __init__(self, at: str) -> None:
        super().__init__()
        self.at = at

    def matching_refs(self, prefix: str) -> list[RefTip]:
        found = super().matching_refs(prefix)
        if self.at == "read":
            raise ShipmillError("gh api repos/acme/app/git/matching-refs failed: API rate limit exceeded")
        return found

    def create_commit(self, message: str, parents: Sequence[str]) -> str:
        if self.at == "write":
            raise ShipmillError("gh api repos/acme/app/git/commits failed: HTTP 502")
        return super().create_commit(message, parents)


# proves: S-102-9, S-114-9
@pytest.mark.parametrize("at", ["read", "write"])
def test_s102_9_s114_9_a_renewal_github_refuses_leaves_the_claim_to_lapse_and_the_tick_paused(at: str) -> None:
    world, last = World(), claimed(launched(), 3, minutes=10)
    world.launches.kept = Launches(last)
    world.machine.runs["s1"] = runs(last)
    _, urgent = paused(world, PAUSES[0], last)
    refusing = Refusing(at)
    refusing.refs, refusing.commits = urgent.refs, urgent.commits
    world.claims = TickClaims(FakeHub, world.timed, NOW, False, lambda: refusing)
    found = ended(tick(world.ports(), world.given())).decision
    assert (found.action, found.reason) == (Action.PAUSED, PAUSES[0])
    assert standing(urgent) == {3: ("gate s1", 10)}  # the same refs, read without the refusal
    assert world.launches.kept == Launches(last)
    assert not NOT_REACHED & set(world.seen)


# proves: S-102-9, S-114-9
def test_s102_9_s114_9_a_paused_tick_with_no_renewal_due_calls_github_not_at_all() -> None:
    world, last = World(), claimed(launched(), 3, minutes=50)
    world.launches.kept = Launches(last)
    world.machine.runs["s1"] = runs(last)
    own, urgent = paused(world, PAUSES[1], last)
    assert ended(tick(world.ports(), world.given())).decision.action is Action.PAUSED
    assert (own.calls, urgent.calls) == ([], [])
    assert world.launches.kept == Launches(last)


# proves: S-102-9, S-114-9
def test_s102_9_s114_9_a_paused_tick_neither_stops_nor_renews_a_stalled_session() -> None:
    world, last = World(), claimed(launched(), 3, minutes=10)
    world.launches.kept = Launches(last)
    world.machine.runs["s1"] = runs(last, stalled=True)
    own, urgent = paused(world, PAUSES[0], last)
    assert ended(tick(world.ports(), world.given())).decision.action is Action.PAUSED
    assert (own.calls, urgent.calls) == ([], [])
    assert "stop s1" not in world.seen and world.launches.kept == Launches(last)


# proves: S-102-9, S-114-9
def test_s102_9_s114_9_a_paused_dry_run_writes_no_claim() -> None:
    world, last = World(), claimed(launched(), 3, minutes=10)
    world.launches.kept = Launches(last)
    world.machine.runs["s1"] = runs(last)
    own, urgent = paused(world, PAUSES[2], last)
    assert ended(tick(world.ports(), world.given(dry_run=True))).decision.action is Action.PAUSED
    assert (own.calls, urgent.calls) == ([], [])
    assert "write gate.json" not in world.seen


# proves: S-116-15, S-114-9
def test_s116_15_s114_9_a_paused_tick_above_max_sessions_1_renews_each_working_sessions_claims() -> None:
    newest, live = claimed(launched("s1"), 3, minutes=10), claimed(launched("s2", pid=8), 4, minutes=10)
    world = World(config(max_sessions=3))
    world.launches.kept = Launches(newest, (live,))
    world.machine.runs = {o.session: runs(o) for o in (newest, live)}
    own, urgent = paused(world, PAUSES[0], newest, live)
    found = ended(tick(world.ports(), world.given())).decision
    assert found.action is Action.PAUSED and found.reason.startswith(PAUSES[0])
    assert standing(urgent) == {3: ("gate s1", 60), 4: ("gate s2", 60)} and own.calls == []
    kept = world.launches.kept
    assert kept is not None
    assert [o.claims.until for o in (kept.newest, *kept.others) if o.claims] == [NOW + 60 * MINUTE] * 2
    assert "stop s1" not in world.seen and "stop s2" not in world.seen


def test_s102_9_a_tick_on_a_bucket_not_paused_renews_through_its_own_hub() -> None:
    """Nothing changes when the bucket isn't paused: the renewal reads at the tick's reserve, as before"""
    world, last = World(), claimed(launched(), 3, minutes=10)
    world.launches.kept = Launches(last)
    world.machine.runs["s1"] = runs(last)
    own, urgent = claims(world, last), FakeHub()
    world.claims = TickClaims(lambda: own, world.timed, NOW, False, lambda: urgent)
    assert ended(tick(world.ports(), world.given())).decision.action is Action.RUNNING
    assert standing(own) == {3: ("gate s1", 60)} and urgent.calls == []


# -- the reads at the write's reserve, as the gate wires them


# proves: S-114-9
def test_s114_9_the_gates_renewal_reads_its_claims_with_the_tick_token_at_write_priority(tmp_path: Path) -> None:
    world = write_world.World.at(tmp_path)
    bin_ = world.replay.install(tmp_path / "host")
    gh = bin_ / "gh"
    log = tmp_path / "log"
    said = f'echo "${{GH_TOKEN:-host}} ${{{PRIORITY_ENV}:-none}}" >> {log}\nexec '
    gh.write_text(gh.read_text().replace("exec ", said, 1), encoding="utf-8")
    env = {"PATH": f"{bin_}:{os.environ['PATH']}", "XDG_STATE_HOME": str(tmp_path / "state")}
    reading = TickReads(lambda: (ReadsAs(Reader.APP), "read"), environ=env)
    gate = wiring(world.root, write_world.REPO, machine=Machine(environ=env, home=world.home), reads=reading)
    hub = gate.urgent_claims()
    assert hub is not None and read_claims(hub) == []
    assert set(log.read_text().splitlines()) == {"read write"}
    shims = [p for p in gate.at_write()["PATH"].split(os.pathsep) if SHIMS in Path(p).parts]
    assert len(shims) == 1 and Path(shims[0]).parts[-2] == Priority.WRITE.value
    log.unlink()
    tick_hub = gate.claims()
    assert tick_hub is not None and read_claims(tick_hub) == []
    assert set(log.read_text().splitlines()) == {"read tick"}


FAKE_GH = """#!/bin/sh
if [ "$1 $2" = "api rate_limit" ]; then exit 1; fi
echo "$*" >> "$CALLS"
"""


# proves: S-114-9
def test_s114_9_a_read_through_the_write_shim_goes_at_the_tick_reserve_where_a_tick_read_is_refused(
    tmp_path: Path,
) -> None:
    app = Bucket.app(5209412, "Shipmill")
    real = tmp_path / "real" / "gh"
    real.parent.mkdir()
    real.write_text(FAKE_GH)
    real.chmod(0o700)
    calls = tmp_path / "calls"
    state = tmp_path / "state"
    now = dt.datetime.now(dt.UTC)
    left = {"limit": 5000, "remaining": 10, "reset": int(now.timestamp()) + 3600}  # under the tick's reserve
    record = reading_of(json.dumps({"resources": {"core": left, "graphql": left}}), app, now)
    assert record is not None
    BudgetRecord(state / "shipmill" / "host" / "github").save(record)
    done = {}
    for priority in (Priority.TICK, Priority.WRITE):
        folder = write_shim(tmp_path / priority.value, Path(sys.executable), real, app, priority)
        env = {**os.environ, "PATH": f"{folder}:/usr/bin:/bin", "XDG_STATE_HOME": str(state), "CALLS": str(calls)}
        env[PRIORITY_ENV] = priority.value
        args = ["gh", "api", "repos/o/r/git/matching-refs/shipmill/claims"]
        done[priority] = subprocess.run(args, env=env, capture_output=True, text=True, check=False).returncode
    assert done == {Priority.TICK: REFUSED_EXIT, Priority.WRITE: 0}
    assert calls.read_text().count("\n") == 1 and "repos/o/r/git/matching-refs/shipmill/claims" in calls.read_text()
