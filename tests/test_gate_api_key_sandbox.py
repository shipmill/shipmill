"""S-100-20: a key gate's sessions can't read the Console API key file. Its path joins every
session's sandbox.filesystem.denyRead and permissions.deny, sandboxed or not, wherever the file
lives and whatever [agents.sandbox] read or a sandbox:read grant opens; S-087-3 holds a
subscription token file (spec 035) to the same rule (#2572). Never the real claude:
the spawner is a fake, and only the --settings JSON it was handed is read"""

import json
from collections.abc import Collection
from pathlib import Path

import pytest

from shipmill.autonomy import Hold
from shipmill.domain.gate.credential import TOKEN_DEFAULT as DEFAULT
from shipmill.domain.gate.credential import ApiKey, Credential, Token
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.session_launch import HEADLESS_TOOLS
from shipmill.host.claude import inspect, key_source, read_key, read_token, token_source
from shipmill.host.claude_session import ClaudeCli
from shipmill.host.git import Git
from shipmill.host.sandbox import SHIPMILL_CONFIG
from shipmill.host.session_sandbox import Sandboxer
from shipmill.policy.sandbox import GrantKind, SandboxConfig, SandboxPath

from .test_app import REPO
from .test_gate import NO_PRUNE, NOW
from .test_gate_api_key import KEY, key_file
from .test_gate_headless import LOGIN, NAME, SESSION, STARTED, Reads, Spawned, checkout, headless, login, same
from .test_gate_token import SENTINEL, pieces
from .test_sandbox_launch import sandboxer
from .tick_cases import gate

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
    claude.start(tmp_path, NAME, "x", SESSION, log, None, token, maintainer=LOGIN, sandbox=built)
    return settings_of(spawned)


# S-100-20


@pytest.mark.parametrize("where", ["outside", "inside"])
def test_s100_20_an_unsandboxed_key_gates_session_has_the_key_file_denied(
    checkout: Git, tmp_path: Path, where: str
) -> None:
    home = tmp_path / "home"
    path = key_file(tmp_path) if where == "outside" else inside(home)
    cmd, settings = settings_of(ticked(checkout, inspect(key_source(path)), None))
    assert_key_denied(settings, path)
    reads, rules = denied(settings)
    assert reads == [str(path)] and rules == [f"Read(/{path})", f"Edit(/{path})"]  # nothing more is denied
    sandbox = settings["sandbox"]
    assert isinstance(sandbox, dict) and "enabled" not in sandbox  # turns no sandbox on
    # its Bash runs only the allowlist's commands, none of which is cat
    allowed = cmd[cmd.index("--allowedTools") + 1]
    assert allowed == HEADLESS_TOOLS and "Bash(cat" not in allowed and "Bash " not in f"{allowed} "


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
    _, settings = settings_of(ticked(checkout, inspect(key_source(path)), sandboxer(checkout, home, config)))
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
    key = read_key(key_source(path))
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
    _, settings = settings_of(ticked(checkout, inspect(key_source(link)), None))
    assert_key_denied(settings, path.resolve())


@pytest.mark.parametrize("boxed", [False, True])
def test_s100_20_a_key_file_named_through_a_link_has_the_link_denied_too(
    checkout: Git, tmp_path: Path, boxed: bool
) -> None:
    path = key_file(tmp_path)
    link = tmp_path / "link-to-key"
    link.symlink_to(path)
    source = key_source(link)
    assert source.path == link  # the launchd job keeps the link, so repointing it switches keys (#2560)
    sandbox = sandboxer(checkout, tmp_path / "home") if boxed else None
    _, settings = settings_of(ticked(checkout, inspect(source), sandbox))
    assert_key_denied(settings, link)
    assert_key_denied(settings, path.resolve())


def test_s100_20_a_gate_without_a_credential_file_keeps_its_settings_as_they_were(
    checkout: Git, tmp_path: Path
) -> None:
    home = tmp_path / "home"
    _, plain = started(tmp_path, None)
    assert set(plain) == {"autoMemoryEnabled", "env"}  # #2702: the gate's own
    sandbox = sandboxer(checkout, home)
    _, boxed = started(tmp_path, None, sandbox)
    expected = {"autoMemoryEnabled": False, "env": boxed["env"], **sandbox(None).settings}
    assert json.dumps(boxed) == json.dumps(expected)


# S-087-3: the Claude token file (spec 035) is a path of "What a session can't read", wherever
# --claude-token names it and wherever ~/.config/shipmill/claude-token links to (#2572)


def outside(tmp_path: Path) -> Path:
    """A subscription token file outside ~/.config/shipmill"""
    path = tmp_path / "elsewhere" / "claude-token"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(SENTINEL + "\n", encoding="utf-8")
    path.chmod(0o600)
    return path


def linked(tmp_path: Path, home: Path) -> tuple[Path, Path]:
    """~/.config/shipmill/claude-token as a link to a token file outside the folder: the link, its target"""
    target = outside(tmp_path)
    link = home / DEFAULT
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target)
    return link, target


def assert_no_token_value(settings: dict[str, object]) -> None:
    text = json.dumps(settings)
    assert not any(piece in text for piece in pieces(SENTINEL))  # its path only, never its value


@pytest.mark.parametrize("boxed", [False, True])
def test_s087_3_a_token_named_outside_the_folder_is_denied(checkout: Git, tmp_path: Path, boxed: bool) -> None:
    home = tmp_path / "home"
    path = outside(tmp_path)
    token = read_token(token_source(path, home))
    assert token is not None and not isinstance(token, ApiKey) and token.path == path
    _, settings = started(tmp_path, token, sandboxer(checkout, home) if boxed else None)
    assert_key_denied(settings, path)
    assert_no_token_value(settings)


@pytest.mark.parametrize("boxed", [False, True])
def test_s087_3_a_token_linked_out_of_the_folder_has_the_link_and_its_target_denied(
    checkout: Git, tmp_path: Path, boxed: bool
) -> None:
    home = tmp_path / "home"
    link, target = linked(tmp_path, home)
    token = read_token(token_source(None, home))
    assert token is not None and token.path == link
    _, settings = started(tmp_path, token, sandboxer(checkout, home) if boxed else None)
    assert_key_denied(settings, link)
    assert_key_denied(settings, target.resolve())
    assert_no_token_value(settings)


@pytest.mark.parametrize("read", ["the target", "its folder", "the link's folder"])
def test_s087_3_a_sandbox_read_entry_never_takes_the_token_out(checkout: Git, tmp_path: Path, read: str) -> None:
    home = tmp_path / "home"
    link, target = linked(tmp_path, home)
    entry = {"the target": target, "its folder": target.parent, "the link's folder": link.parent}[read]
    token = read_token(token_source(None, home))
    _, settings = started(tmp_path, token, sandboxer(checkout, home, SandboxConfig(read=(SandboxPath(str(entry)),))))
    assert_key_denied(settings, link)
    assert_key_denied(settings, target.resolve())


def test_s087_3_a_trusted_sandbox_read_grant_never_takes_the_token_out(checkout: Git, tmp_path: Path) -> None:
    home = tmp_path / "home"
    link, target = linked(tmp_path, home)
    config = SandboxConfig(grant=SandboxConfig(read=(SandboxPath(str(target.parent)),)))
    token = read_token(token_source(None, home))
    _, settings = started(tmp_path, token, sandboxer(checkout, home, config), {GrantKind.READ})
    assert_key_denied(settings, link)
    assert_key_denied(settings, target.resolve())
