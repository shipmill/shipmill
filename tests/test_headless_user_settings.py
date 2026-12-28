"""Spec 139: a headless session loads the repo's settings alone and carries only the user's hooks,
deny rules, model, and shipmill@shipmill entry, and puts the user's env into the session's process
environment, never an argument (D-176)"""

import json
import uuid
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.session_launch import SETTING_SOURCES
from shipmill.domain.items.origin import GATE_ENV as GATE_SESSION
from shipmill.domain.items.origin import SESSION_ENV
from shipmill.host.claude_session import ClaudeCli, UserCarried
from shipmill.host.verify import Headless
from shipmill.policy.roles import GATE_MAINTAINER as MAINTAINER

from .test_gate_headless import Spawned

SECRET = "ghp_user_env_secret_value"
SESSION = uuid.UUID("0b8f3c52-6a3e-4d55-9a8e-6d1f3f0b2a11")
HOOKS = {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "refuse-python3"}]}]}
USER = {
    "hooks": HOOKS,
    "permissions": {
        "allow": ["Bash(rm *)"],
        "ask": ["Bash(curl *)"],
        "deny": ["Read(~/.ssh/**)"],
        "defaultMode": "acceptEdits",
        "additionalDirectories": ["/elsewhere"],
    },
    "model": "opus",
    "env": {"CLAUDE_CODE_SHELL": "/bin/bash", GATE_SESSION: "0", "GITHUB_TOKEN": SECRET},
    "enabledPlugins": {"shipmill@shipmill": True, "other@market": True},
    "extraKnownMarketplaces": {"market": {}},
    "theme": "light",
    "statusLine": {"type": "command", "command": "x"},
}


def home_with(tmp_path: Path, settings: object) -> Path:
    (tmp_path / ".claude").mkdir(parents=True)
    (tmp_path / ".claude" / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    return tmp_path


def started(tmp_path: Path, home: Path | None) -> tuple[list[str], dict[str, str]]:
    """The headless launch's command and its process environment"""
    spawned = Spawned()
    claude = ClaudeCli([], run=spawned.runner, spawn=spawned, environ={"PATH": "/usr/bin"}, home=home)
    claude.start(tmp_path, "n", "go", SESSION, tmp_path / "log", {"K": "v"}, maintainer="m")
    [(cmd, _, _)] = spawned.commands
    [env] = spawned.envs
    return cmd, env


def launched(tmp_path: Path, home: Path | None) -> list[str]:
    return started(tmp_path, home)[0]


def settings_of(cmd: list[str]) -> dict[str, object]:
    assert cmd.count("--settings") == 1
    found = json.loads(cmd[cmd.index("--settings") + 1])
    assert isinstance(found, dict)
    return found


def test_s139_1_a_headless_launch_reads_the_repos_settings_alone(tmp_path: Path) -> None:
    cmd = launched(tmp_path, None)
    assert SETTING_SOURCES == ("--setting-sources", "project,local")
    assert cmd.count("--setting-sources") == 1
    assert cmd[cmd.index("--setting-sources") + 1] == "project,local"
    assert cmd.count("--settings") == 1


def test_s139_2_the_user_hooks_deny_and_model_are_carried(tmp_path: Path) -> None:
    settings = settings_of(launched(tmp_path / "w", home_with(tmp_path, USER)))
    assert settings["hooks"] == HOOKS
    assert settings["model"] == "opus"
    assert settings["permissions"] == {"deny": ["Read(~/.ssh/**)"]}
    # the --settings env holds the gate's own keys alone, which Claude Code applies over the
    # process environment, so they win over the user's
    assert settings["env"] == {"K": "v", GATE_SESSION: "1", MAINTAINER: "m", SESSION_ENV: str(SESSION)}  # S-119-3


def test_s139_2_the_user_env_goes_into_the_process_environment_never_an_argument(tmp_path: Path) -> None:
    cmd, env = started(tmp_path / "w", home_with(tmp_path, USER))
    assert env["CLAUDE_CODE_SHELL"] == "/bin/bash"
    assert env["GITHUB_TOKEN"] == SECRET
    assert env["PATH"] == "/usr/bin"
    assert not any(SECRET in arg or "CLAUDE_CODE_SHELL" in arg for arg in cmd)


def test_s139_2_the_users_deny_rules_come_before_a_sandboxs() -> None:
    user = UserCarried({}, ("Read(~/.ssh/**)",), {})
    merged = user.into({"env": {}, "sandbox": {}, "permissions": {"deny": ["Read(/key)"], "allow": ["Edit(/w/**)"]}})
    assert merged["permissions"] == {"deny": ["Read(~/.ssh/**)", "Read(/key)"], "allow": ["Edit(/w/**)"]}


def test_s139_3_nothing_else_of_the_user_settings_is_carried(tmp_path: Path) -> None:
    settings = settings_of(launched(tmp_path / "w", home_with(tmp_path, USER)))
    assert settings["enabledPlugins"] == {"shipmill@shipmill": True}
    gates = {"autoMemoryEnabled", "claudeMdExcludes"}  # the gate's own keys (#2702)
    assert set(settings) == {"env", "hooks", "model", "permissions", "enabledPlugins", *gates}
    assert settings["permissions"] == {"deny": ["Read(~/.ssh/**)"]}


def test_s139_4_without_the_file_only_the_gates_keys_go(tmp_path: Path) -> None:
    assert settings_of(launched(tmp_path / "w", tmp_path)) == {
        "autoMemoryEnabled": False,
        "claudeMdExcludes": [str(tmp_path / ".claude/**"), str(tmp_path / "CLAUDE*.md")],
        "env": {"K": "v", GATE_SESSION: "1", MAINTAINER: "m", SESSION_ENV: str(SESSION)},  # S-119-3
    }


def test_the_homes_claude_md_files_and_auto_memory_stay_out(tmp_path: Path) -> None:
    """#2702: a gate's workspace is under the home, so the walk up its parent folders would load
    the home's CLAUDE.md files as the project's; the gate excludes them and turns auto-memory off,
    and a user's own settings can't turn either back on"""
    user = {**USER, "autoMemoryEnabled": True, "claudeMdExcludes": []}
    settings = settings_of(launched(tmp_path / "w", home_with(tmp_path, user)))
    assert settings["autoMemoryEnabled"] is False
    assert settings["claudeMdExcludes"] == [str(tmp_path / ".claude/**"), str(tmp_path / "CLAUDE*.md")]


@pytest.mark.parametrize(
    ("settings", "key"),
    [
        ([], "is not a JSON object"),
        ({"hooks": []}, "hooks is not an object"),
        ({"permissions": {"deny": "Read(x)"}}, "permissions.deny is not a list of strings"),
        ({"permissions": []}, "permissions is not an object"),
        ({"model": 4}, "model is not a string"),
        ({"env": {"A": 1}}, "env is not an object of strings"),
        ({"enabledPlugins": []}, "enabledPlugins is not an object"),
    ],
)
def test_s139_4_a_malformed_carried_key_starts_no_session(tmp_path: Path, settings: object, key: str) -> None:
    home = home_with(tmp_path, settings)
    spawned = Spawned()
    claude = ClaudeCli([], run=spawned.runner, spawn=spawned, home=home)
    with pytest.raises(ShipmillError, match=key) as raised:
        claude.start(tmp_path, "n", "go", SESSION, tmp_path / "log", maintainer="m")
    assert str(home / ".claude" / "settings.json") in str(raised.value)
    assert spawned.commands == []


def test_s139_4_a_file_that_cant_be_read_starts_no_session(tmp_path: Path) -> None:
    path = home_with(tmp_path, {}) / ".claude" / "settings.json"
    path.chmod(0)
    try:
        with pytest.raises(ShipmillError, match="can't be read"):
            UserCarried.read(tmp_path)
    finally:
        path.chmod(0o600)


def test_s139_4_a_file_that_isnt_json_starts_no_session(tmp_path: Path) -> None:
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text("{", encoding="utf-8")
    with pytest.raises(ShipmillError, match="is not JSON"):
        UserCarried.read(tmp_path)


def test_s139_5_verify_counts_the_users_deny_rules_not_its_allow_rules(tmp_path: Path) -> None:
    home = home_with(tmp_path / "home", USER)
    worktree, checkout = tmp_path / "wt", tmp_path / "co"
    worktree.mkdir()
    checkout.mkdir()
    session = Headless.of([], {"PATH": "/usr/bin"}, home)
    rules = session.allowlist(worktree, checkout)
    assert rules.deny == (*session.disallowed, "Read(~/.ssh/**)")
    assert rules.allow == session.allowed


def test_s139_6_an_interactive_launch_is_unchanged(tmp_path: Path) -> None:
    spawned = Spawned()
    claude = ClaudeCli([], run=spawned.runner, spawn=spawned, home=home_with(tmp_path, USER))
    claude.launch(tmp_path, "n", "go", {"K": "v"})
    [cmd] = spawned.run
    assert cmd == ["claude", "--bg", "-n", "n", "--settings", json.dumps({"env": {"K": "v"}}), "go"]


def test_s139_7_the_docs_say_what_a_headless_session_loads() -> None:
    root = Path(__file__).parents[1]
    for path in (root / "docs" / "install.md", root / "skills" / "shipmill-setup" / "SKILL.md"):
        text = " ".join(path.read_text(encoding="utf-8").split())
        assert "`--setting-sources project,local`" in text and "spec 139" in text, path
        assert "`hooks` and `permissions.deny`" in text and "`shipmill@shipmill` entry of `enabledPlugins`" in text, (
            path
        )
        assert "own `CLAUDE.md`, skills, agents, commands" in text, path
