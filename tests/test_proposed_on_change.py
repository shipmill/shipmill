"""D-171 (#2503): the gate runs the config-upgrade proposal (spec 047) on the first tick after
its version or the config at the default branch's head changed, and the permission notice
(spec 060) on the first tick after its version changed, a sweep or not, once; a sweep with
neither changed runs neither. proposed.json in the state directory records what each last ran
at. The seams are test_gate_upgrades' and test_permission_notice's fakes, each call logged"""

import datetime as dt
import json
import tomllib
from dataclasses import dataclass, field
from typing import Any

import pytest

from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.precheck import WHY_VERSION
from shipmill.domain.gate.proposed import Proposes, WriteRuns
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.errors import ReleaseError
from shipmill.github import UPGRADE_LABEL
from shipmill.host.git import Git, state_dir
from shipmill.ops.upgrade_issue import digest_of
from shipmill.reconcile.precheck import side_reason
from shipmill.store.launches import RECORD
from shipmill.store.precheck_side import GateSide
from shipmill.store.proposed import PROPOSED, load
from shipmill.version import Version

from .conftest import FakeGitHub
from .old_tick import Decision
from .test_gate import checkout
from .test_gate_upgrades import APP, OBSERVED, PENDING, Refusing, Seams, UpgradeSource, stored
from .test_gate_walk import LATER, NOW, REPO, cfg, tick
from .test_permission_notice import MAINTAINERS, NEEDING, FakeReads, FakeWriter, Opened
from .test_permission_notice import Refusing as RefusingWriter

__all__ = ["checkout"]  # the fixture, imported for the tests below

V1 = Version.parse("1.0.0")
V2 = Version.parse("2.0.0")
FILED = "permissions: filed #100 Deployments: read"


@dataclass
class Gate:
    """A gate with an App, the upgrade proposal's and the notice's seams, at version"""

    git: Git
    source: UpgradeSource
    seams: Seams
    opened: Opened
    version: Version = V1
    decisions: list[Decision] = field(default_factory=list)

    def tick(self, when: dt.datetime = NOW, **flags: Any) -> Decision:
        decision = tick(
            self.git,
            self.source,
            when,
            agents=cfg(app_id=7),
            app=lambda app_id: APP,
            app_env=lambda identity: {},
            roles=lambda config, login: MAINTAINERS,
            upgrades=self.seams.upgrader(),
            permissions=self.opened.seams(),
            version=lambda: self.version,
            **flags,
        )
        (state_dir(self.git) / RECORD).unlink(missing_ok=True)  # its session ended: no dead last session
        return decision

    def ran(self) -> tuple[int, int]:
        """How often the proposal wrote as the App, and the notice read the installation"""
        return self.source.reads.count("as app"), self.opened.opened.count("reads")

    def clear(self) -> None:
        self.source.reads.clear()
        self.opened.opened.clear()


def gate_of(git: Git, github: FakeGitHub | None = None, writer: type[FakeWriter] = FakeWriter) -> Gate:
    hub = github or FakeGitHub()
    source = UpgradeSource(github=hub)
    reads = FakeReads({REPO: NEEDING})
    return Gate(git, source, Seams(tomllib.loads(PENDING), hub, source.reads), Opened(reads, writer(reads, REPO)))


def recorded(git: Git) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((state_dir(git) / PROPOSED).read_text())
    return found


def test_s047_21_s060_16_a_gates_first_tick_runs_both_and_records_what_they_ran_at(checkout: Git) -> None:
    gate = gate_of(checkout)
    first = gate.tick()
    assert gate.ran() == (1, 1)
    assert first.upgrades == "upgrades: 1 opened" and first.permissions == FILED
    digest = digest_of(tomllib.loads(PENDING)).value
    assert recorded(checkout) == {
        "upgrades": {"version": "1.0.0", "config": digest, "failed": False},
        "permissions": {"version": "1.0.0", "config": None, "failed": False},
    }


def test_s047_21_s060_16_ticks_and_a_sweep_at_the_same_version_and_config_run_neither(checkout: Git) -> None:
    gate = gate_of(checkout)
    gate.tick()
    gate.clear()
    for signature, sweep in (("sig", False), ("moved", False), ("moved", True)):
        gate.source.signature = signature  # no change, then a change, then a sweep
        decision = gate.tick(LATER, sweep_now=sweep)
        assert decision.upgrades is None and decision.permissions is None
    assert "sweep" in gate.source.reads  # the last one swept
    assert gate.ran() == (0, 0)


def test_s047_21_s060_16_the_first_tick_after_a_version_change_runs_both_once(checkout: Git) -> None:
    gate = gate_of(checkout)
    gate.tick()
    gate.clear()
    gate.version = V2
    quiet = gate.tick(LATER)  # nothing changed on GitHub, and no sweep due: it runs them all the same
    assert quiet.action is Action.QUIET and "sweep" not in gate.source.reads
    assert gate.ran() == (1, 1)
    assert quiet.upgrades is not None and quiet.upgrades.startswith("upgrades: ")
    assert quiet.permissions == f"permissions: Deployments: read in {REPO}#100"
    kept: dict[str, Any] = json.loads((state_dir(checkout) / "sweep.json").read_text())
    assert kept["permissions"] == {"parts": [f"Deployments: read in {REPO}#100"]}  # beside the last sweep's rows
    assert recorded(checkout)["upgrades"]["version"] == recorded(checkout)["permissions"]["version"] == "2.0.0"
    gate.clear()
    again = gate.tick(LATER + dt.timedelta(minutes=15), sweep_now=True)
    assert (again.upgrades, again.permissions) == (None, None) and gate.ran() == (0, 0)


def test_s047_21_s060_16_a_config_edit_runs_the_proposal_once_and_not_the_notice(checkout: Git) -> None:
    gate = gate_of(checkout)
    gate.tick()
    (issue,) = gate.seams.github.open_labelled_issues(UPGRADE_LABEL)
    gate.clear()
    gate.seams.raw = tomllib.loads(OBSERVED)  # a person applied changelog-fragments on the default branch
    edited = gate.tick(LATER)
    assert issue.number in gate.seams.github.closed  # the applied upgrade's issue closes (S-047-3)
    assert edited.upgrades == "upgrades: 1 closed, [autonomy] upgrade = observe"
    assert edited.permissions is None and gate.ran() == (1, 0)
    assert recorded(checkout)["upgrades"]["config"] == digest_of(tomllib.loads(OBSERVED)).value
    gate.clear()
    later = gate.tick(LATER + dt.timedelta(minutes=15), sweep_now=True)
    assert later.upgrades is None and "config" in gate.source.reads and "as app" not in gate.source.reads


def test_s047_21_s060_16_a_failed_run_waits_for_the_next_sweep(checkout: Git) -> None:
    gate = gate_of(checkout, Refusing(), RefusingWriter)
    first = gate.tick()
    assert first.upgrades is not None and first.upgrades.startswith("upgrades failed: ")
    assert first.permissions is not None and first.permissions.startswith("permissions failed: ")
    assert recorded(checkout)["upgrades"]["failed"] and recorded(checkout)["permissions"]["failed"]
    gate.clear()
    gate.source.signature = "moved"
    walked = gate.tick(LATER)  # a change, no sweep: neither runs again yet
    assert (walked.upgrades, walked.permissions) == (None, None) and gate.ran() == (0, 0)
    swept = gate.tick(LATER + dt.timedelta(minutes=15), sweep_now=True)
    assert swept.upgrades is not None and swept.upgrades.startswith("upgrades failed: ")
    assert swept.permissions is not None and swept.permissions.startswith("permissions failed: ")
    assert gate.ran() == (1, 1)


@dataclass
class FailingSweep(UpgradeSource):
    """An upgrade source whose sweep's read fails while fails is set"""

    fails: bool = False

    def sweep(self, changes: Changes) -> list[Finding]:
        if self.fails:
            raise ReleaseError("the sweep's read failed")
        return super().sweep(changes)


def test_s047_21_a_proposal_whose_sweep_failed_runs_again_so_sweep_json_keeps_no_stale_failure(checkout: Git) -> None:
    hub = Refusing()
    source = FailingSweep(github=hub)
    reads = FakeReads({REPO: NEEDING})
    gate = Gate(
        checkout, source, Seams(tomllib.loads(PENDING), hub, source.reads), Opened(reads, FakeWriter(reads, REPO))
    )
    gate.tick()
    assert stored(checkout)["upgrades"]["error"] is not None  # the proposal failed, the sweep stood
    gate.seams.github = FakeGitHub()  # the App's write is granted now
    source.fails = True
    with pytest.raises(ReleaseError, match="the sweep's read failed"):
        gate.tick(LATER, sweep_now=True)  # the proposal ran and opened its issue, then the sweep's read failed
    source.fails = False
    gate.tick(LATER + dt.timedelta(hours=1), sweep_now=True)
    assert "error" not in stored(checkout)["upgrades"]  # factory's gate check reads no failure that is fixed


def test_s047_21_s060_16_an_unreadable_proposed_json_runs_both_again(checkout: Git) -> None:
    gate = gate_of(checkout)
    gate.tick()
    gate.clear()
    (state_dir(checkout) / PROPOSED).write_text("{not json", encoding="utf-8")
    assert load(state_dir(checkout) / PROPOSED) == WriteRuns()
    gate.tick(LATER)
    assert gate.ran() == (1, 1)
    assert recorded(checkout)["permissions"] == {"version": "1.0.0", "config": None, "failed": False}


def test_s047_21_s060_16_a_dry_run_records_nothing(checkout: Git) -> None:
    gate = gate_of(checkout)
    gate.tick(dry_run=True)
    assert not (state_dir(checkout) / PROPOSED).exists()


def test_s047_21_the_pre_check_runs_the_change_check_at_a_new_version(checkout: Git) -> None:
    gate = gate_of(checkout)
    gate.tick()
    state = state_dir(checkout)

    def side(proposes: Proposes) -> str | None:
        nothing = (lambda now: False, REPO, lambda pid: None)
        return side_reason(GateSide(state, lambda: cfg(app_id=7), None, (), NOW, *nothing, proposes), NOW)

    assert side(Proposes(V1, True, True)) is None
    assert side(Proposes(V2, True, True)) == WHY_VERSION
    assert side(Proposes(V2, False, False)) is None  # a gate that runs neither waits on no version
