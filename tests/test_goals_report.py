"""Spec 112: `shipmill product plans` runs the wheel's script; `goals report` (spec 169, slice 13)
is `script retro gather --goals` with its GitHub reads the App's"""

import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.bundle import skills_dir
from shipmill.cli import _INTAKE_STATE, _parser, _plans_read
from shipmill.commands import goals_report, script_retro_gather
from shipmill.commands.script_metrics import Counted
from shipmill.commands.script_retro_gather import Asked
from shipmill.domain.grammar import RepoName
from shipmill.domain.measures.measured import Window
from shipmill.domain.measures.retro_weeks import WeekReport
from shipmill.errors import ReleaseError
from shipmill.forge import gh_call, person_reads
from shipmill.forge.person_reads import PersonReads
from shipmill.policy import goal_report
from shipmill.store.origin_head import state_folder

from . import verdicts
from .test_app import APP_ID, REPO, FakeSigner
from .test_app_gh import WITH_APP
from .test_read_as_app import TOKEN, ReadApi, api, home, reads_lines, repo
from .test_retro_gather import (
    FakeGit,
    GitHub,
    ago,
    as_json,
    as_text,
    comment,
    issue,
    merged,
    plan,
    product,
    ran,
    sources,
)
from .test_tick_read import TICK

REPORT = '{"goals": []}\n{"goal": "G-1"}\n'


class Runner:
    """The script's run: records each command and the folder it ran in, answers code"""

    def __init__(self, code: int = 0, out: str = REPORT, err: str = "") -> None:
        self.code, self.out, self.err = code, out, err
        self.runs: list[tuple[list[str], Path | None]] = []

    def __call__(self, cmd: list[str], cwd: Path | None) -> subprocess.CompletedProcess[str]:
        self.runs.append((cmd, cwd))
        return subprocess.CompletedProcess(cmd, self.code, self.out, self.err)


def _read(argv: list[str], runner: Runner) -> int:
    return _plans_read(_parser().parse_args(argv), lambda checkout, repo: runner)


def test_s112_23_product_plans_runs_intake_state_in_the_checkout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runner = Runner(code=1)
    assert _read(["product", "plans", "acme/widget", "--checkout", str(tmp_path)], runner) == 1
    [(cmd, cwd)] = runner.runs
    script = str(skills_dir().joinpath(*_INTAKE_STATE))
    assert cmd == [sys.executable, script, "acme/widget", "--plans", "--goals", "--json"]
    assert cwd == tmp_path
    assert capsys.readouterr().out == REPORT


def test_s112_23_product_plans_passes_bot_login_and_wip(capsys: pytest.CaptureFixture[str]) -> None:
    runner = Runner(code=2, out="", err="intake_state.py: error\n")
    assert _read(["product", "plans", "acme/widget", "--bot-login", "app[bot]", "--wip", "3"], runner) == 2
    [(cmd, cwd)] = runner.runs
    assert cmd[2:] == ["acme/widget", "--plans", "--goals", "--json", "--bot-login", "app[bot]", "--wip", "3"]
    assert cwd == Path(".")
    assert capsys.readouterr().err == "intake_state.py: error\n"


def test_the_scripts_ship_in_the_wheel_skills() -> None:
    assert skills_dir().joinpath(*_INTAKE_STATE).is_file()


@pytest.mark.parametrize("slug", ["widget", "acme/widget/extra", "acme/", "/widget", "acme/.."])
def test_a_malformed_repo_exits_before_any_run(slug: str) -> None:
    runner = Runner()
    with pytest.raises(ReleaseError, match="owner/name"):
        _read(["product", "plans", slug], runner)
    assert runner.runs == []


def test_a_checkout_that_is_no_folder_exits_before_any_run(tmp_path: Path) -> None:
    runner = Runner()
    with pytest.raises(ReleaseError, match="is not a folder"):
        _read(["product", "plans", "acme/widget", "--checkout", str(tmp_path / "missing")], runner)
    assert runner.runs == []


def test_product_plans_leaves_the_other_product_commands() -> None:
    assert _parser().parse_args(["product", "check"]).product == "check"


# -- goals report (spec 169, slice 13) -----------------------------------------------------------


@dataclass
class Seen:
    """The measures' stand-in: the environment each week's reads would run with"""

    envs: list[dict[str, str]] = field(default_factory=list)

    def __call__(self, repo: RepoName, window: Window, counted: Counted, graphql: object) -> WeekReport:
        self.envs.append(gh_call.environ_with({}))
        return WeekReport(window.start, window.end, ())


def as_app(root: Path, github: ReadApi, at_home: Path) -> goals_report.Settle:
    """The reads settled as the command settles them, GitHub, the home and the signer a test's"""

    def settled(checkout: Path, slug: str) -> PersonReads:
        environ = {"PATH": os.environ["PATH"]}
        return person_reads.settled(checkout, slug, state_folder(checkout), environ, at_home, github, FakeSigner())

    return settled


SERVED = product("G-1: Ship")


def test_s169_24_goals_report_is_the_gathers_goals_on_one_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pulls = [merged(20, ago(1), plan("G-1"))]
    given = sources(tmp_path, git=FakeGit(SERVED, entered=ago(100)), graphql=GitHub(pulls=pulls))
    host = PersonReads(None, None)
    found = goals_report.read(RepoName(REPO), tmp_path, frozenset(), lambda checkout, slug: host, given)
    told = as_json(found)
    asked = Asked(goals=goal_report.Bounds())
    gathered = as_json(script_retro_gather.read(RepoName(REPO), asked, tmp_path, given))
    assert (told.pop("command"), gathered.pop("command")) == ("goals report", "script retro gather")
    assert told == gathered and told["goals"]["goals"][0]["pulls"] == [20]
    assert "G-1" in as_text(found) and "#20" in as_text(found)
    assert capsys.readouterr().err == ""  # no App: no reads as line


def test_s112_22_goals_report_takes_a_checkout_and_each_bot(tmp_path: Path) -> None:
    """Each --bot is trusted as shipmill's own writer: its verdict counts, no other App's does"""
    serves = verdicts.verdict("implement", serves=("G-1",))
    issues = [
        issue(n, ago(1), comment(serves, ago(3), association="NONE", login=login, kind="Bot"))
        for n, login in ((10, "a"), (11, "b"), (12, "c"))
    ]
    given = sources(tmp_path, git=FakeGit(SERVED), graphql=GitHub(issues))
    bots = frozenset({"a[bot]", "b[bot]"})
    found = goals_report.read(RepoName(REPO), tmp_path, bots, lambda checkout, slug: PersonReads(None, None), given)
    assert found.goals is not None and found.goals.goals[0].issues == (10, 11)


def test_s112_17_goals_reports_reads_get_the_read_token_and_os_environ_gains_none(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, seen, before = repo(tmp_path), Seen(), dict(os.environ)
    given = sources(tmp_path, measure=seen, git=FakeGit(SERVED))
    settled = as_app(root, api(), home(tmp_path))
    found = goals_report.read(RepoName(REPO), root, frozenset(), settled, given)
    assert [env["GH_TOKEN"] for env in seen.envs] == [TOKEN, TOKEN]
    assert dict(os.environ) == before
    said = capsys.readouterr().err
    assert reads_lines(said) == [f"reads as app {APP_ID}"]
    assert TOKEN not in said and TOKEN not in as_text(found)
    # S-112-19: the next read command reuses the kept token, and asks for none
    github = api()
    goals_report.read(RepoName(REPO), root, frozenset(), as_app(root, github, home(tmp_path / "next")), given)
    assert github.posts == [] and seen.envs[-1]["GH_TOKEN"] == TOKEN


def test_s112_20_goals_report_without_the_key_or_outside_git_reads_as_the_host_saying_why(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plain = tmp_path / "plain"
    (plain / ".github").mkdir(parents=True)
    (plain / ".github" / "shipmill.toml").write_text(WITH_APP, encoding="utf-8")
    keyless = home(tmp_path, key=False)
    key = keyless / ".config" / "shipmill" / f"app-{APP_ID}.pem"
    outside = f"{plain.resolve()} is not a git checkout, so it has no state folder for the read token"
    for root, why in ((repo(tmp_path), str(key)), (plain, outside)):
        seen = Seen()
        given = sources(tmp_path, measure=seen, git=FakeGit(SERVED))
        goals_report.read(RepoName(REPO), root, frozenset(), as_app(root, api(), keyless), given)
        assert seen.envs == [gh_call.environ_with({})] * 2  # this process's own
        [line] = reads_lines(capsys.readouterr().err)
        assert line.startswith("reads as host: ") and why in line


def test_s112_21_a_broader_token_is_refused_and_goals_report_reads_as_the_host(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, seen = repo(tmp_path), Seen()
    broader = api(answer={"permissions": dict(TICK, contents="write")})
    given = sources(tmp_path, measure=seen, git=FakeGit(SERVED))
    goals_report.read(RepoName(REPO), root, frozenset(), as_app(root, broader, home(tmp_path)), given)
    [line] = reads_lines(capsys.readouterr().err)
    assert re.fullmatch(r"reads as host: [^\n]*contents: write, broader[^\n]*", line)
    assert all(env.get("GH_TOKEN") != TOKEN for env in seen.envs)


def test_s169_24_goals_report_refuses_a_checkout_that_is_no_folder(tmp_path: Path) -> None:
    missing = str(tmp_path / "missing")
    for argv in (("goals", "report", REPO, "--checkout", missing), ("--repo", missing, "goals", "report", REPO)):
        code, told = ran(*argv)
        assert (code, told["refusals"][0]["code"]) == (2, "BAD_ARGUMENTS")
        assert "is not a folder" in told["refusals"][0]["message"]
