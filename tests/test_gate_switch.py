"""#2497, D-164: the gate runs on the version of the plugin a session in its checkout loads. A
tick that starts on another version re-executes once as `uvx shipmill==<plugin version>`,
before it reads GitHub, and the re-executed tick records it in tick.json and its journal line;
an environment marker stops a second re-exec, and a re-exec that can't run is reported while
the tick runs on its own version. No launch reads PyPI (tests/test_gate_plugin.py)"""

import dataclasses
import json
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

import pytest

from shipmill import cli, fragments
from shipmill import history as journal
from shipmill.autonomy import Hold
from shipmill.changelog import Changelog
from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.gate import (
    AFTER_KEYS,
    LIVE_KEYS,
    PATCH_DRIFTED,
    PHASES_KEY,
    PRECHECKED,
    READS_AS,
    REFUSED,
    SANDBOX_GRANT,
    SANDBOX_REFUSALS,
    SWEPT_KEY,
    SWITCHED_KEY,
    TICK,
    TICK_KEYS,
    Action,
    HandedPull,
    HandWhy,
    InFlight,
    TickRecord,
    gate,
    load_tick,
    run_command,
    save_tick,
    state_dir,
    tick_lines,
    tick_record,
)
from shipmill.gitrepo import Git
from shipmill.hooks import run_hook, self_test
from shipmill.planner import Planner
from shipmill.plugin import SWITCH_FLOOR, SWITCHED, PluginHost, Switch, loaded, switch
from shipmill.policy import Policy
from shipmill.requires import running
from shipmill.verify import plugin_root
from shipmill.version import Version
from shipmill.walk import Waited

from .conftest import FakeGitHub
from .test_gate import ISSUES, NO_PRUNE, NOW, FakeClaude, cfg, checkout, host

__all__ = ["checkout"]  # the fixture, imported for the tests below

REPO = "romamo/demo"
RUNNING = running()
# a plugin version at or above the re-exec's floor (the first release that reads tick.json leniently)
OTHER = Version.parse("99.0.0") if Version.parse("99.0.0") != RUNNING else Version.parse("99.0.1")
ROOT = Path(__file__).resolve().parents[1]
ARGV = ["--repo", "/g", "gate", REPO, "--refresh"]


class Execed(Exception):
    """The fake exec's stand-in for a process replaced: nothing after it runs"""

    def __init__(self, argv: list[str], env: dict[str, str]) -> None:
        super().__init__(argv)
        self.argv, self.env = argv, env


def execute(argv: list[str], env: dict[str, str]) -> None:
    raise Execed(argv, env)


@dataclass
class Host:
    """`claude plugin list --json` naming the user install at plugin, and `uvx
    shipmill==<version> --version` printing said (None: uv fails); every command it ran"""

    plugin: str | None = str(OTHER)
    said: str | None = None
    calls: list[list[str]] = field(default_factory=list)

    def __call__(self, cmd: Sequence[str], cwd: Path) -> str:
        self.calls.append(list(cmd))
        if list(cmd[:3]) == ["claude", "plugin", "list"]:
            listed = (
                [] if self.plugin is None else [{"id": "shipmill@shipmill", "scope": "user", "version": self.plugin}]
            )
            return json.dumps(listed)
        if cmd[0] == "uvx" and cmd[2:] == ["--version"]:
            if self.said is None:
                raise ReleaseError(f"uvx {cmd[1]} failed: error: no version of shipmill==... in the index")
            return self.said
        raise AssertionError(f"unexpected command {cmd}")


def test_2497_a_gate_on_another_version_re_executes_once_as_the_plugins() -> None:
    host = Host(said=f"shipmill {OTHER}\n")
    with pytest.raises(Execed) as done:
        switch(ARGV, {"PATH": "/bin"}, RUNNING, lambda: OTHER, lambda cmd: host(cmd, Path(".")), execute)
    assert done.value.argv == ["uvx", f"shipmill=={OTHER}", *ARGV]  # the same arguments
    assert done.value.env == {"PATH": "/bin", SWITCHED: str(RUNNING)}
    assert host.calls == [["uvx", f"shipmill=={OTHER}", "--version"]]  # the probe, then the exec


def test_2497_the_re_executed_tick_doesnt_re_execute_again() -> None:
    """The marker names where it came from; even a plugin read naming a third version is not read"""

    def unread() -> Version:
        raise AssertionError("the re-executed tick reads no plugin version")

    def no_probe(cmd: list[str]) -> str:
        raise AssertionError("the re-executed tick runs no probe")

    found = switch(ARGV, {SWITCHED: str(OTHER)}, RUNNING, unread, no_probe, execute)
    assert found == Switch(OTHER, RUNNING)
    assert found.line() == f"plugin version: the gate re-executed from {OTHER} to {RUNNING}, the plugin's"
    with pytest.raises(ReleaseError, match=SWITCHED):
        switch(ARGV, {SWITCHED: "latest"}, RUNNING, unread, no_probe, execute)


@pytest.mark.parametrize("plugin", [RUNNING, None])
def test_2497_the_same_version_or_no_install_runs_as_it_is(plugin: Version | None) -> None:
    def no_probe(cmd: list[str]) -> str:
        raise AssertionError("no probe")

    assert switch(ARGV, {}, RUNNING, lambda: plugin, no_probe, execute) is None


def test_2497_a_failed_plugin_read_runs_as_it_is() -> None:
    def failed() -> Version:
        raise ReleaseError("claude plugin list failed: boom")

    assert switch(ARGV, {}, RUNNING, failed, lambda cmd: "", execute) is None


@pytest.mark.parametrize(
    ("said", "error"),
    [
        (None, "uvx shipmill=={v} failed: error: no version of shipmill==... in the index"),
        ("shipmill 9.9.9\n", "uvx shipmill=={v} --version printed 'shipmill 9.9.9', not shipmill {v}"),
    ],
)
def test_2497_a_re_exec_that_cant_run_is_reported_and_the_tick_runs_on_its_own(said: str | None, error: str) -> None:
    host = Host(said=said)
    found = switch(ARGV, {}, RUNNING, lambda: OTHER, lambda cmd: host(cmd, Path(".")), execute)
    assert found == Switch(RUNNING, OTHER, error.format(v=OTHER))
    assert found is not None and found.line().startswith(
        f"plugin version: the gate couldn't re-execute from {RUNNING} to {OTHER}, the plugin's; this tick runs on"
    )


@pytest.mark.parametrize("plugin", ["0.277.0", "0.284.0"])
def test_2497_the_gate_never_re_executes_into_a_release_below_the_floor(plugin: str) -> None:
    """Every release up to 0.285.0 refuses a tick.json key it doesn't know, switched included
    (0.277.x and older sweep and phases too): a re-exec into one would fail every tick after the
    first that wrote switched, so the tick stays on its own version and says why"""
    below = Version.parse(plugin)

    def no_probe(cmd: list[str]) -> str:
        raise AssertionError("a plugin below the floor gets no probe")

    def no_exec(argv: list[str], env: dict[str, str]) -> None:
        raise AssertionError("a plugin below the floor gets no re-exec")

    found = switch(ARGV, {}, RUNNING, lambda: below, no_probe, no_exec)
    assert found is not None and (found.source, found.target) == (RUNNING, below)
    assert found.error is not None and str(SWITCH_FLOOR) in found.error and "reads tick.json" in found.error
    assert found.line().startswith(f"plugin version: the gate couldn't re-execute from {RUNNING} to {below}")


@pytest.mark.parametrize("plugin", ["0.295.0", "0.306.0"])
def test_2641_the_gate_never_re_executes_into_a_release_that_refuses_handed_waits(plugin: str) -> None:
    """Releases 0.295.0 to 0.307.0 read in_flight.handed's entries as exactly number, until and
    why, so the waits key #2641 writes would fail their every tick after the first that wrote it:
    the floor sits above them (D-164)"""
    below = Version.parse(plugin)

    def no_probe(cmd: list[str]) -> str:
        raise AssertionError("a plugin below the floor gets no probe")

    def no_exec(argv: list[str], env: dict[str, str]) -> None:
        raise AssertionError("a plugin below the floor gets no re-exec")

    found = switch(ARGV, {}, RUNNING, lambda: below, no_probe, no_exec)
    assert found is not None and found.below_floor and found.target == below


def test_2497_an_exec_that_fails_is_reported_and_the_tick_runs_on_its_own() -> None:
    def broken(argv: list[str], env: dict[str, str]) -> None:
        raise FileNotFoundError(2, "No such file or directory", "uvx")

    found = switch(ARGV, {}, RUNNING, lambda: OTHER, lambda cmd: f"shipmill {OTHER}", broken)
    assert found is not None and found.error is not None and found.error.startswith(f"exec uvx shipmill=={OTHER}: ")


def test_2497_the_cli_re_executes_before_the_tick_reads_github(checkout: Git) -> None:
    """main reads the plugin, probes uvx, and execs, with nothing read of GitHub before"""
    host = Host(said=f"shipmill {OTHER}\n")
    argv = ["--repo", str(checkout.root), "gate", REPO]

    class NoGitHub:
        def __getattr__(self, name: str) -> object:
            raise AssertionError(f"the tick read GitHub ({name}) before its re-exec")

    with pytest.raises(Execed) as done:
        main(argv, github=NoGitHub(), environ={"PATH": "/bin"}, claude=host, execute=execute)  # type: ignore[arg-type]
    assert done.value.argv == ["uvx", f"shipmill=={OTHER}", *argv]
    assert done.value.env[SWITCHED] == str(RUNNING)
    assert [c[:3] for c in host.calls] == [["claude", "plugin", "list"], ["uvx", f"shipmill=={OTHER}", "--version"]]
    assert not (state_dir(checkout) / TICK).exists()  # the old process wrote nothing


@pytest.mark.parametrize("switched", [Switch(OTHER, RUNNING), Switch(RUNNING, OTHER, "uvx failed")])
def test_2497_the_tick_records_the_switch_in_tick_json_and_its_journal(checkout: Git, switched: Switch) -> None:
    decision, launched, waiting, pruned = gate(
        checkout,
        REPO,
        lambda: cfg(),
        FakeClaude(),
        lambda _: [ISSUES],
        NOW,
        Hold,
        NO_PRUNE,
        login=host,
        clock=lambda: NOW,  # the journal keeps 30 days back from its clock
        switched=switched,
    )
    assert decision.switched == switched
    written = json.loads((state_dir(checkout) / TICK).read_text(encoding="utf-8"))
    assert written["switched"] == {"from": str(switched.source), "to": str(switched.target), "error": switched.error}
    loaded = load_tick(state_dir(checkout) / TICK)
    assert loaded is not None and loaded.switched == switched  # it reads back
    [line] = journal.load_ticks(state_dir(checkout) / journal.TICKS)
    assert line.record["switched"] == written["switched"]  # the tick's journal line carries it
    assert f"  {switched.line()}" in tick_lines(decision, launched, waiting, pruned, dry_run=False)
    assert tick_record(decision, launched, waiting, pruned, dry_run=False)["switched"] == written["switched"]


def test_2497_a_tick_with_no_switch_writes_no_key_and_an_old_pypi_wait_tick_still_reads(checkout: Git) -> None:
    gate(checkout, REPO, lambda: cfg(), FakeClaude(), lambda _: [ISSUES], NOW, Hold, NO_PRUNE, login=host)
    path = state_dir(checkout) / TICK
    written = json.loads(path.read_text(encoding="utf-8"))
    assert "switched" not in written  # a release before D-164 reads it as before
    written["action"] = "PYPI_WAIT"  # the last tick of a release before D-164
    path.write_text(json.dumps(written), encoding="utf-8")
    old = load_tick(path)
    assert old is not None and old.action == "PYPI_WAIT"
    save_tick(path, old)


@pytest.mark.parametrize(
    "value",
    [
        {"from": "0.1.0", "to": "0.2.0"},
        {"from": "0.1.0", "to": "x", "error": None},
        {"from": "0.1.0", "to": "0.2.0", "error": ""},
        ["0.1.0", "0.2.0"],
    ],
)
def test_2497_a_malformed_switched_fails_the_tick_json(checkout: Git, value: object) -> None:
    gate(checkout, REPO, lambda: cfg(), FakeClaude(), lambda _: [ISSUES], NOW, Hold, NO_PRUNE, login=host)
    path = state_dir(checkout) / TICK
    written = json.loads(path.read_text(encoding="utf-8"))
    written["switched"] = value
    path.write_text(json.dumps(written), encoding="utf-8")
    with pytest.raises(ReleaseError, match="malformed"):
        load_tick(path)


def test_2497_a_switch_refused_for_the_floor_leaves_switched_out_of_tick_json(checkout: Git) -> None:
    """A plugin below the floor reads tick.json with its strict load_tick (status, or a later
    tick on that version): the tick keeps switched out of tick.json, so the key set main's
    load_tick accepts still holds, while its journal line and --json carry the refusal"""

    def no_probe(cmd: list[str]) -> str:
        raise AssertionError("a plugin below the floor gets no probe")

    refused = switch(ARGV, {}, RUNNING, lambda: Version.parse("0.284.0"), no_probe, execute)
    assert refused is not None and refused.error is not None
    decision, launched, waiting, pruned = gate(
        checkout,
        REPO,
        lambda: cfg(),
        FakeClaude(),
        lambda _: [ISSUES],
        NOW,
        Hold,
        NO_PRUNE,
        login=host,
        clock=lambda: NOW,
        switched=refused,
    )
    written = json.loads((state_dir(checkout) / TICK).read_text(encoding="utf-8"))
    assert SWITCHED_KEY not in written
    # load_tick's key check on main before D-164, which refuses any key it doesn't know
    known = {REFUSED, READS_AS, PRECHECKED, SANDBOX_REFUSALS, SANDBOX_GRANT, PATCH_DRIFTED, *LIVE_KEYS}
    known |= {SWEPT_KEY, PHASES_KEY, *AFTER_KEYS}
    assert set(written) - known == TICK_KEYS
    [line] = journal.load_ticks(state_dir(checkout) / journal.TICKS)
    assert line.record[SWITCHED_KEY] == refused.record()  # the journal line keeps the refusal
    assert tick_record(decision, launched, waiting, pruned, dry_run=False)[SWITCHED_KEY] == refused.record()


def test_2641_a_switch_refused_for_the_floor_leaves_handed_waits_out_of_tick_json(tmp_path: Path) -> None:
    """Releases 0.295.0 to 0.307.0 read in_flight.handed's entries as exactly number, until and
    why: a tick that stays on its own version for a plugin below the floor writes tick.json as
    that plugin's status reads it (D-164), waits left out, while a tick with no refusal keeps it"""
    handed = (HandedPull(772, None, HandWhy.IDLE, Waited("other/lib", 5)), HandedPull(774, None, HandWhy.RUNNING))
    flight = InFlight((), (), (772, 774), None, None, handed=handed)
    record = TickRecord(NOW, "QUIET", "x", None, None, None, flight)
    refused = Switch(RUNNING, Version.parse("0.306.0"), "below the floor")
    path = tmp_path / TICK
    save_tick(path, dataclasses.replace(record, switched=refused))
    written = json.loads(path.read_text(encoding="utf-8"))
    assert [set(e) for e in written["in_flight"]["handed"]] == [{"number", "until", "why"}] * 2
    save_tick(path, record)
    written = json.loads(path.read_text(encoding="utf-8"))
    assert written["in_flight"]["handed"][0]["waits"] == "other/lib#5"


def test_2497_tick_json_with_a_key_this_release_doesnt_know_still_reads(checkout: Git) -> None:
    """The gate may run on an older release than the one that wrote tick.json (D-164): from the
    floor on, a key load_tick doesn't know is ignored, while a known key's malformed value and a
    missing required key still fail"""
    gate(checkout, REPO, lambda: cfg(), FakeClaude(), lambda _: [ISSUES], NOW, Hold, NO_PRUNE, login=host)
    path = state_dir(checkout) / TICK
    written = json.loads(path.read_text(encoding="utf-8"))
    known = load_tick(path)
    path.write_text(json.dumps({**written, "from_a_newer_release": {"any": [1, "shape"]}}), encoding="utf-8")
    assert load_tick(path) == known
    path.write_text(json.dumps({**written, "from_a_newer_release": 1, "action": 7}), encoding="utf-8")
    with pytest.raises(ReleaseError, match="malformed"):
        load_tick(path)
    path.write_text(json.dumps({k: v for k, v in written.items() if k != "reason"} | {"x": 1}), encoding="utf-8")
    with pytest.raises(ReleaseError, match="malformed"):
        load_tick(path)


def test_2497_the_launch_action_set_has_no_pypi_wait() -> None:
    assert "PYPI_WAIT" not in {a.value for a in Action}


def test_2497_switch_floor_is_the_release_that_ships_this_change() -> None:
    """SWITCH_FLOOR names the first release whose load_tick ignores a tick.json key it doesn't
    know: the release that ships #2497. The constant assumes the next release; if a release is
    cut before this change lands, the floor would name a release with the strict load_tick, and
    the gate would re-exec into it and fail every tick after the first that wrote such a key.
    While #2497's changelog fragment is unreleased, the floor must be the version the release
    flow cuts next from pyproject's version and the pending entries' headings; once a release
    consumes the fragment, the floor is a released version and there is nothing left to check"""
    if not (ROOT / "changelog.d" / "2497-gate-runs-plugin-version.md").exists():
        pytest.skip("#2497 has shipped: SWITCH_FLOOR names a released version")
    policy = Policy.load(ROOT / ".github" / "shipmill.toml")
    changelog = Changelog((ROOT / policy.changelog).read_text(encoding="utf-8"), policy.style)
    pending = changelog.pending(fragments.entries(fragments.in_checkout(ROOT, policy)))
    # the planner's own part for the pending entries, so the test can't drift from it (#2594)
    part = Planner(Git(ROOT), policy, FakeGitHub(), NOW)._part(pending, "HEAD", None)
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    ships_in = Version.parse(pyproject["project"]["version"]).bump(part)
    assert ships_in == SWITCH_FLOOR, (
        f"SWITCH_FLOOR is {SWITCH_FLOOR}, but #2497 ships in {ships_in}: move the floor and the"
        " changelog fragment's version to it"
    )


def test_2641_switch_floor_is_the_release_that_writes_handed_waits() -> None:
    """tick.json's in_flight.handed entries carry waits from #2641 on, a key every release from
    0.295.0 up to the one before it refuses, so SWITCH_FLOOR is at least the release that ships
    #2641 (D-164). While its changelog fragment is unreleased, that is the version the release
    flow cuts next; once a release consumes the fragment, the floor names a released version"""
    if not (ROOT / "changelog.d" / "2641-handed-date-waits.md").exists():
        pytest.skip("#2641 has shipped: SWITCH_FLOOR names a released version")
    policy = Policy.load(ROOT / ".github" / "shipmill.toml")
    changelog = Changelog((ROOT / policy.changelog).read_text(encoding="utf-8"), policy.style)
    pending = changelog.pending(fragments.entries(fragments.in_checkout(ROOT, policy)))
    part = Planner(Git(ROOT), policy, FakeGitHub(), NOW)._part(pending, "HEAD", None)
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    ships_in = Version.parse(pyproject["project"]["version"]).bump(part)
    assert ships_in <= SWITCH_FLOOR, (
        f"SWITCH_FLOOR is {SWITCH_FLOOR}, but #2641's handed waits ships in {ships_in}: a re-exec into"
        " an older release would refuse the tick.json this one writes"
    )


def test_2497_a_probe_that_hangs_past_its_timeout_is_reported_and_the_tick_runs_on_its_own(tmp_path: Path) -> None:
    """The switch's read and probe run every tick through run_command with a timeout (the gate's
    is cli.SWITCH_TIMEOUT): a uvx that never answers fails the probe like a uvx that exits 1"""
    uvx = tmp_path / "uvx"
    uvx.write_text("#!/bin/sh\nexec sleep 30\n", encoding="utf-8")
    uvx.chmod(0o755)
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin"}
    found = switch(ARGV, {}, RUNNING, lambda: OTHER, lambda cmd: run_command(cmd, tmp_path, env, timeout=0.5), execute)
    assert found == Switch(RUNNING, OTHER, f"uvx shipmill=={OTHER} --version didn't answer in 0.5 s")


def test_2594_the_launchs_plugin_read_times_out_as_the_switchs_does(tmp_path: Path) -> None:
    """The launch's `claude plugin list --json` read predates #2497 and waited on a hung claude
    forever, holding the tick: it now runs through the switch's runner, SWITCH_TIMEOUT included,
    and a read past it is the launch's failed plugin read, reported with what timed out"""
    host = cli._plugin_host(tmp_path, REPO, tmp_path)
    assert isinstance(host, PluginHost) and host.run is cli._switch_run  # the one constant, SWITCH_TIMEOUT
    claude = tmp_path / "claude"
    claude.write_text("#!/bin/sh\nexec sleep 30\n", encoding="utf-8")
    claude.chmod(0o755)
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin"}
    found = loaded(tmp_path, tmp_path, lambda cmd, cwd: run_command(cmd, cwd, env, timeout=0.5), None, None)
    assert found.install is None and found.error == "claude plugin list didn't answer in 0.5 s"
    assert cli.SWITCH_TIMEOUT == 120.0  # #2497's timeout for the tick's plugin read and the uvx probe


def test_2594_the_launchs_hook_self_test_and_verify_reads_time_out_too(tmp_path: Path) -> None:
    """A LAUNCH reads `claude plugin list --json` twice more after plugin.loaded: the hook
    self-test (S-026-16) and, with [agents] verify set, the check's plugin_root (spec 064). Both
    run on the switch's runner, so a hung claude can't hold the tick there either, and the
    self-test's read past the timeout is an unread test, which launches"""
    hooks = cli._hook_test(tmp_path, {}, tmp_path)
    assert isinstance(hooks, partial) and hooks.func is self_test and hooks.args[1] is cli._switch_run
    plugin = cli._session_plugin(tmp_path, tmp_path)
    assert isinstance(plugin, partial) and plugin.func is plugin_root and plugin.args[1] is cli._switch_run
    claude = tmp_path / "claude"
    claude.write_text("#!/bin/sh\nexec sleep 30\n", encoding="utf-8")
    claude.chmod(0o755)
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin"}
    repo = tmp_path / "repo"
    repo.mkdir()
    run_command(["git", "init", "-q"], repo, env)
    found = self_test(
        repo,
        lambda cmd, cwd: run_command(cmd, cwd, env, timeout=0.5),
        run_hook,
        lambda name: f"/bin/{name}",
        tmp_path,
        env,
    )
    assert found.unread and not found.failed and "claude plugin list didn't answer in 0.5 s" in found.line()
