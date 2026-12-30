"""#3792 and #3789: a tick GitHub's limit pauses leaves GitHub alone. Its prune, which reads GitHub, waits for the
first tick the pause lets through; the hold of a refusal that names no reset counts from the refusal; and the one
thing it still does, the renewal of its sessions' claims, reads at the write's reserve throughout"""

import datetime as dt
import json
import os
from pathlib import Path

import pytest

from shipmill.commands.gate import Machine
from shipmill.domain.gate.claim import Claim, ClaimNumber, Holder, Until
from shipmill.domain.gate.gate_records import Action, PruneRecord, PruneRun, Reader, ReadsAs
from shipmill.domain.gate.host_pause import SECONDARY_HOLD
from shipmill.forge.budget import PRIORITY_ENV, BudgetRecord, reading_of
from shipmill.forge.tick_read import TickReads
from shipmill.host.git import Git
from shipmill.ops.claim import read_claims

from . import write_world
from .claims_hub import take
from .gate_wiring import wiring
from .run_world import RunWorld, judged
from .test_gate_walk import NOW as WHOLE_NOW
from .test_s173_19_limit_pauses import SECONDARY, SPENT, Refused, gated, paused_on, seams, tier_read
from .test_s173_19_limit_pauses import checkout as checkout  # the fixture
from .tick_world import HOUR, MINUTE, NOW

AT_RESERVE = "github_limit: GitHub's core budget of host is at the tick's reserve; no session starts"
DUE = PruneRecord(NOW - 7 * HOUR, True, None, None, 0)


def early(reason: str) -> RunWorld:
    """A tick the bucket's own pause ends before its first read"""
    world = RunWorld()
    world.tick.pauses.host, world.tick.host.early = world.tick.host, reason
    return world


# -- the prune


# proves: S-114-9, S-155-12
@pytest.mark.parametrize("kept", [None, DUE], ids=["no prune yet", "one due"])
@pytest.mark.parametrize("dry_run", [False, True])
@pytest.mark.parametrize(
    "pause",
    [lambda: paused_on(SECONDARY, tier_read), lambda: paused_on(SPENT, tier_read), lambda: early(AT_RESERVE)],
    ids=["secondary", "spent", "at the reserve"],
)
def test_3792_a_tick_githubs_limit_pauses_prunes_nothing_and_records_no_prune(
    pause: object, kept: PruneRecord | None, dry_run: bool
) -> None:
    assert callable(pause)
    world: RunWorld = pause()
    world.files.pruned = kept
    report = world.run(dry_run=dry_run)
    assert report.decision.action is Action.PAUSED
    assert (report.prune.ran, report.prune.error, report.pruned) == (False, None, ())
    assert "prune" not in world.seen and world.files.pruned == kept


# proves: S-045-1
def test_3792_a_prune_that_was_due_runs_on_the_first_tick_the_pause_lets_through() -> None:
    world = early(AT_RESERVE)
    world.judged = (judged("tmp/wt-done"),)
    assert world.run().prune == PruneRun(False)
    world.tick.host.early = None
    report = world.run(later=15 * MINUTE)
    assert report.decision.action is not Action.PAUSED
    assert report.prune == PruneRun(True) and len(report.pruned) == 1


# proves: S-045-1
def test_3792_a_pause_that_is_not_githubs_limit_still_prunes() -> None:
    world = early("disk: no space left on device stopped session s1")
    report = world.run()
    assert report.decision.action is Action.PAUSED and report.prune == PruneRun(True)


# -- the ten minutes' hold


# proves: S-155-12
def test_3792_the_hold_counts_from_the_refusal_not_from_the_ticks_start(checkout: Git, tmp_path: Path) -> None:
    host, refused_at = seams(tmp_path / "host"), WHOLE_NOW + 6 * MINUTE
    found = gated(checkout, Refused(), host, WHOLE_NOW, clock=lambda: refused_at)
    assert found.action is Action.PAUSED
    ends = refused_at + SECONDARY_HOLD
    assert ends.isoformat(timespec="minutes") in found.reason
    inside = Refused()
    assert gated(checkout, inside, host, ends - MINUTE).action is Action.PAUSED and inside.reads == []


# -- the renewal's reads


# proves: S-114-9, S-102-9
def test_3789_a_paused_ticks_renewal_goes_through_between_the_writes_and_a_sessions_reserve(tmp_path: Path) -> None:
    """2% of the bucket is left: over the write's reserve (0), under a session's (5%), at which the renewal's
    read of the repo's id was refused, so the claim lapsed under its working session"""
    world = write_world.World.at(tmp_path)
    bin_ = world.replay.install(tmp_path / "host")
    env = {"PATH": f"{bin_}:{os.environ['PATH']}", "XDG_STATE_HOME": str(tmp_path / "state")}
    reading = TickReads(lambda: (ReadsAs(Reader.HOST, "no App here"), None), environ=env)
    gate = wiring(world.root, write_world.REPO, machine=Machine(environ=env, home=world.home), reads=reading)
    now = dt.datetime.now(dt.UTC)
    mine, number = Holder("gate s1"), ClaimNumber(3)
    first = gate.claims()
    assert first is not None
    take(first, Claim(number, mine, Until.at(now + 10 * MINUTE)))
    left = {"limit": 5000, "remaining": 100, "reset": int(now.timestamp()) + 3600}
    record = reading_of(
        json.dumps({"resources": {"core": left, "graphql": left}}),
        gate.bucket(ReadsAs(Reader.HOST, "no App here")),
        now,
    )
    assert record is not None
    BudgetRecord(gate.ledger).save(record)
    hub = gate.urgent_claims()
    assert hub is not None
    later = Claim(number, mine, Until.at(now + 60 * MINUTE))
    take(hub, later)
    assert [read.claim for read in read_claims(hub)] == [later]


# proves: S-114-9
def test_3789_only_the_paused_ticks_renewal_reads_beside_its_write_at_the_writes_reserve(tmp_path: Path) -> None:
    world = write_world.World.at(tmp_path)
    bin_ = world.replay.install(tmp_path / "host")
    gh, log = bin_ / "gh", tmp_path / "log"
    said = f'echo "${{{PRIORITY_ENV}:-none}} $*" >> {log}\nexec '
    gh.write_text(gh.read_text().replace("exec ", said, 1), encoding="utf-8")
    env = {"PATH": f"{bin_}:{os.environ['PATH']}", "XDG_STATE_HOME": str(tmp_path / "state")}
    reading = TickReads(lambda: (ReadsAs(Reader.HOST, "no App here"), None), environ=env)
    gate = wiring(world.root, write_world.REPO, machine=Machine(environ=env, home=world.home), reads=reading)
    now = dt.datetime.now(dt.UTC)
    asked = {}
    for name, made in (("own", gate.claims()), ("urgent", gate.urgent_claims())):
        assert made is not None
        for minutes in (10, 60):
            take(made, Claim(ClaimNumber(3), Holder("gate s1"), Until.at(now + minutes * MINUTE)))
        made.ref_tip("refs/shipmill/claims/3")
        lines = log.read_text(encoding="utf-8").splitlines()
        beside = [one for one in lines if "{ id }" in one or "/git/ref/" in one]
        asked[name] = [one.split()[0] for one in beside]
        log.unlink()
    assert asked == {"own": ["none", "none"], "urgent": ["write", "write"]}
