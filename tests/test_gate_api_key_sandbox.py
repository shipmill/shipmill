"""S-100-20: a key gate's sessions can't read the Console API key file. Its path joins every
session's sandbox.filesystem.denyRead and permissions.deny, sandboxed or not, wherever the file
lives and whatever [agents.sandbox] read or a sandbox:read grant opens. Never the real claude:
the spawner is a fake, and only the --settings JSON it was handed is read"""

import json
from collections.abc import Collection
from pathlib import Path

import pytest

from shipmill.autonomy import Hold
from shipmill.claude_token import (
    DEFAULT,
    Credential,
    KeySource,
    Token,
    TokenSource,
    inspect,
    read_key,
    read_token,
)
from shipmill.gate import Action, ClaudeCli, Sandboxer, gate, headless_tools
from shipmill.gitrepo import Git
from shipmill.sandbox import SHIPMILL_CONFIG, GrantKind, SandboxConfig, SandboxPath

from .test_app import REPO
from .test_gate import NO_PRUNE, NOW
from .test_gate_api_key import KEY, key_file
from .test_gate_headless import LOGIN, NAME, SESSION, STARTED, Reads, Spawned, checkout, headless, login, same
from .test_gate_token import SENTINEL, token_file
from .test_sandbox_launch import sandboxer

__all__ = ["checkout"]  # the fixture, imported for the tests below


def inside(home: Path) -> Path:
    """A key file inside ~/.config/shipmill, beside the App key and the token file"""
    path = home / SHIPMILL_CONFIG / "console-key"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(KEY + "\n", encoding="utf-8")
    path.chmod(0o600)
    return path


def ticked(git: Git, found: Credential, sandbox: Sandboxer | None) -> Spawned:
    """One headless tick of a key gate, sandboxed when sandbox is given; what it spawned"""
    spawned = Spawned()
    claude = ClaudeCli([], run=spawned.runner, spawn=spawned)
    decision, launched, _, _ = gate(
        git,
        REPO,
        lambda: headless(),
        claude,
        Reads(),
        NOW,
        Hold,
        NO_PRUNE,
        login=login,
        started=same(STARTED),
        new_session=lambda: SESSION,
        sandbox=sandbox,
        credential=lambda: found,
    )
    assert (decision.action, launched) == (Action.LAUNCH, str(SESSION))
    return spawned


def settings_of(spawned: Spawned) -> tuple[list[str], dict[str, object]]:
    """The one command spawned, and its one --settings JSON"""
    [(cmd, _, _)] = spawned.commands
    assert cmd.count("--settings") == 1
    settings: dict[str, object] = json.loads(cmd[cmd.index("--settings") + 1])
    return cmd, settings


def denied(settings: dict[str, object]) -> tuple[list[str], list[str]]:
    """The settings' sandbox.filesystem.denyRead and permissions.deny"""
    sandbox = settings["sandbox"]
    permissions = settings["permissions"]
    assert isinstance(sandbox, dict) and isinstance(permissions, dict)
    reads: list[str] = sandbox["filesystem"]["denyRead"]
    rules: list[str] = permissions["deny"]
    return reads, rules


def assert_key_denied(settings: dict[str, object], path: Path) -> None:
    reads, rules = denied(settings)
    assert str(path) in reads
    assert {f"Read(/{path})", f"Edit(/{path})"} <= set(rules)  # Claude Code writes an absolute path //<path>


def started(
    tmp_path: Path, token: Token | None, sandbox: Sandboxer | None = None, kinds: Collection[GrantKind] = ()
) -> tuple[list[str], dict[str, object]]:
    """One ClaudeCli.start with token, through the sandbox it builds for an item granted kinds"""
    spawned = Spawned()
    claude = ClaudeCli([], run=spawned.runner, spawn=spawned)
    built = None if sandbox is None else sandbox(None, lambda grant: kinds)
    log = tmp_path / "s.log"
    claude.start(tmp_path, NAME, "x", SESSION, log, None, token, maintainer=LOGIN, repo=REPO, sandbox=built)
    return settings_of(spawned)


# S-100-20


@pytest.mark.parametrize("where", ["outside", "inside"])
def test_s100_20_an_unsandboxed_key_gates_session_has_the_key_file_denied(
    checkout: Git, tmp_path: Path, where: str
) -> None:
    home = tmp_path / "home"
    path = key_file(tmp_path) if where == "outside" else inside(home)
    cmd, settings = settings_of(ticked(checkout, inspect(KeySource.of(path)), None))
    assert_key_denied(settings, path)
    reads, rules = denied(settings)
    assert reads == [str(path)] and rules == [f"Read(/{path})", f"Edit(/{path})"]  # nothing more is denied
    sandbox = settings["sandbox"]
    assert isinstance(sandbox, dict) and "enabled" not in sandbox  # turns no sandbox on
    # its Bash runs only the allowlist's commands, none of which is cat
    allowed = cmd[cmd.index("--allowedTools") + 1]
    assert allowed == headless_tools(REPO) and "Bash(cat" not in allowed and "Bash " not in f"{allowed} "


@pytest.mark.parametrize("where", ["outside", "inside"])
@pytest.mark.parametrize("read", ["none", "the path", "its folder", "the home"])
def test_s100_20_a_sandboxed_key_gates_session_has_the_key_file_denied_whatever_read_names(
    checkout: Git, tmp_path: Path, where: str, read: str
) -> None:
    home = tmp_path / "home"
    path = key_file(tmp_path) if where == "outside" else inside(home)
    entries = {
        "none": (),
        "the path": (SandboxPath(str(path)),),
        "its folder": (SandboxPath(str(path.parent)),),
        "the home": (SandboxPath(str(home)),),
    }[read]
    config = SandboxConfig(read=entries)
    _, settings = settings_of(ticked(checkout, inspect(KeySource.of(path)), sandboxer(checkout, home, config)))
    assert_key_denied(settings, path)
    sandbox = settings["sandbox"]
    assert isinstance(sandbox, dict) and sandbox["enabled"] is True


@pytest.mark.parametrize("where", ["outside", "inside"])
def test_s100_20_a_trusted_sandbox_read_grant_never_takes_the_key_file_out(
    checkout: Git, tmp_path: Path, where: str
) -> None:
    home = tmp_path / "home"
    path = key_file(tmp_path) if where == "outside" else inside(home)
    granted = SandboxConfig(read=(SandboxPath(str(path.parent)),))
    config = SandboxConfig(grant=granted)
    key = read_key(KeySource.of(path))
    _, opened = started(tmp_path, None, sandboxer(checkout, home, config), {GrantKind.READ})
    reads, _ = denied(opened)
    if where == "inside":  # the grant does open ~/.config/shipmill's own entries to a session without a key
        assert str(path) not in reads
    _, settings = started(tmp_path, key, sandboxer(checkout, home, config), {GrantKind.READ})
    assert_key_denied(settings, path)


def test_s100_20_a_key_file_named_through_a_link_is_denied_where_it_resolves(checkout: Git, tmp_path: Path) -> None:
    path = key_file(tmp_path)
    link = tmp_path / "link-to-key"
    link.symlink_to(path)
    _, settings = settings_of(ticked(checkout, inspect(KeySource.of(link)), None))
    assert_key_denied(settings, path.resolve())


@pytest.mark.parametrize("boxed", [False, True])
def test_s100_20_a_key_file_named_through_a_link_has_the_link_denied_too(
    checkout: Git, tmp_path: Path, boxed: bool
) -> None:
    path = key_file(tmp_path)
    link = tmp_path / "link-to-key"
    link.symlink_to(path)
    source = KeySource.of(link)
    assert source.path == link  # the launchd job keeps the link, so repointing it switches keys (#2560)
    sandbox = sandboxer(checkout, tmp_path / "home") if boxed else None
    _, settings = settings_of(ticked(checkout, inspect(source), sandbox))
    assert_key_denied(settings, link)
    assert_key_denied(settings, path.resolve())


def test_s100_20_a_gate_without_a_key_file_keeps_its_settings_as_they_were(checkout: Git, tmp_path: Path) -> None:
    home = tmp_path / "home"
    saved = token_file(home)
    token = read_token(TokenSource.of(None, home))  # a subscription token file, never a key
    assert token is not None and token.value == SENTINEL and token.path == saved == home / DEFAULT
    for credential in (None, token):
        _, plain = started(tmp_path, credential)
        assert set(plain) == {"autoMemoryEnabled", "env"}  # #2702: the gate's own
        sandbox = sandboxer(checkout, home)
        _, boxed = started(tmp_path, credential, sandbox)
        expected = {"autoMemoryEnabled": False, "env": boxed["env"], **sandbox(None).settings}
        assert json.dumps(boxed) == json.dumps(expected)
