"""#2592: `shipmill factory --only <check>` runs that check alone, and `--only gate` reads the
launchd job and tick.json and nothing of GitHub; the gate check's --json carries a typed
`state` (on, off, missing, failing, stalled) beside its unchanged ok, value, and fixes"""

import datetime as dt
import json
import os
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from shipmill import factory
from shipmill.app import Answer
from shipmill.cli import _factory, _parser
from shipmill.factory import CheckName, Host
from shipmill.gate import PruneRecord
from shipmill.launchd import label
from shipmill.plugin import GateCli
from shipmill.status import Gate, GateState, Main, Row, gate_check, load_fix
from shipmill.worktrees import LiveSession
from tests import test_app
from tests.test_factory import LABELS, fake_host
from tests.test_gate_api_key_report import gate_job
from tests.test_gate_tick_report import AUTH, AUTH_REASON, STALL_REASON, STALLED, ticked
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


def test_an_unloaded_job_keeps_its_ok_value_and_fix_and_reads_off() -> None:
    # the "off reads ok" part waits on #2005: only the state is new
    check = gate_check(gate(job=job(loaded=False)), REPO, NOW, "shipmill")
    assert check.record() == {
        "check": "gate",
        "ok": False,
        "value": "not loaded, launchd every 15 min",
        "fixes": [load_fix(FILES.uid, FILES.plist)],
        "state": "off",
    }
    assert check.stuck and not check.yours


def unread_host(found: Gate) -> Host:
    """A Host whose every read but the gate's fails the test"""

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

    return Host(lambda: found, gate_cli, rows, main, worktrees, prune)


def test_only_gate_runs_the_gate_check_alone() -> None:
    found = factory.checks(
        REPO, unread_host(gate(job=job(loaded=False))), "0.26.0", Path("/src/web"), NOW, "x", CheckName.GATE
    )
    assert [(c.check, c.ok, c.state) for c in found] == [("gate", False, GateState.OFF)]
    assert factory.exit_code(found) == 1
    assert (
        factory.exit_code(factory.checks(REPO, unread_host(gate()), "0.26.0", Path("/"), NOW, "x", CheckName.GATE)) == 0
    )


@pytest.mark.parametrize("name", list(CheckName))
def test_only_runs_the_named_check_as_the_full_run_does(name: CheckName) -> None:
    full = factory.checks(REPO, fake_host(), "0.26.0", Path("/src/web"), NOW, "shipmill")
    assert [c.check for c in full] == LABELS == [c.value for c in CheckName]
    (alone,) = factory.checks(REPO, fake_host(), "0.26.0", Path("/src/web"), NOW, "shipmill", name)
    assert alone == full[LABELS.index(name.value)]


class NoNetwork:
    """The App check's Api, Signer, and the worktrees' Sessions: any call fails the test"""

    def get(self, path: str, token: str | None) -> Answer:
        raise AssertionError(f"--only gate asks GitHub nothing: GET {path}")

    def post(self, path: str, token: str, body: Mapping[str, object]) -> Answer:
        raise AssertionError(f"--only gate asks GitHub nothing: POST {path}")

    def sign(self, key: Path, data: bytes) -> bytes:
        raise AssertionError("--only gate signs no App token")

    def live(self) -> list[LiveSession]:
        raise AssertionError("--only gate lists no session")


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


@pytest.mark.parametrize(("loaded", "state"), [(False, "off"), (True, "on")])
def test_only_gate_json_reads_the_launchd_job_and_nothing_of_github(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], loaded: bool, state: str
) -> None:
    root, home = app_repo(tmp_path)  # with app_id and its key: a full run would run the App check
    gate_job(home, [])
    runner, offline = LaunchdOnly(loaded), NoNetwork()
    args = _parser().parse_args(["--repo", str(root), "factory", "--only", "gate", "--json"])
    code = _factory(root, args, runner, offline, offline, None, offline, home, platform="darwin", now=NOW)
    printed = json.loads(capsys.readouterr().out)
    (entry,) = printed["checks"]
    assert (entry["check"], entry["state"]) == ("gate", state)
    assert code == (0 if loaded else 1)
    if not loaded:
        plist = home / "Library" / "LaunchAgents" / f"{label(test_app.REPO)}.plist"
        assert entry["fixes"] == [load_fix(os.getuid(), plist)]
    assert [c[0] for c in runner.seen] == ["launchctl", "sysctl"]


def test_only_takes_a_factory_check_name_and_refuses_any_other(capsys: pytest.CaptureFixture[str]) -> None:
    assert _parser().parse_args(["factory", "--only", "github app"]).only == "github app"
    assert _parser().parse_args(["factory"]).only is None
    with pytest.raises(SystemExit) as refused:
        _parser().parse_args(["factory", "--only", "gates"])
    assert refused.value.code == 2
    assert "invalid choice: 'gates'" in capsys.readouterr().err
