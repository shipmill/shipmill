"""Headless gate sessions (spec 005, D-17): `claude -p`, detached and tracked by its process"""

import json
import os
import plistlib
import signal
import subprocess
import sys
import time
import tomllib
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.commands.gate import host_login
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.prompt import headless_paragraph
from shipmill.domain.gate.session_launch import BG_WAIT_CEILING, HEADLESS_DENIED, HEADLESS_REFUSED, HEADLESS_TOOLS
from shipmill.host.checkout import gate_agents
from shipmill.host.claude_session import spawn_detached
from shipmill.host.git import Git, state_dir
from shipmill.host.launchd import build
from shipmill.host.processes import start_time
from shipmill.policy.agents import AgentsConfig, Mode, read_agents
from shipmill.policy.table import Table
from shipmill.reconcile.state_read import StateRead, watch_words
from shipmill.store.launches import RECORD, load_launch
from shipmill.store.session_log import SESSIONS

from . import watch_out
from .conftest import TEMPLATES
from .settings_files import whole
from .test_app import BOT, REPO
from .test_gate import NOW

NAME = f"shipmill {REPO} {NOW:%Y-%m-%d %H:%M}"
SESSION = uuid.UUID("0b8f3c52-6a3e-4d55-9a8e-6d1f3f0b2a11")
LOGIN = "amy"
STARTED = "Tue Oct  6 10:09:01 2026"
PID = 4242


def _init(tree: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tree)], check=True)
    Git(tree).run("remote", "add", "origin", "https://github.com/romamo/demo.git")


@pytest.fixture
def checkout(tmp_path: Path) -> Git:
    """A new checkout of romamo/demo: a copy of the session's one (#3137)"""
    root = tmp_path / "demo"
    root.mkdir()
    TEMPLATES.copy(root, "test_gate_headless.checkout", _init)
    return Git(root)


def agents(text: str) -> AgentsConfig:
    return read_agents(Table(tomllib.loads('[agents]\nprompt = "/t"\n' + text), "shipmill.toml").table("agents"))


def same(started: str | None) -> Callable[[int], str | None]:
    """A process table where every pid started at started (None: no such process)"""

    def read(pid: int) -> str | None:
        return started

    return read


def log_of(git: Git, session: uuid.UUID = SESSION) -> Path:
    return state_dir(git) / SESSIONS / f"{session}.log"


@dataclass
class Spawned:
    """ClaudeCli's spawner and runner: records each detached command and answers `claude agents`"""

    commands: list[tuple[list[str], Path, Path]] = field(default_factory=list)
    envs: list[dict[str, str]] = field(default_factory=list)
    run: list[list[str]] = field(default_factory=list)

    def __call__(self, cmd: list[str], cwd: Path, log: Path, env: Mapping[str, str]) -> int:
        self.commands.append((cmd, cwd, log))
        self.envs.append(dict(env))
        return PID

    def runner(self, cmd: list[str], cwd: Path) -> str:
        self.run.append(cmd)
        if cmd[:2] == ["claude", "agents"]:
            return "[]"
        if cmd[:2] == ["claude", "--bg"]:
            return "started; claude attach s9\n"
        raise AssertionError(f"unexpected command {cmd}")


# S-005-1


def test_s005_1_mode_defaults_to_interactive_and_reads_what_is_given() -> None:
    assert agents("").mode is Mode.INTERACTIVE
    assert agents('mode = "interactive"\n').mode is Mode.INTERACTIVE
    assert agents('mode = "headless"\n').mode is Mode.HEADLESS


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ('mode = "auto"', "mode must be one of ['interactive', 'headless'], got 'auto'"),
        ('mode = "Headless"', "mode must be one of ['interactive', 'headless'], got 'Headless'"),
        ('mode = ""', "mode must be one of ['interactive', 'headless'], got ''"),
        ("mode = 1", "mode must be a string, got 1"),
        ("mode = true", "mode must be a string, got True"),
        ('mode = ["headless"]', "mode must be a string, got ['headless']"),
    ],
)
def test_s005_1_a_bad_mode_exits_2_naming_the_key(line: str, message: str) -> None:
    with pytest.raises(ShipmillError) as caught:
        agents(line + "\n")
    assert str(caught.value) == f"shipmill.toml [agents]: {message}"


def test_s005_1_mode_loads_from_the_config_file(tmp_path: Path) -> None:
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "shipmill.toml").write_text(
        whole('[agents]\nprompt = "/t"\nmode = "headless"\n'), encoding="utf-8"
    )
    assert gate_agents(tmp_path, "acme/app").mode is Mode.HEADLESS


# S-005-2


def test_s005_2_interactive_reads_the_state_without_the_trust_filter(checkout: Git) -> None:
    cmd = watch_words(REPO, checkout.root, StateRead())
    assert cmd == [REPO, "--repo-dir", str(checkout.root), "--json", "--sweep"]


# S-005-3


def test_s005_3_the_allowlist_is_exactly_the_specs() -> None:
    assert HEADLESS_TOOLS == (
        "Read Edit Write Glob Grep Skill Agent SendMessage ListAgents TodoWrite"
        " Read(~/.claude/plugins/cache/shipmill/**)"  # #2221: the installed plugin, read-only
        " Bash(gh *) Bash(git *) Bash(uv *) Bash(uvx *)"
    )


def test_2496_the_deny_list_is_exactly_the_agreed_tools() -> None:
    """#2496: an unattended session never schedules, wakes, triggers, notifies, or runs a
    workflow; SendMessage and ListAgents stay allowed, on the maintainer's answer"""
    assert HEADLESS_DENIED == (
        "AskUserQuestion CronCreate CronDelete ScheduleWakeup RemoteTrigger PushNotification Workflow"
    )
    allowed, denied = HEADLESS_TOOLS.split(), HEADLESS_DENIED.split()
    assert not set(allowed) & set(denied)
    assert {"SendMessage", "ListAgents"} <= set(allowed)


# #246: Claude Code stopped a headless session's background subagents 10 minutes after its last turn


GATE_ENV = {"PATH": "/opt/bin:/usr/bin", "HOME": "/Users/amy", "GH_CONFIG_DIR": "/Users/amy/.config/gh"}


def test_s062_11_the_headless_paragraph_ends_with_the_request_sentence() -> None:
    assert headless_paragraph("amy").endswith(
        " Before you end, every request to @amy in your final message is an issue or a needs-decision question on"
        " GitHub."
    )


def test_246_the_detached_process_runs_with_the_env_given(tmp_path: Path) -> None:
    log = tmp_path / "env.log"
    code = f"import os; print(repr(os.environ.get({BG_WAIT_CEILING!r})), os.environ.get('SHIPMILL_T'), flush=True)"
    env = {**os.environ, BG_WAIT_CEILING: "0", "SHIPMILL_T": "kept"}
    pid = spawn_detached([sys.executable, "-c", code], tmp_path, log, env)
    assert os.waitpid(pid, 0)[0] == pid
    assert log.read_text(encoding="utf-8") == "'0' kept\n"


# S-005-5


def test_s005_5_the_refused_flags_are_the_specs() -> None:
    assert set(HEADLESS_REFUSED) == {
        "--permission-mode",
        "--permission-prompts",
        "--dangerously-skip-permissions",
        "--allow-dangerously-skip-permissions",
        "--bg",
        "--background",
        "--session-id",
    }


# S-005-6


def test_s005_6_the_login_is_read_with_gh_api_user() -> None:
    asked: list[list[str]] = []

    def run(cmd: list[str], cwd: Path) -> str:
        asked.append(cmd)
        return "amy\n"

    assert host_login(Path("/w"), run) == "amy"
    assert asked == [["gh", "api", "user", "-q", ".login"]]


@pytest.mark.parametrize("printed", ["", "\n", "not a login\n", "amy@x\n", "a" * 40 + "\n"])
def test_s005_6_a_login_that_isnt_one_exits_2(printed: str) -> None:
    with pytest.raises(ShipmillError, match="not a GitHub login"):
        host_login(Path("/w"), lambda cmd, cwd: printed)


def test_s005_6_no_gh_exits_2() -> None:
    def missing(cmd: list[str], cwd: Path) -> str:
        raise FileNotFoundError(2, "No such file or directory", "gh")

    with pytest.raises(ShipmillError, match="gh is not on PATH"):
        host_login(Path("/w"), missing)


# S-005-11


def test_s005_11_watch_state_takes_the_flags_the_gate_passes(checkout: Git) -> None:
    ws = watch_out
    args = ws.arguments().parse_args(watch_words(REPO, checkout.root, StateRead(True, BOT)))
    assert (args.trusted_only, args.bot_login, args.json) == (True, BOT, True)


# S-005-19


def test_s005_19_the_session_runs_in_a_new_session_with_no_stdin_appending_its_log(tmp_path: Path) -> None:
    log = tmp_path / "state" / SESSIONS / "s.log"
    log.parent.mkdir(parents=True)
    log.write_text("earlier\n", encoding="utf-8")
    code = (
        "import os, sys;"
        "print('own session', os.getsid(0) == os.getpid(), flush=True);"
        "print('stdin empty', sys.stdin.read() == '', flush=True);"
        "print('to stderr', file=sys.stderr)"
    )
    pid = spawn_detached([sys.executable, "-c", code], tmp_path, log, os.environ)
    deadline = time.monotonic() + 20
    while "to stderr" not in log.read_text(encoding="utf-8"):
        assert time.monotonic() < deadline, log.read_text(encoding="utf-8")
        time.sleep(0.05)
    assert os.waitpid(pid, 0)[0] == pid
    assert log.read_text(encoding="utf-8") == "earlier\nown session True\nstdin empty True\nto stderr\n"


def test_s005_19_the_launch_returns_without_waiting_and_its_start_time_is_read(tmp_path: Path) -> None:
    begun = time.monotonic()
    pid = spawn_detached(["sleep", "30"], tmp_path, tmp_path / "sleep.log", os.environ)
    try:
        assert time.monotonic() - begun < 10
        started = start_time(pid)
        assert started and started == start_time(pid)
    finally:
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
    assert start_time(pid) is None


def test_s005_19_a_command_that_cant_start_exits_2(tmp_path: Path) -> None:
    with pytest.raises(ShipmillError, match="could not start"):
        spawn_detached([str(tmp_path / "no-claude"), "-p"], tmp_path, tmp_path / "x.log", os.environ)


# S-005-20


@pytest.mark.parametrize(
    "extra",
    [
        {"mode": "auto"},
        {"mode": "headless"},
        {"mode": "headless", "pid": PID},
        {"mode": "headless", "pid": "4242", "started": STARTED},
        {"mode": "headless", "pid": 0, "started": STARTED},
        {"mode": "headless", "pid": True, "started": STARTED},
        {"mode": "headless", "pid": PID, "started": 5},
        {"mode": "headless", "pid": PID, "started": ""},
    ],
)
def test_s005_20_a_malformed_headless_record_exits_2(checkout: Git, extra: dict[str, object]) -> None:
    path = state_dir(checkout) / RECORD
    path.parent.mkdir(parents=True)
    record = {"fingerprint": "f", "session": str(SESSION), "at": NOW.isoformat(), **extra}
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ShipmillError, match="is malformed"):
        load_launch(path)


def test_s005_20_a_headless_record_needs_a_uuid_session(checkout: Git) -> None:
    path = state_dir(checkout) / RECORD
    path.parent.mkdir(parents=True)
    record = {"fingerprint": "f", "session": "s1", "at": NOW.isoformat(), "mode": "headless", "pid": 1, "started": "x"}
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ShipmillError, match="is malformed"):
        load_launch(path)


@pytest.mark.parametrize("session", [5, None, ["x"]])
def test_s005_20_a_headless_record_whose_session_isnt_a_string_exits_2(checkout: Git, session: object) -> None:
    path = state_dir(checkout) / RECORD
    path.parent.mkdir(parents=True)
    record = {"fingerprint": "f", "session": session, "at": NOW.isoformat(), "mode": "headless", "pid": 1}
    path.write_text(json.dumps({**record, "started": "x"}), encoding="utf-8")
    with pytest.raises(ShipmillError, match="is malformed"):
        load_launch(path)


# S-005-21


def test_s005_21_launchd_abandons_the_process_group(tmp_path: Path) -> None:
    folder = tmp_path / "bin"
    folder.mkdir()
    for name in ("claude", "gh", "git", "uvx"):
        (folder / name).write_text("#!/bin/sh\n", encoding="utf-8")
        (folder / name).chmod(0o755)
    job = build(REPO, tmp_path / "gate", "x", [], tmp_path, str(folder), lambda _: False)
    assert plistlib.loads(job.document)["AbandonProcessGroup"] is True
