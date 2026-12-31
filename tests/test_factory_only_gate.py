"""#2592: `shipmill factory --only <check>` runs that check alone, and `--only gate` reads the
launchd job and tick.json and nothing of GitHub; the gate check's --json carries a typed
`state` (on, off, missing, failing, stalled) beside its unchanged ok, value, and fixes"""

import datetime as dt
import os
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.commands import factory
from shipmill.commands.factory import CheckName, Reads
from shipmill.commands.state_watch import Asked as WatchAsked
from shipmill.commands.state_watch import Config as WatchConfig
from shipmill.commands.state_watch import Watched
from shipmill.commands.status import LoginOf
from shipmill.domain.gate.app_identity import Identity
from shipmill.domain.gate.checkout import Main
from shipmill.domain.gate.gate_records import HOLDS_ON_MAINTAINER, PruneRecord
from shipmill.domain.gate.launchd_job import label
from shipmill.domain.gate.plugin_install import GateCli
from shipmill.domain.gate.worktrees import Judged
from shipmill.host.git import Git
from shipmill.ops.host_checks import GateState, gate_check, load_fix
from shipmill.ops.status_report import Row
from shipmill.policy.gate_job import Gate
from tests import test_app
from tests.test_factory import LABELS, exit_code, fake_host
from tests.test_gate_api_key_report import gate_job
from tests.test_gate_tick_report import AUTH, AUTH_REASON, STALL_REASON, STALLED, ticked
from tests.test_s169_factory import host, shipmill
from tests.test_s169_status import Reads as Reads169
from tests.test_status_picture import FILES, NOW, REPO, app_repo, gate, job

LOADED = "\tstate = not running\n\tlast exit code = 0\n"  # `launchctl print` of a loaded, healthy job


@pytest.mark.parametrize(
    ("found", "state"),
    [
        (gate(), GateState.ON),
        (gate(job=job(loaded=False)), GateState.OFF),
        (gate(job=None), GateState.MISSING),
        (gate(job=job(last_exit="2")), GateState.FAILING),  # a failed run
        (gate(job=job(last="WAITING: session s waits on you: claude attach s")), GateState.FAILING),
        (ticked(AUTH, f"CLAUDE_AUTH: {AUTH_REASON}"), GateState.FAILING),  # a failing tick that waits on you
        (gate(job=job(last_run=NOW - dt.timedelta(hours=1))), GateState.STALLED),  # launchd hasn't run it
        (ticked(STALLED, f"STALLED: {STALL_REASON}", exit_code="0"), GateState.STALLED),  # a silent session
        (gate(job=job(last="HELD: #3: no session; the hold comment")), GateState.ON),  # the HOLD row's, not the job's
        (gate(launchd=False, job=None), None),  # off a Mac nothing is read
        (gate(agents=None), None),
        (gate(job=None, job_error="not a launchd job"), None),  # the check's error
    ],
)
def test_the_gate_checks_state_comes_from_the_jobs_facts(found: Gate, state: GateState | None) -> None:
    check = gate_check(found, REPO, NOW, "shipmill")
    assert check.state is state
    record = check.record()
    if state is None:
        assert set(record) == {"check", "ok", "value", "fixes"}
    else:
        assert record["state"] == state.value


def test_2602_a_walk_whose_every_hand_waits_on_the_maintainer_reads_as_a_quiet_tick() -> None:
    """The issue's Check: the sweep's UNCHANGED walk answers as a QUIET tick, with no "read that session" fix"""
    waits = f"{HOLDS_ON_MAINTAINER}: #3 waits on {REPO}#40, #5 waits on {REPO}#40"
    same = "UNCHANGED: same findings as session s0, which wrote nothing on it; it waits for a change"
    quiet, held, cooldown = (
        gate_check(gate(job=job(last=last)), REPO, NOW, "x")
        for last in ("QUIET: no item due", f"{same}; {waits}", same)
    )
    assert held.ok is quiet.ok is True and held.state is quiet.state
    assert held.value.startswith(waits) and not any("claude --resume" in fix for fix in held.fixes)
    assert not cooldown.ok and cooldown.value.startswith("cooldown: same findings")


def test_an_unloaded_job_reads_off_and_ok_with_no_fix() -> None:
    # #2592, the maintainer's answer (option 1): unloading the gate is the maintainer's choice, not a fault
    check = gate_check(gate(job=job(loaded=False)), REPO, NOW, "shipmill")
    assert check.record() == {
        "check": "gate",
        "ok": True,
        "value": "not loaded, launchd every 15 min",
        "fixes": [],
        "state": "off",
    }
    assert not check.stuck and not check.yours
    assert load_fix(FILES.uid, FILES.plist) not in "\n".join(check.lines())


def unread_host(found: Gate) -> Reads:
    """Reads whose every read but the gate's fails the test"""

    def gate_cli() -> GateCli | None:
        raise AssertionError("--only gate reads no gate CLI")

    def rows(section: str) -> Sequence[Row]:
        raise AssertionError(f"--only gate runs no watch_state.py --host {section}")

    def main() -> Main:
        raise AssertionError("--only gate fetches nothing")

    def worktrees() -> factory.Worktrees:
        raise AssertionError("--only gate judges no worktree")

    def prune() -> PruneRecord | None:
        raise AssertionError("--only gate reads no prune.json")

    return Reads(lambda: found, gate_cli, rows, main, worktrees, prune)


def test_only_gate_runs_the_gate_check_alone() -> None:
    found = factory.checks(
        REPO, unread_host(gate(job=job(loaded=False))), "0.26.0", Path("/src/web"), NOW, "x", CheckName.GATE
    )
    assert [(c.check, c.ok, c.state) for c in found] == [("gate", True, GateState.OFF)]
    assert exit_code(found) == 0  # #2592: an unloaded gate is off, not a fault
    failed = factory.checks(
        REPO, unread_host(gate(job=job(last_exit="2"))), "0.26.0", Path("/src/web"), NOW, "x", CheckName.GATE
    )
    assert [(c.check, c.ok, c.state) for c in failed] == [("gate", False, GateState.FAILING)]
    assert exit_code(failed) == 1
    assert exit_code(factory.checks(REPO, unread_host(gate()), "0.26.0", Path("/"), NOW, "x", CheckName.GATE)) == 0


@pytest.mark.parametrize("name", list(CheckName))
def test_only_runs_the_named_check_as_the_full_run_does(name: CheckName) -> None:
    full = factory.checks(REPO, fake_host(), "0.26.0", Path("/src/web"), NOW, "shipmill")
    assert [c.check for c in full] == LABELS == [c.value for c in CheckName]
    (alone,) = factory.checks(REPO, fake_host(), "0.26.0", Path("/src/web"), NOW, "shipmill", name)
    assert alone == full[LABELS.index(name.value)]


class LaunchdOnly:
    """A Mac's launchctl and sysctl; any other command (watch_state.py, gh, a fetch) fails the test"""

    def __init__(self, loaded: bool) -> None:
        self.loaded = loaded
        self.seen: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.seen.append(cmd)
        if cmd[0] == "sysctl":
            return subprocess.CompletedProcess(cmd, 0, "{ sec = 0, usec = 0 } Thu Jan  1 00:00:00 1970\n", "")
        if cmd[:2] == ["launchctl", "print"]:
            if self.loaded:
                return subprocess.CompletedProcess(cmd, 0, LOADED, "")
            return subprocess.CompletedProcess(cmd, 113, "", "Could not find service")
        raise AssertionError(f"--only gate runs no {cmd}")


class Unread(Reads169):
    """The watch's sections and gh, which --only gate never reads"""

    def watch(self, asked: WatchAsked, top: Path, now: dt.datetime, config: WatchConfig | None) -> Watched:
        raise AssertionError(f"--only gate reads no section: {asked}")

    def answer(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        raise AssertionError(f"--only gate asks GitHub nothing: {cmd}")


def no_judge(git: Git, now: dt.datetime) -> Sequence[Judged]:
    raise AssertionError("--only gate judges no worktree")


def no_apps(repo: str, state: Path | None, home: Path) -> tuple[Callable[[int, Path], Identity], LoginOf]:
    raise AssertionError("--only gate asks for no App check")


def no_gate_cli(repo: str, state: Path | None, home: Path) -> GateCli | None:
    raise AssertionError("--only gate reads no gate CLI")


@pytest.mark.parametrize(("loaded", "state"), [(False, "off"), (True, "on")])
def test_only_gate_json_reads_the_launchd_job_and_nothing_of_github(tmp_path: Path, loaded: bool, state: str) -> None:
    root, home = app_repo(tmp_path)  # with app_id and its key: a full run would run the App check
    gate_job(home, [])
    runner = LaunchdOnly(loaded)
    given = host(
        tmp_path, Unread(), home=home, platform="darwin", run=runner, uid=os.getuid(), now=lambda: NOW, judge=no_judge
    )
    ran = shipmill(replace(given, apps=no_apps, gate_cli=no_gate_cli), "factory", "--repo", str(root), "--only", "gate")
    code, printed = ran.code, ran.answer
    (entry,) = printed["checks"]
    assert (entry["check"], entry["state"], entry["ok"]) == ("gate", state, True)
    assert code == 0  # #2592: an unloaded gate is the maintainer's choice, so --json reads ok
    if not loaded:
        plist = home / "Library" / "LaunchAgents" / f"{label(test_app.REPO)}.plist"
        assert entry["fixes"] == []
        assert load_fix(os.getuid(), plist) not in str(entry)
        assert str(entry["value"]).startswith("not loaded")
    assert [c[0] for c in runner.seen] == ["launchctl", "sysctl"]


def test_only_takes_a_factory_check_name_and_refuses_any_other(tmp_path: Path) -> None:
    ran = shipmill(host(tmp_path, Unread(), judge=no_judge), "factory", "--only", "gates")
    assert ran.code == 2
    (refusal,) = ran.answer["refusals"]
    assert refusal["code"] == "BAD_ARGUMENTS" and "invalid choice: 'gates'" in refusal["message"]
