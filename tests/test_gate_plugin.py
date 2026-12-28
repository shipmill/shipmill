"""The gate and the shipmill@shipmill plugin its sessions load.

Spec 031, D-44: the gate reports, never pauses on, an install that lags the latest release, an
install keyed on its linked worktree, its own lagging CLI, and an unmet `requires`; D-164: no
launch reads PyPI, and the tick re-executes on the plugin's version (tests/test_gate_switch.py).
It changes no install (S-031-21), and the config refuses [agents] plugin_update (S-031-22)"""

import json
import uuid
from collections.abc import Mapping
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.plugin_install import Installed, effective, update_command
from shipmill.host.claude_session import ClaudeCli
from shipmill.host.plugin import listed_installs, session_project
from shipmill.policy.requires import running
from shipmill.store.gate_cli import CLI_RECORD, load_cli


def test_a_stale_installs_fix_refreshes_the_marketplace_first() -> None:
    # #477: the marketplace refresh, then the update, in that order; spec 039: at user scope only
    installs = listing({"scope": "user", "version": "0.1.0"})
    assert update_command(installs[0], installs, running()) == (
        "claude plugin marketplace update shipmill && claude plugin update shipmill@shipmill --scope user"
    )


@pytest.mark.parametrize("scope", ["project", "local"])
def test_a_keyed_installs_fix_is_plugin_clean_even_with_one_nested(scope: str) -> None:
    # spec 039: no update or reinstall in a folder; #233's nested case needs no fix of its own
    installs = listing(
        {"scope": "user", "version": "0.1.0"},
        {"scope": scope, "version": "0.1.0", "projectPath": "/w/r"},
        {"scope": scope, "version": "0.1.0", "projectPath": "/w/r/tmp/shipmill-gate"},
    )
    assert update_command(installs[1], installs, running()) == f"uvx shipmill=={running()} plugin-clean"


# -- spec 031: the gate reports what lags and starts the session ------------------------------


def test_s031_31_the_gates_claude_commands_carry_no_plugin_dir(tmp_path: Path) -> None:
    ran: list[list[str]] = []
    spawned: list[list[str]] = []

    def run(cmd: list[str], cwd: Path) -> str:
        ran.append(cmd)
        return "started: claude attach s1\n"

    def spawn(cmd: list[str], cwd: Path, log: Path, env: Mapping[str, str]) -> int:
        spawned.append(cmd)
        return 42

    cli = ClaudeCli(["--model", "opus"], run=run, spawn=spawn, environ={})
    assert cli.launch(tmp_path, "n", "prompt", {"GH_TOKEN_HELPER": "x"}) == "s1"
    assert cli.start(tmp_path, "n", "prompt", uuid.UUID(int=1), tmp_path / "s.log", maintainer="amy") == 42
    assert ran and ran[0][:2] == ["claude", "--bg"] and spawned and spawned[0][:2] == ["claude", "-p"]
    assert not any(arg.startswith("--plugin-dir") for cmd in ran + spawned for arg in cmd)


# -- the install a session loads -------------------------------------------------------------


def listing(*entries: dict[str, str]) -> list[Installed]:
    return listed_installs(json.dumps([{"id": "shipmill@shipmill", **e} for e in entries]))


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        ([{"scope": "user", "version": "1.0.0"}], ("user", "1.0.0")),
        ([{"scope": "managed", "version": "1.0.0"}], ("managed", "1.0.0")),
        ([{"scope": "managed", "version": "2.0.0"}, {"scope": "user", "version": "1.0.0"}], ("user", "1.0.0")),
        (
            [{"scope": "user", "version": "1.0.0"}, {"scope": "project", "version": "0.9.0", "projectPath": "/w/r"}],
            ("project", "0.9.0"),
        ),
        (
            [
                {"scope": "project", "version": "0.9.0", "projectPath": "/w/r"},
                {"scope": "local", "version": "0.8.0", "projectPath": "/w/r"},
            ],
            ("local", "0.8.0"),
        ),
        (
            [  # keyed on other folders, an enclosing one included: neither applies
                {"scope": "local", "version": "0.8.0", "projectPath": "/w"},
                {"scope": "project", "version": "0.8.0", "projectPath": "/w/r/tmp/shipmill-gate"},
                {"scope": "user", "version": "1.0.0"},
            ],
            ("user", "1.0.0"),
        ),
    ],
)
def test_a_session_loads_the_most_specific_scope_for_its_project(
    entries: list[dict[str, str]], expected: tuple[str, str]
) -> None:
    found = effective(listing(*entries), Path("/w/r").resolve())
    assert found is not None and (str(found.scope), str(found.version)) == expected


def test_no_install_that_applies_is_none() -> None:
    assert effective(listing({"scope": "local", "version": "1.0.0", "projectPath": "/x"}), Path("/w/r")) is None


def test_a_linked_worktrees_project_is_its_main_checkout() -> None:
    gate_dir = Path("/w/r/tmp/shipmill-gate")
    assert session_project(gate_dir, "/w/r/.git\n") == Path("/w/r").resolve()
    assert session_project(Path("/w/r"), "/w/r/.git\n") == Path("/w/r").resolve()
    assert session_project(Path("/srv/x"), "/srv/x.git\n") == Path("/srv/x").resolve()


@pytest.mark.parametrize(
    "text",
    [
        '[{"id": "shipmill@shipmill", "scope": "session", "version": "1.0.0"}]',
        '[{"id": "shipmill@shipmill", "scope": "user", "version": "abc123"}]',
        '[{"id": "shipmill@shipmill", "scope": "project", "version": "1.0.0"}]',
    ],
)
def test_a_malformed_install_is_refused(text: str) -> None:
    with pytest.raises(ShipmillError):
        listed_installs(text)


def test_two_installs_at_the_deciding_scope_are_refused() -> None:
    twice = listing({"scope": "user", "version": "1.0.0"}, {"scope": "user", "version": "1.1.0"})
    with pytest.raises(ShipmillError, match="twice at user scope"):
        effective(twice, Path("/w/r"))


@pytest.mark.parametrize("text", ["{", '{"version": 1}', '{"version": "x"}', '{"version": "1.0.0", "more": 1}'])
def test_a_malformed_cli_record_fails(tmp_path: Path, text: str) -> None:
    path = tmp_path / CLI_RECORD
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ShipmillError):
        load_cli(path)
