"""doctor reports the shipmill plugin's installs as `status` does (D-22, #233): the rows and fix
text come from github-ship-watch's watch_state.py, fed here without claude, gh, or the network"""

from pathlib import Path
from types import ModuleType

import pytest

from shipmill.commands import doctor as command
from shipmill.commands._doctor.plugin_rows import PluginRows
from shipmill.commands._doctor.row import Row
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.plugin_install import GateCli
from shipmill.domain.release.version import Version
from shipmill.forge.plugin_release import Fetch
from shipmill.policy.requires import Requires
from tests.conftest import Repo

from . import watch_out
from .doctoring import PluginRow, a_row, doctor, plugin_checks

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"
REPO = Path("/work/r")
GATE = REPO / "tmp" / "shipmill-gate"


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


def install(scope: str, version: str, where: Path | None = None) -> dict[str, object]:
    found: dict[str, object] = {"id": "shipmill@shipmill", "scope": scope, "version": version}
    if where is not None:
        found["projectPath"] = str(where)
    return found


def checked(ws: ModuleType, plugins: object) -> list[Row]:
    """doctor's plugin checks for watch_state's rows of these installs, latest v0.32.1"""
    rows = ws.plugin_rows(plugins, None, "v0.32.1", [REPO], [GATE])
    return plugin_checks(lambda: [PluginRow(r.state, r.subject, r.detail) for r in rows])


def shadowing(ws: ModuleType, said: str) -> str:
    """The PLUGIN_SHADOWING WARN's detail after its counts (S-039-4)"""
    return f"{said}; uvx shipmill=={ws.plugin_version()} plugin-clean"


def test_the_repos_install_and_one_keyed_on_the_gates_worktree_are_one_warn(ws: ModuleType) -> None:
    """D-22, #233, spec 039: the repo's folder and the gate's checkout, once separate rows with a
    reinstall and a hand edit, are one PLUGIN_SHADOWING WARN with plugin-clean's fix"""
    found = checked(
        ws, [install("user", "0.32.1"), install("project", "0.31.1", REPO), install("project", "0.25.0", GATE)]
    )
    assert found[1:] == [
        a_row(
            "WARN",
            "plugin",
            "plugin keyed 2 project- or local-scope installs of shipmill@shipmill (0.25.0 to 0.31.1, 2 folders,"
            + shadowing(ws, " 2 missing) shadow the user install"),
        )
    ]


def test_a_current_install_keyed_on_the_gates_worktree_still_warns(ws: ModuleType) -> None:
    found = checked(ws, [install("user", "0.32.1"), install("local", "0.32.1", GATE)])
    assert [c.status for c in found] == ["PASS", "WARN"] and found[1].detail.startswith("plugin keyed 1 ")


def test_a_current_user_install_passes(ws: ModuleType) -> None:
    found = checked(ws, [install("user", "0.32.1")])
    assert found == [a_row("PASS", "plugin", "latest v0.32.1; plugin: user 0.32.1")]


def test_s031_15_a_lagging_user_install_warns_with_its_fix_and_none_says_the_gate_pauses(ws: ModuleType) -> None:
    fix = "claude plugin marketplace update shipmill && claude plugin update shipmill@shipmill --scope user"
    rows = ws.plugin_rows([install("user", "0.31.0")], None, "v0.32.1", [REPO], [GATE], REPO)
    found = plugin_checks(lambda: [PluginRow(r.state, r.subject, r.detail) for r in rows])
    assert found[1] == a_row("WARN", "plugin", f"plugin user 0.31.0, latest v0.32.1; {fix}")
    assert not any("starts no session" in c.detail or "D-35" in c.detail for c in found)


def test_nothing_installed_is_an_info_row(ws: ModuleType) -> None:
    found = checked(ws, [])
    assert found == [a_row("PASS", "plugin", "latest v0.32.1; plugin: not installed for this repo on this host")]


def test_without_claude_the_installs_are_skipped_not_failed(ws: ModuleType) -> None:
    found = checked(ws, None)
    assert found == [a_row("PASS", "plugin", "latest v0.32.1; plugin: claude isn't on PATH, not read")]


def test_s031_15_the_install_a_session_loads_is_named_and_its_lag_is_reported_not_a_pause(ws: ModuleType) -> None:
    # #417: the gate's linked checkout loads the main checkout's local install, not the leftover
    # keyed on the worktree; spec 031: when it is behind, its own row warns and the gate still runs
    plugins = [install("user", "0.32.1"), install("local", "0.31.0", REPO), install("local", "0.25.0", GATE)]
    rows = ws.plugin_rows(plugins, None, "v0.32.1", [REPO], [GATE], REPO)
    found = plugin_checks(lambda: [PluginRow(r.state, r.subject, r.detail) for r in rows])
    assert found[0] == a_row(
        "PASS",
        "plugin",
        f"latest v0.32.1; plugin: user 0.32.1, local 0.31.0 ({REPO}), local 0.25.0 ({GATE}); a session loads"
        f" local 0.31.0 ({REPO}), older than v0.32.1",
    )
    assert [c.status for c in found] == ["PASS", "WARN"]  # spec 039: both keyed installs, one row
    current = [install("user", "0.31.0"), install("local", "0.32.1", REPO)]
    rows = ws.plugin_rows(current, None, "v0.32.1", [REPO], [GATE], REPO)
    assert rows[0].detail.endswith(f"; a session loads local 0.32.1 ({REPO})")
    assert plugin_checks(lambda: [PluginRow(r.state, r.subject, r.detail) for r in rows])[0].status == "PASS"


def session_rows(ws: ModuleType, version: str) -> PluginRows:
    rows = ws.plugin_rows([install("user", version)], None, "v0.32.1", [REPO], [GATE], REPO)
    return lambda: [PluginRow(r.state, r.subject, r.detail) for r in rows]


@pytest.mark.parametrize(
    ("cli", "warned"),
    [
        (GateCli(Version.parse("0.30.0"), "uv tool upgrade shipmill"), True),
        (GateCli(Version.parse("0.30.0"), "uvx shipmill@latest --repo /g launchd o/r"), True),
        (GateCli(Version.parse("0.32.1"), "uv tool upgrade shipmill"), False),
        (None, False),
    ],
)
def test_s031_17_the_gates_lagging_cli_warns_with_its_fix(ws: ModuleType, cli: GateCli | None, warned: bool) -> None:
    found = [c for c in plugin_checks(session_rows(ws, "0.32.1"), cli) if c.name == "gate cli"]
    if not warned:
        assert found == []
        return
    assert cli is not None
    assert found == [
        a_row("WARN", "gate cli", f"the gate's CLI, shipmill 0.30.0, lags the latest release 0.32.1: {cli.fix}")
    ]


@pytest.mark.parametrize(
    ("version", "bound", "fix"),
    [
        (
            "0.31.0",
            ">=0.32",
            "claude plugin marketplace update shipmill && claude plugin update shipmill@shipmill --scope user;"
            " or lower requires in .github/shipmill.toml",
        ),
        ("0.32.1", ">=0.33", "release shipmill 0.33.0 or later, or lower requires in .github/shipmill.toml"),
    ],
)
def test_s031_19_doctor_warns_when_the_version_sessions_load_misses_requires(
    ws: ModuleType, version: str, bound: str, fix: str
) -> None:
    found = [c for c in plugin_checks(session_rows(ws, version), None, Requires.parse(bound)) if c.name == "requires"]
    assert found == [
        a_row(
            "WARN",
            "requires",
            f".github/shipmill.toml requires shipmill {bound}, but sessions in the gate's folder load"
            f" shipmill@shipmill {version} (user scope), whose shipmill commands refuse the config; fix: {fix}",
        )
    ]
    met = plugin_checks(session_rows(ws, "0.32.1"), None, Requires.parse(">=0.32"))
    assert "requires" not in {c.name for c in met}


PUBLISH = (
    "check the publish.yml run for v0.32.1: gh run list --repo shipmill/shipmill --workflow publish.yml;"
    " if none passed, publish it: gh workflow run publish.yml --repo shipmill/shipmill -f tag=v0.32.1"
)


def answers(status: int | None) -> Fetch:
    def fetch(url: str) -> int:
        assert url == "https://pypi.org/pypi/shipmill/0.32.1/json"
        if status is None:
            raise ShipmillError("timed out")
        return status

    return fetch


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (
            404,
            a_row(
                "WARN",
                "pypi",
                "plugin 0.32.1 isn't on PyPI: https://pypi.org/pypi/shipmill/0.32.1/json answers 404, so the gate"
                f" can't re-execute on it and runs on its own version until PyPI serves it; fix: {PUBLISH}",
            ),
        ),
        (200, a_row("PASS", "pypi", "PyPI serves shipmill 0.32.1, the version sessions load")),
        (
            503,
            a_row(
                "WARN",
                "pypi",
                "plugin 0.32.1: PyPI answered 503 for https://pypi.org/pypi/shipmill/0.32.1/json;"
                " the session starts anyway",
            ),
        ),
        (None, a_row("WARN", "pypi", "plugin 0.32.1: PyPI didn't answer (timed out); the session starts anyway")),
    ],
)
def test_doctor_asks_pypi_for_the_version_sessions_load(ws: ModuleType, answer: int | None, expected: Row) -> None:
    # #569, spec 031's "Report, don't pause": the one plugin check that holds the gate is a WARN
    # with the publish fix, never a FAIL; a failed read warns too
    found = [c for c in plugin_checks(session_rows(ws, "0.32.1"), pypi=answers(answer)) if c.name == "pypi"]
    assert found == [expected]


def test_doctor_asks_pypi_nothing_when_no_install_is_loaded(ws: ModuleType) -> None:
    def never(url: str) -> int:
        raise AssertionError(url)

    rows = ws.plugin_rows([], None, "v0.32.1", [REPO], [GATE], REPO)
    found = plugin_checks(lambda: [PluginRow(r.state, r.subject, r.detail) for r in rows], pypi=never)
    assert "pypi" not in {c.name for c in found}
    assert "pypi" not in {c.name for c in plugin_checks(session_rows(ws, "0.32.1"))}


def test_a_failed_read_warns_and_doctor_goes_on(repo: Repo) -> None:
    def fails() -> list[PluginRow]:
        raise ShipmillError("gh release view failed: offline")

    checks = doctor(repo.root, plugins=fails)
    warned = "can't read the shipmill plugin's installs: gh release view failed: offline"
    assert a_row("WARN", "plugin", warned) in checks
    assert checks[0].name == "policy"


def test_doctor_without_a_reader_checks_no_plugin(repo: Repo) -> None:
    assert "plugin" not in {c.name for c in doctor(repo.root)}


def test_a_checkout_without_a_github_origin_reads_no_plugin_rows(repo: Repo) -> None:
    def reads() -> command.Reads:
        return command.of_host(repo.root, None, False, {"PATH": ""}, repo.root)

    assert (reads().repo, reads().plugins) == (None, None)  # a local bare origin
    repo.git.run("remote", "set-url", "origin", "git@github.com:acme/api.git")
    assert reads().repo == "acme/api" and reads().plugins is not None
    repo.git.run("remote", "remove", "origin")
    assert (reads().repo, reads().plugins) == (None, None)  # never a crash: doctor's remote check reports it
