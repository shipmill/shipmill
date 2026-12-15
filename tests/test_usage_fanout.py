"""Spec 157 (S-157-8 to S-157-11): `shipmill usage` reads the `/usage` probe the gate runs for a
paused credential, against [agents] fanout_usage, and the triage skills read it before they fan
out. claude is a file on a PATH the test names, and its output is faked through main's
usage_run seam: no real claude runs"""

import json
import re
import subprocess
import tomllib
from collections.abc import Mapping
from pathlib import Path

import pytest

from shipmill.agents import AgentsConfig, gh_identity_of
from shipmill.claude_pause import Fanout, Window, usage_room, usage_windows
from shipmill.cli import _parser, main
from shipmill.config import Table
from shipmill.errors import ReleaseError

ROOT = Path(__file__).resolve().parents[1]

USAGE = """\
Current session: 24% used · resets 5pm (Europe/Berlin)
Current week (all models): 81% used · resets Dec 20, 9am (Europe/Berlin)
Current week (Opus): 12.5% used
"""
LOW = "Current session: 10% used\nCurrent week (all models): 40% used\n"
API_KEY = "/usage is only available for subscription plans.\n"


class Claude:
    """A stand-in for `claude -p "/usage"`: the output it prints and the code it exits with,
    and each command and env it was run with"""

    def __init__(self, stdout: str, code: int = 0) -> None:
        self.stdout = stdout
        self.code = code
        self.calls: list[tuple[list[str], dict[str, str]]] = []

    def __call__(self, cmd: list[str], env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
        self.calls.append((cmd, dict(env)))
        return subprocess.CompletedProcess(cmd, self.code, stdout=self.stdout, stderr="")


def checkout(tmp_path: Path, agents: str | None) -> Path:
    """A checkout whose config has an [agents] section with these lines; None: no config file"""
    root = tmp_path / "repo"
    (root / ".github").mkdir(parents=True)
    if agents is not None:
        (root / ".github" / "shipmill.toml").write_text(f'[agents]\nprompt = "/t"\n{agents}', encoding="utf-8")
    return root


def path_with_claude(tmp_path: Path) -> str:
    folder = tmp_path / "bin"
    folder.mkdir()
    program = folder / "claude"
    program.write_text("#!/bin/sh\nexit 99\n", encoding="utf-8")  # never run: usage_run stands in
    program.chmod(0o755)
    return str(folder)


def usage(
    tmp_path: Path, agents: str | None, claude: Claude, *flags: str, path: str | None = None
) -> tuple[int, Claude]:
    root = checkout(tmp_path, agents)
    found = path_with_claude(tmp_path) if path is None else path
    code = main(["usage", "--repo", str(root), *flags], environ={"PATH": found}, usage_run=claude)
    return code, claude


def printed(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    out: dict[str, object] = json.loads(capsys.readouterr().out)
    return out


def test_s157_8_a_window_at_the_threshold_says_no_fanout(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, claude = usage(tmp_path, "fanout_usage = 81\n", Claude(USAGE), "--json")
    assert code == 0
    assert printed(capsys) == {
        "windows": [
            {"name": "session", "used": 24},
            {"name": "week (all models)", "used": 81},
            {"name": "week (Opus)", "used": 12.5},
        ],
        "threshold": 81,
        "fanout": False,
    }
    [(cmd, _env)] = claude.calls
    assert cmd == [str(tmp_path / "bin" / "claude"), "-p", "/usage"]  # the gate's own probe (spec 089)


def test_s157_8_every_window_below_the_threshold_fans_out(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, _ = usage(tmp_path, "fanout_usage = 80\n", Claude(LOW), "--json")
    assert code == 0
    assert printed(capsys) == {
        "windows": [{"name": "session", "used": 10}, {"name": "week (all models)", "used": 40}],
        "threshold": 80,
        "fanout": True,
    }


@pytest.mark.parametrize("agents", ["", None], ids=["no key", "no config"])
def test_s157_8_without_fanout_usage_there_is_no_threshold_and_it_fans_out(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], agents: str | None
) -> None:
    full = "Current session: 100% used\nCurrent week (all models): 99% used\n"
    code, _ = usage(tmp_path, agents, Claude(full), "--json")
    assert code == 0
    found = printed(capsys)
    assert found["threshold"] is None
    assert found["fanout"] is True
    assert found["windows"] == [{"name": "session", "used": 100}, {"name": "week (all models)", "used": 99}]


def test_s157_8_the_text_prints_a_line_per_window_then_fanout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _ = usage(tmp_path, "fanout_usage = 80\n", Claude(USAGE))
    assert code == 0
    assert capsys.readouterr().out.splitlines() == [
        "session: 24% used",
        "week (all models): 81% used",
        "week (Opus): 12.5% used",
        "fanout: no",
    ]


@pytest.mark.parametrize(
    "claude",
    [Claude(API_KEY), Claude("garbled \x1b[0m output\n"), Claude(""), Claude(USAGE, code=1)],
    ids=["api key", "unreadable", "empty", "claude failed"],
)
def test_s157_9_no_window_read_fans_out_and_exits_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], claude: Claude
) -> None:
    code, _ = usage(tmp_path, "fanout_usage = 80\n", claude)
    assert code == 0
    assert capsys.readouterr().out == "fanout: yes (no window read)\n"
    code, _ = usage(tmp_path / "json", "fanout_usage = 80\n", claude, "--json")
    assert code == 0
    assert printed(capsys) == {"windows": [], "threshold": 80, "fanout": True}


def test_s157_9_no_claude_on_path_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    empty = tmp_path / "nothing"
    empty.mkdir()
    claude = Claude(USAGE)
    code, _ = usage(tmp_path, "fanout_usage = 80\n", claude, "--json", path=str(empty))
    assert code == 2
    assert claude.calls == []
    said = capsys.readouterr()
    assert said.out == ""
    assert "claude isn't on PATH; fix: put claude on PATH" in said.err  # Q-1: exit 2 names the fix


def agents(text: str) -> AgentsConfig:
    return AgentsConfig.parse(Table(tomllib.loads('[agents]\nprompt = "/t"\n' + text), "shipmill.toml").table("agents"))


def test_s157_10_fanout_usage_has_no_default_and_reads_a_whole_percent() -> None:
    assert agents("").fanout_usage is None
    assert agents("fanout_usage = 1\n").fanout_usage == 1
    assert agents("fanout_usage = 80\n").fanout_usage == 80
    assert agents("fanout_usage = 100\n").fanout_usage == 100


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("fanout_usage = 0", "fanout_usage must be in 1..100, got 0"),
        ("fanout_usage = 101", "fanout_usage must be in 1..100, got 101"),
        ("fanout_usage = -5", "fanout_usage must be in 1..100, got -5"),
        ("fanout_usage = 80.0", "fanout_usage must be an integer, got 80.0"),
        ("fanout_usage = 79.5", "fanout_usage must be an integer, got 79.5"),
        ("fanout_usage = true", "fanout_usage must be an integer, got True"),
        ('fanout_usage = "80"', "fanout_usage must be an integer, got '80'"),
    ],
)
def test_s157_10_a_value_not_a_whole_number_from_1_to_100_is_refused_naming_the_key(line: str, message: str) -> None:
    with pytest.raises(ReleaseError) as refused:
        agents(line + "\n")
    assert str(refused.value) == f"shipmill.toml [agents]: {message}"


def test_s157_10_shipmill_gh_and_usage_read_the_key_and_a_bad_one_stops_usage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert gh_identity_of(checkout(tmp_path / "set", "fanout_usage = 80\n")).fanout_usage == 80
    assert gh_identity_of(checkout(tmp_path / "unset", "")).fanout_usage is None
    claude = Claude(USAGE)
    with pytest.raises(ReleaseError, match=r"\[agents\]: fanout_usage must be in 1\.\.100, got 0"):
        usage(tmp_path / "bad", "fanout_usage = 0\n", claude, "--json")
    assert claude.calls == []  # the config is read before the probe runs


def test_s157_10_a_config_without_the_key_loads_as_before(tmp_path: Path) -> None:
    root = checkout(tmp_path, 'mode = "headless"\nclaim_minutes = 90\n')
    loaded = AgentsConfig.load(root)
    assert loaded.fanout_usage is None
    assert loaded.claim_minutes == 90


SKILLS = {
    "github-issue-triage": ("### 4. Dispatch implementers", "### 5."),
    "github-pr-triage": ("### 2. Review", "### 3."),
}


@pytest.mark.parametrize("skill", sorted(SKILLS))
def test_s157_11_the_dispatch_step_reads_usage_before_fanning_out(skill: str) -> None:
    text = (ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    start, end = SKILLS[skill]
    step = " ".join(text[text.index(start) : text.index(end, text.index(start))].split())
    agent = "implementer" if skill == "github-issue-triage" else "reviewer"
    assert f"Before dispatching more than one {agent}, run `uvx shipmill==<version> usage --json`" in step
    assert re.search(rf"When its `fanout` is false, .*dispatch one {agent} at a time", step)


def test_the_windows_parser_is_the_gates_probe_parser() -> None:
    """The gate's room reading (spec 089) and usage's windows read the same lines"""
    assert usage_windows(USAGE) == (Window("session", 24), Window("week (all models)", 81), Window("week (Opus)", 12.5))
    assert usage_windows(API_KEY) == ()
    assert usage_room(USAGE) is True
    assert usage_room("Current session: 100% used\n") is False
    assert usage_room(API_KEY) is None
    assert Fanout((Window("session", 80),), 80).fanout is False
    assert Fanout((Window("session", 79.9),), 80).fanout is True


def test_usage_is_a_subcommand_in_the_help() -> None:
    assert "usage" in _parser().format_help()
    assert "\n  usage " in (_parser().description or "")
