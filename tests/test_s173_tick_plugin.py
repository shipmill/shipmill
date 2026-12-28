"""Spec 173, slice 22: the installs of the plugin a gate's sessions load, as `plugin.loaded` finds them (specs 031 and
039, D-164), with no tick around it: the lines a launch prints and the record it keeps. `holds` names the old
whole-tick cases each test holds"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.plugin_install import INSTALLED, GateCli, Installed, Scope
from shipmill.forge.plugin_release import READ_MARKETPLACE, loaded
from shipmill.policy.plugin import Loaded
from shipmill.requires import Requires, running
from shipmill.version import Version

from .old_cases import holds

LATEST = "0.32.2"
MAIN = Path("/w/demo")  # the project whose installs apply
GATE = MAIN / "tmp" / "shipmill-gate"  # its linked worktree, a gate's checkout
USER_FIX = "claude plugin marketplace update shipmill && claude plugin update shipmill@shipmill --scope user"
CLEAN = f"uvx shipmill=={running()} plugin-clean"
LIST = ["claude", "plugin", "list", "--json"]


def keyed(scope: str, version: str, folder: Path = MAIN) -> dict[str, str]:
    return {"scope": scope, "version": version, "projectPath": str(folder)}


def user(version: str) -> dict[str, str]:
    return {"scope": "user", "version": version}


@dataclass
class Host:
    """The two reads: the installs `claude` lists and the release the marketplace names"""

    installs: tuple[dict[str, str], ...]
    ref: str = f"v{LATEST}"
    ran: list[tuple[list[str], Path]] = field(default_factory=list)

    def __call__(self, cmd: list[str], cwd: Path) -> str:
        self.ran.append((cmd, cwd))
        if cmd == LIST:
            return json.dumps([{"id": "shipmill@shipmill", **install} for install in self.installs])
        assert cmd == READ_MARKETPLACE  # no update, install or uninstall, and no read of PyPI
        source = {"source": "github", "repo": "shipmill/shipmill", "ref": self.ref}
        return json.dumps({"plugins": [{"name": "shipmill", "source": source}]})


def found(
    *installs: dict[str, str], checkout: Path = MAIN, cli: GateCli | None = None, bound: str | None = None
) -> Loaded:
    host = Host(installs)
    read = loaded(checkout, MAIN, host, cli, None if bound is None else Requires.parse(bound))
    assert host.ran == [(LIST, checkout), (READ_MARKETPLACE, checkout)]
    return read


@holds("test_gate_plugin::test_2497", "test_user_scope_plugin::test_s039_1")
def test_a_current_user_install_says_nothing_after_the_two_reads() -> None:
    """`found` holds the reads: a list and the marketplace, for every test here"""
    read = found(user(LATEST))
    assert read.lines() == []
    assert read.install == Installed(Scope.USER, None, Version.parse(LATEST))
    assert read.record() == {
        "project": str(MAIN),
        "scope": "user",
        "folder": None,
        "version": LATEST,
        "latest": LATEST,
        "lags": [],
        "shadowing": [],
        "unloaded": [],
        "cli": None,
        "requires": None,
        "error": None,
    }


@holds(
    "test_gate_plugin::test_s031_13_a", "test_gate_plugin::test_2487", "test_user_scope_plugin::test_s039_2_a_lagging"
)
def test_a_lagging_user_install_gets_one_line_with_its_one_command() -> None:
    read = found(user("0.31.0"))
    assert read.lines() == [
        "plugin: shipmill@shipmill 0.31.0 (user scope) lags the latest release 0.32.2; the session starts;"
        f" update it: {USER_FIX}"
    ]
    assert read.record()["lags"] == [{"scope": "user", "folder": None, "version": "0.31.0", "fix": USER_FIX}]


@holds("test_user_scope_plugin::test_s039_7")
@pytest.mark.parametrize("scope", ["project", "local"])
@pytest.mark.parametrize("version", ["0.31.0", LATEST])
def test_a_keyed_install_shadows_the_users_at_any_version(scope: str, version: str) -> None:
    read = found(user(LATEST), keyed(scope, version))
    assert read.install is not None and read.install.scope == scope  # the session loads the keyed one
    assert read.lines() == [
        f"plugin: shipmill@shipmill {version} ({scope} scope, keyed on {MAIN}) is a {scope}-scope install,"
        f" which shadows the user install in its folder; the session starts; fix: {CLEAN}"
    ]
    assert read.record()["shadowing"] == [{"scope": scope, "folder": str(MAIN), "version": version, "fix": CLEAN}]


@holds("test_gate_plugin::test_s031_13_every")
def test_every_install_that_applies_gets_its_line_the_most_specific_first() -> None:
    read = found(user("0.29.0"), keyed("project", "0.30.0"), keyed("local", "0.31.1"), keyed("local", "0.1.0", GATE))
    assert [line.split(" is a ")[0].split(" lags ")[0] for line in read.lines()] == [
        f"plugin: shipmill@shipmill 0.31.1 (local scope, keyed on {MAIN})",
        f"plugin: shipmill@shipmill 0.30.0 (project scope, keyed on {MAIN})",
        "plugin: shipmill@shipmill 0.29.0 (user scope)",
    ]


@holds("test_gate_plugin::test_s031_16_an")
def test_an_install_keyed_on_the_gates_linked_worktree_is_one_no_session_loads() -> None:
    """#485: Claude Code loads the main checkout's there, and no `claude plugin` command reaches the worktree's"""
    read = found(keyed("local", LATEST), keyed("local", "0.25.0", GATE), user(LATEST), checkout=GATE)
    fix = f'delete the entry with "projectPath": "{GATE}" under "shipmill@shipmill" in {INSTALLED}'
    assert INSTALLED == "~/.claude/plugins/installed_plugins.json"
    assert read.lines()[1:] == [  # after the main checkout's shadowing line
        f"plugin: shipmill@shipmill 0.25.0 (local scope, keyed on {GATE}) is keyed on the gate's linked"
        f" worktree, which no session loads; {fix}"
    ]
    assert read.record()["unloaded"] == [{"scope": "local", "folder": str(GATE), "version": "0.25.0", "fix": fix}]
    assert read.lags == ()


@holds("test_gate_plugin::test_s031_16_a_main")
def test_a_main_checkouts_own_install_is_loaded() -> None:
    read = found(keyed("local", LATEST))
    assert read.unloaded == () and not any("linked worktree" in line for line in read.lines())


@holds("test_gate_plugin::test_597")
def test_a_current_gate_on_the_floating_tag_is_told_to_move() -> None:
    fix = "uvx shipmill@latest --repo /g launchd o/r"
    floating = GateCli(Version.parse(LATEST), fix, "git+https://github.com/shipmill/shipmill@v0")
    assert found(user(LATEST), cli=floating).lines() == [
        "the gate's launchd job runs shipmill from git+https://github.com/shipmill/shipmill@v0, a git tag rather"
        f" than the release PyPI serves; move it to shipmill@latest: {fix}"
    ]
    assert found(user(LATEST), cli=GateCli(Version.parse(LATEST), fix)).lines() == []


@holds("test_gate_plugin::test_s031_19_an")
@pytest.mark.parametrize(
    ("version", "bound", "fix"),
    [
        ("0.31.0", ">=0.32", f"{USER_FIX}; or lower requires in .github/shipmill.toml"),
        (LATEST, ">=0.33", "release shipmill 0.33.0 or later, or lower requires in .github/shipmill.toml"),
    ],
)
def test_an_install_under_the_configs_bound_is_named_with_the_way_out(version: str, bound: str, fix: str) -> None:
    read = found(user(version), bound=bound)
    assert read.lines()[-1] == (
        f"plugin: .github/shipmill.toml requires shipmill {bound}, but sessions here load shipmill@shipmill"
        f" {version} (user scope), whose shipmill commands refuse the config; the session starts; fix: {fix}"
    )
    assert read.record()["requires"] == {"bound": bound, "fix": fix}


@holds("test_gate_plugin::test_s031_19_a_met")
def test_a_met_bound_says_nothing() -> None:
    read = found(user(LATEST), bound=">=0.32")
    assert read.lines() == [] and read.record()["requires"] is None


@holds("test_gate_plugin::test_a_failed")
def test_a_failed_read_is_the_only_line() -> None:
    read = loaded(MAIN, MAIN, Host((user("0.1.0"),), ref="latest"), None, None)  # not a version's tag
    assert read.error is not None and "marketplace.json" in read.error
    assert read.lines() == [f"plugin check failed, the session starts anyway: {read.error}"]
    assert read.record()["error"] == read.error


@holds("test_gate_plugin::test_with")
def test_no_install_that_applies_is_said() -> None:
    read = found(keyed("local", LATEST, Path("/elsewhere")))
    assert read.lines() == [
        f"plugin: no shipmill@shipmill install applies to {MAIN}; the session loads no shipmill skills"
    ]
    assert (read.record()["scope"], read.record()["version"]) == (None, None)


def test_s031_32_only_a_list_that_was_read_tells_that_no_install_applies() -> None:
    """A release GitHub doesn't give hides no missing install; a list that can't be read tells of none"""
    elsewhere = keyed("local", LATEST, Path("/elsewhere"))
    assert found(user(LATEST)).none_for() is None
    assert found(elsewhere).none_for() == str(MAIN)
    unanswered = loaded(MAIN, MAIN, Host((elsewhere,), ref="latest"), None, None)
    assert (unanswered.none_for(), unanswered.error) == (str(MAIN), None)

    def refused(argv: Sequence[str], cwd: Path) -> str:
        raise ShipmillError("claude plugin list failed")

    unread = loaded(MAIN, MAIN, refused, None, None)
    assert (unread.none_for(), unread.error) == (None, "claude plugin list failed")
