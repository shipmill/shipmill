"""Spec 112: `goals report` (spec 169, slice 13) is `script retro gather --goals` with its GitHub reads the App's"""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.cli import _parser
from shipmill.commands import goals_report, script_retro_gather
from shipmill.commands.script_metrics import Counted
from shipmill.commands.script_retro_gather import Asked
from shipmill.domain.grammar import RepoName
from shipmill.domain.measures.measured import Window
from shipmill.domain.measures.retro_weeks import WeekReport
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


def test_product_plans_leaves_the_other_product_commands() -> None:
    assert _parser().parse_args(["product", "check"]).product == "check"


# -- goals report (spec 169, slice 13) -----------------------------------------------------------


@dataclass
class Seen:
    """The measures' stand-in: the environment each week's reads would run with"""

    envs: list[dict[str, str]] = field(default_factory=list)
    counted: list[Counted] = field(default_factory=list)

    def __call__(self, repo: RepoName, window: Window, counted: Counted, graphql: object) -> WeekReport:
        self.envs.append(gh_call.environ_with({}))
        self.counted.append(counted)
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


def test_3491_goals_report_counts_the_incidents_the_configs_label_names(tmp_path: Path) -> None:
    """[operate] incident_label at origin/HEAD, and `incident` without a config"""
    config = 'name = "demo"\nmode = "off"\n\n[operate]\nincident_label = "outage"\n'
    for files, label in (({**SERVED, ".github/shipmill.toml": config}, "outage"), (SERVED, "incident")):
        seen = Seen()
        given = sources(tmp_path, measure=seen, git=FakeGit(files))
        goals_report.read(RepoName(REPO), tmp_path, frozenset(), lambda checkout, slug: PersonReads(None, None), given)
        assert {counted.incident_label for counted in seen.counted} == {label}


@pytest.mark.parametrize(("line", "label"), [('"stop"', "stop"), ('""', None), (None, "release-blocker")])
def test_3553_goals_report_counts_the_blockers_the_configs_label_names(
    tmp_path: Path, line: str | None, label: str | None
) -> None:
    """[gates] blocker_label at origin/HEAD: none with the gate off, the default where it isn't set"""
    gates = "" if line is None else f"\n[gates]\nblocker_label = {line}\n"
    config = f'name = "demo"\nmode = "off"\n{gates}'
    seen = Seen()
    given = sources(tmp_path, measure=seen, git=FakeGit({**SERVED, ".github/shipmill.toml": config}))
    goals_report.read(RepoName(REPO), tmp_path, frozenset(), lambda checkout, slug: PersonReads(None, None), given)
    assert {counted.blocker_label for counted in seen.counted} == {label}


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
