"""`script retro gather` and `goals report` (spec 169, slice 13): the two weeks beside each other, the
report per goal (specs 027 and 066), the decision policy's counts (specs 030 and 058), the review
records (spec 075), the closed weeks' cache and the host's report lock (spec 112), from fixtures"""

import datetime as dt
import hashlib
import io
import json
import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest

from shipmill import commands, present
from shipmill.commands import entry
from shipmill.commands import script_retro_gather as retro
from shipmill.commands.script_metrics import PLAIN, Counted
from shipmill.commands.script_retro_gather import Asked, Decisions, Gathered, Sources
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.codec import CommentRef
from shipmill.domain.measures import decision_tally, retro_weeks
from shipmill.domain.measures import weekly as measures
from shipmill.domain.measures.decision_tally import Asked as AskedCount
from shipmill.domain.measures.decision_tally import Bounds, Talk, ZoneLevel, ZoneWeek
from shipmill.domain.measures.goal_rows import Statistic, Status
from shipmill.domain.measures.goal_work import plan_serves, served, spec_goals
from shipmill.domain.measures.measured import Window
from shipmill.domain.measures.retro_weeks import WeekReport
from shipmill.domain.measures.weekly import Durations, Measure, Unit
from shipmill.forge import gh_call
from shipmill.forge import retro_reads as reads
from shipmill.host.origin_head import state_folder
from shipmill.policy import direction, goal_report
from shipmill.policy.decide import zones
from shipmill.policy.direction import Comparison, Metric
from shipmill.policy.goal_status import LEAD_TIME_STAGES, SOURCES, grew_most, met_streaks, reading
from shipmill.policy.role_flags import maintainer_logins
from shipmill.store import report_lock, week_measures
from shipmill.store.week_measures import WeekMeasures
from shipmill.views import View

from . import questions, reviews, threads, verdicts
from . import test_metrics as tm
from .test_v2_imports import imports, under

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
END = dt.datetime(2026, 10, 4, tzinfo=dt.UTC)
START = END - dt.timedelta(days=7)
SHA = "a" * 40
REPO = RepoName("o/r")
BOT = "shipmill-app"
BOTS = frozenset({f"{BOT}[bot]"})
APP = Counted(bots=BOTS)


# -- fixtures ------------------------------------------------------------------------------------


def iso(moment: dt.datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def ago(n: float) -> str:
    return iso(END - dt.timedelta(days=n))


def ratio(name: str, value: float | None) -> Measure:
    text = "no data" if value is None else f"{value:.0%}"
    return Measure(name, value, Unit.RATIO, text, "")


def hours(name: str, median: float | None, p90: float | None = None) -> Durations:
    if median is None:
        return Durations(name, None, Unit.HOURS, "no data", "", None, 0)
    top = p90 or median
    return Durations(name, median, Unit.HOURS, f"median {median:.1f} h, p90 {top:.1f} h", "", top, 1)


def comment(body: str, when: str, association: str = "OWNER", login: str = "amy", kind: str = "User") -> dict[str, Any]:
    return {
        "body": body,
        "createdAt": when,
        "authorAssociation": association,
        "author": {"__typename": kind, "login": login},
    }


def bot(body: str, when: str) -> dict[str, Any]:
    return comment(body, when, association="NONE", login=BOT, kind="Bot")


def issue(number: int, closed: str | None, *comments: dict[str, Any], reason: str = "COMPLETED") -> dict[str, Any]:
    return {
        "number": number,
        "state": "CLOSED" if closed else "OPEN",
        "stateReason": reason if closed else None,
        "closedAt": closed,
        "comments": {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": list(comments)},
    }


def merged(number: int, when: str, body: str, *messages: str) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"PR {number}",
        "url": f"https://github.com/o/r/pull/{number}",
        "body": body,
        "updatedAt": when,
        "mergedAt": when,
        "commits": {
            "pageInfo": {"hasNextPage": False, "endCursor": None},
            "nodes": [{"commit": {"message": m}} for m in messages],
        },
    }


def closed_pull(number: int, merged: str | None, closed: str, *reviews: tuple[str, str]) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"PR {number}",
        "url": f"https://github.com/o/r/pull/{number}",
        "mergedAt": merged,
        "closedAt": closed,
        "reviews": [{"author": {"login": login}, "state": state} for login, state in reviews],
    }


def plan(serves: str) -> str:
    return f"## Plan\n\n- Serves: {serves}\n- Files: a\n- Order: b\n- Proof: c\n\nSummary"


def connection(nodes: Sequence[dict[str, Any]]) -> dict[str, Any]:
    return {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": list(nodes)}


def done(stdout: str = "", code: int = 0, stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, stdout, stderr)


@dataclass
class GitHub:
    """GraphQL's answers by query, and the older pages of an item's connection by its number"""

    issues: Sequence[dict[str, Any]] = ()
    pulls: Sequence[dict[str, Any]] = ()
    older: Mapping[int, list[dict[str, Any]]] = field(default_factory=dict)
    asked: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def __call__(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        self.asked.append((query, dict(variables)))
        if query in (reads.ISSUES, reads.ISSUE_THREADS):
            return {"data": {"repository": {"issues": connection(self.issues)}}}
        if query in (reads.MERGED, reads.PULL_THREADS, reads.REVIEW_PULLS):
            return {"data": {"repository": {"pullRequests": connection(self.pulls)}}}
        page = {
            "pageInfo": {"hasPreviousPage": False, "startCursor": None},
            "nodes": self.older[variables["number"]],
        }
        item, key = {
            reads.ISSUE_COMMENTS: ("issue", "comments"),
            reads.PULL_COMMENTS: ("pullRequest", "comments"),
            reads.PULL_REVIEWS: ("pullRequest", "reviews"),
        }[query]
        return {"data": {"repository": {item: {key: page}}}}

    @property
    def queries(self) -> list[str]:
        return [query for query, _ in self.asked]


@dataclass
class FakeGit:
    """git in a checkout whose origin/HEAD is SHA with these files; state is its state folder's
    parent, none for a folder outside git"""

    files: Mapping[str, str] = field(default_factory=dict)
    entered: str = ""
    origin: subprocess.CompletedProcess[str] = field(default_factory=lambda: done(f"{SHA}\n"))
    ran: list[list[str]] = field(default_factory=list)

    def __call__(self, checkout: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        self.ran.append(list(args))
        if "--git-common-dir" in args:
            return done(code=128, stderr="fatal: not a git repository\n")
        if args[0] == "rev-parse":
            return self.origin
        if args[0] == "ls-tree":
            return done("".join(f"100644 blob {SHA}\t{name}\0" for name in sorted(self.files)))
        if args[0] == "show":
            commit, name = args[1].split(":", 1)
            assert commit == SHA
            return done(self.files[name])
        assert args[0] == "log", args
        return done(self.entered)


@dataclass
class Weeks:
    """The measures of each window asked for: one report's for each week back from the first"""

    found: Sequence[tuple[Measure, ...]] = ((),)
    asked: list[Window] = field(default_factory=list)

    def __call__(self, repo: RepoName, window: Window, counted: Counted, graphql: object) -> WeekReport:
        given = self.found[min(len(self.asked), len(self.found) - 1)]
        self.asked.append(window)
        return WeekReport(window.start, window.end, given)


def no_pulls(args: list[str]) -> subprocess.CompletedProcess[str]:
    assert args[:2] == ["pr", "list"]
    return done("[]")


def sources(lock: Path, **changes: Any) -> Sources:
    values = {"measure": Weeks(), "graphql": GitHub(), "command": no_pulls, "git": FakeGit(), "now": lambda: END}
    return Sources(**{**values, "lock": lock / "report.lock", **changes})


def as_json(found: Gathered) -> dict[str, Any]:
    """What the command prints under --json"""
    read: dict[str, Any] = json.loads(present.render(found, present.Format.JSON, view=View.of(found)))
    return read


def as_text(found: Gathered) -> str:
    return present.render(found, present.Format.TEXT, view=View.of(found))


def ran(*argv: str) -> tuple[int, dict[str, Any]]:
    """`shipmill <argv>` as the CLI's runner runs it: its exit code and its JSON"""
    found = commands.find(argv)
    assert found is not None
    out = io.StringIO()
    with gh_call.executing(no_pulls):  # a bad argument is refused before any read
        code = entry.execute(found, out, io.StringIO())
    return code, json.loads(out.getvalue())


def product(*goals: str) -> dict[str, str]:
    """docs/product.md with these goals, each its line after `- `, a measure on a line under it"""
    listed = "\n".join(f"- {goal}" for goal in goals)
    text = f"# Acme\n\n## Mission\n\nShip.\n\n## Users\n\n- U-1: A buyer\n\n## Goals\n\n{listed}\n"
    return {"docs/product.md": f"{text}\n## Non-goals\n\n## Quality bar\n\n- Q-1: Tested\n"}


GOALS = Asked(counted=APP, goals=goal_report.Bounds())
DECIDED = Asked(counted=APP, decisions=Decisions())


# -- the two weeks --------------------------------------------------------------------------------


def test_refused_and_reworked_pulls_are_the_windows() -> None:
    pulls = [
        closed_pull(1, None, ago(2)),  # refused
        closed_pull(2, None, ago(9)),  # refused before the window
        closed_pull(3, ago(1), ago(1), ("bob", "CHANGES_REQUESTED"), ("bob", "APPROVED"), ("amy", "CHANGES_REQUESTED")),
        closed_pull(4, ago(1), ago(1), ("bob", "APPROVED")),  # merged as first reviewed
        closed_pull(5, ago(8), ago(8), ("bob", "CHANGES_REQUESTED")),  # merged before the window
    ]
    refused, reworked = retro_weeks.classify(pulls, Window(START, END))
    assert [(p.number, p.why) for p in refused] == [(1, "closed without a merge")]
    assert [(p.number, p.why) for p in reworked] == [(3, "changes requested by @amy, @bob")]


def test_the_windows_compare_measure_by_measure() -> None:
    def week(*pairs: tuple[str, str]) -> WeekReport:
        return WeekReport(START, END, tuple(Measure(name, None, Unit.COUNT, text, "") for name, text in pairs))

    previous = week(("Lead time for changes", "median 2.0 d"), ("Deploy frequency", "no data"))
    current = week(("Deploy frequency", "1.0 per week"), ("Lead time for changes", "median 1.0 d"))
    assert [(c.measure, c.previous, c.current) for c in retro_weeks.compare(previous, current)] == [
        ("Deploy frequency", "no data", "1.0 per week"),
        ("Lead time for changes", "median 2.0 d", "median 1.0 d"),
    ]
    with pytest.raises(ShipmillError, match="the earlier window has no Deploy frequency"):
        retro_weeks.compare(week(), current)


def test_s169_24_gather_prints_the_weeks_the_pulls_and_null_for_a_report_not_asked_for(tmp_path: Path) -> None:
    listed: list[list[str]] = []

    def gh(args: list[str]) -> subprocess.CompletedProcess[str]:
        listed.append(args)
        return done(
            json.dumps([closed_pull(1, None, ago(2)), closed_pull(3, ago(1), ago(1), ("bob", "CHANGES_REQUESTED"))])
        )

    github, git = GitHub(), FakeGit()
    measured = Weeks([(ratio("Human touch", 0.1),), (ratio("Human touch", 0.5),)])
    given = sources(tmp_path, measure=measured, command=gh, graphql=github, git=git)
    found = retro.read(REPO, Asked(), tmp_path, given)
    told = as_json(found)
    assert (told["ok"], told["command"], told["repo"], told["days"]) == (True, "script retro gather", "o/r", 7)
    assert told["metrics"] == [{"measure": "Human touch", "previous": "50%", "current": "10%"}]
    assert [p["number"] for p in told["refused"]] == [1] and [p["number"] for p in told["reworked"]] == [3]
    assert (told["goals"], told["decisions"], told["reviews"]) == (None, None, None)  # S-027-7
    assert github.asked == [] and git.ran == [["rev-parse", "--path-format=absolute", "--git-common-dir"]]
    assert listed[0][listed[0].index("--search") + 1] == "closed:>=2026-09-27"
    assert as_text(found).splitlines() == [
        "o/r: the 7 days to 2026-10-04 00:00 UTC, against the 7 days before",
        "  Human touch            50%                          -> 10%",
        "Refused: 1",
        "  #1 PR 1 (closed without a merge) https://github.com/o/r/pull/1",
        "Reworked: 1",
        "  #3 PR 3 (changes requested by @bob) https://github.com/o/r/pull/3",
    ]


def test_s169_24_500_closed_pulls_are_refused_never_cut(tmp_path: Path) -> None:
    many = json.dumps([closed_pull(n, None, ago(2)) for n in range(reads.PULL_LIMIT)])
    with pytest.raises(ShipmillError, match=r"o/r closed 500\+ pull requests since 2026-09-27; use a shorter --days"):
        retro.read(REPO, Asked(), tmp_path, sources(tmp_path, command=lambda args: done(many)))


@pytest.mark.parametrize("words", [("script", "retro", "gather"), ("goals", "report")])
def test_s169_24_both_run_from_commands_and_refuse_a_bad_argument_before_any_read(
    words: tuple[str, ...], tmp_path: Path
) -> None:
    for slug in ("widget", "acme/widget/extra", "acme/", "/widget", "acme/.."):
        code, told = ran(*words, slug)
        assert (code, told["refusals"][0]["code"]) == (2, "BAD_ARGUMENTS"), slug
        assert "owner/name" in told["refusals"][0]["message"], slug
    code, told = ran(*words)
    assert (code, told["refusals"][0]["code"]) == (2, "BAD_ARGUMENTS")


def test_s169_24_the_old_parser_and_the_script_table_know_neither() -> None:
    """S-169-2: the command is the moved one's alone; the rest of `script retro` moved in slice 14"""
    from shipmill import script_commands

    assert "retro" not in script_commands.COMMANDS[script_commands.SCRIPT]
    gather = commands.find(["script", "retro", "gather", "o/r"])
    assert gather is not None and gather.module == "script_retro_gather"


# -- the report per goal (spec 027) -------------------------------------------------------------


def test_s027_7_no_direction_reports_false(tmp_path: Path) -> None:
    found = retro.read(REPO, GOALS, tmp_path, sources(tmp_path))
    assert as_json(found)["goals"]["direction"] is False
    assert "No direction (docs/product.md): no per-goal report" in as_text(found)


def test_s027_7_a_checkout_without_origin_head_is_refused_naming_the_fix(tmp_path: Path) -> None:
    for asked in (GOALS, DECIDED):
        with pytest.raises(ShipmillError) as refused:
            retro.read(REPO, asked, tmp_path, sources(tmp_path, git=FakeGit(origin=done(code=1))))
        assert refused.value.fix is not None
        assert "fetch origin" in refused.value.fix and "remote set-head origin --auto" in refused.value.fix


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def test_s027_7_a_checkout_behind_origin_head_gathers_origin_heads_files(tmp_path: Path) -> None:
    """#1876: a shared main copy lags its origin/main for minutes after another worktree
    fetches; gather reads the direction, the specs, the config, and the goals' history at
    origin/HEAD's commit, so the checkout's own HEAD and working tree no longer matter"""
    repo = tmp_path / "main-copy"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
        git(repo, "config", key, value)

    def commit(files: Mapping[str, str], when: str) -> None:
        for name, text in files.items():
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(text, encoding="utf-8")
        git(repo, "add", "-A")
        dated = {**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
        hooks = f"core.hooksPath={tmp_path / 'no-hooks'}"
        subprocess.run(["git", "-C", str(repo), "-c", hooks, "commit", "-q", "-m", when], env=dated, check=True)

    config = 'name = "acme"\nmode = "off"\n\n[decisions]\nveto_hours = {}\n'
    commit(
        {"README.md": "old\n", ".github/shipmill.toml": config.format(6)},
        iso(START - dt.timedelta(days=40)),
    )
    behind = git(repo, "rev-parse", "HEAD")
    spec = "# S-007: Thing\n\nserves: G-1\n\n## Issues\n\n- #15: S-007-1\n"
    commit(
        {**product("G-1: Ship"), "docs/specs/007-thing.md": spec, ".github/shipmill.toml": config.format(12)},
        iso(END - dt.timedelta(days=30)),
    )
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    git(repo, "reset", "-q", "--hard", behind)  # another worktree's fetch moved origin/main only
    (repo / ".github" / "shipmill.toml").write_text(config.format(3), encoding="utf-8")

    from shipmill.host.origin_head import run_git

    asked = replace(GOALS, goals=goal_report.Bounds(stalled_weeks=1), decisions=Decisions())
    given = sources(tmp_path, git=run_git)
    told = as_json(retro.read(REPO, asked, repo, given))
    goals = told["goals"]["goals"]
    assert [(g["id"], g["stalled"]) for g in goals] == [("G-1", True)]  # listed 30 days ago, at origin/HEAD only
    assert told["decisions"]["veto_hours"] == 12
    with_spec = replace(given, graphql=GitHub(issues=[issue(15, ago(1))]))
    row = as_json(retro.read(REPO, GOALS, repo, with_spec))["goals"]["goals"][0]
    assert row["issues"] == [15]  # the spec's issue, read at origin/HEAD
    assert git(repo, "rev-parse", "HEAD") == behind and git(repo, "status", "--porcelain") == "M .github/shipmill.toml"


def test_s027_7_a_direction_that_breaks_a_rule_is_refused_naming_the_check(tmp_path: Path) -> None:
    broken = FakeGit({"docs/product.md": "# Broken\n"})
    with pytest.raises(ShipmillError) as refused:
        retro.read(REPO, GOALS, tmp_path, sources(tmp_path, git=broken))
    assert refused.value.fix == f"run `product check --ref origin/HEAD --repo {tmp_path}`"
    assert "docs/product.md" in str(refused.value)


def test_a_components_retro_reads_its_own_goals_so_an_unreadable_home_never_stops_it(tmp_path: Path) -> None:
    """#1417: the report per goal reads only the repo's own goals; a component's product home is
    never asked for, so one it can't read (S-071-7) no longer stops the retro"""
    config = 'name = "part"\nmode = "off"\n\n[product]\nhome = "acme/home"\n'
    files = {**product("G-1: Ship"), ".github/shipmill.toml": config}
    github = GitHub()
    found = retro.read(REPO, GOALS, tmp_path, sources(tmp_path, git=FakeGit(files), graphql=github))
    assert found.goals is not None and [g.id for g in found.goals.goals] == ["G-1"]
    assert {(v["owner"], v["name"]) for _, v in github.asked} == {("o", "r")}


def test_s027_8_work_counts_under_the_goals_its_trusted_verdict_spec_or_plan_names() -> None:
    specs = {
        "007-thing.md": "# S-007: Thing\n\nstatus: approved\nserves: G-2\n\n## Problem\n\n## Issues\n\n"
        "- o/r#14: S-007-1\n- #15: S-007-2\n- other/repo#16: S-007-3\n",
    }
    by_spec = spec_goals(specs, "o/r")
    assert by_spec == {14: {"G-2"}, 15: {"G-2"}}
    issues = [
        # the latest trusted verdict names G-1; a newer outsider's verdict naming G-3 is ignored
        issue(
            10,
            ago(1),
            comment(verdicts.verdict("implement", serves=("G-1",)), ago(3)),
            comment(verdicts.verdict("implement", serves=("G-3",)), ago(2), association="NONE"),
        ),
        # the --bot App's verdict counts; spec 160: a verdict's serves names goals alone, so the
        # quality bar is a plan's
        issue(11, ago(2), bot(verdicts.verdict("implement", serves=("G-1",)), ago(3))),
        issue(12, ago(2), comment(verdicts.verdict("implement", serves=("G-1",)), iso(START)), reason="NOT_PLANNED"),
        issue(13, None, comment(verdicts.verdict("implement", serves=("G-1",)), iso(START))),  # still open
        issue(14, ago(9)),  # a listed build issue, the week before
        issue(15, ago(1), comment(verdicts.verdict("feature", "."), iso(START), association="NONE")),
    ]
    pulls = [
        merged(20, ago(1), plan("G-1, G-2")),
        merged(21, ago(1), plan("quality bar")),
        merged(22, ago(8), plan("G-1")),
        merged(23, ago(1), "no plan; Serves: G-1"),
    ]
    week, before = served(issues, pulls, retro_weeks.weeks(END, 7, 2), by_spec, BOTS)
    assert (week.issues.get("G-1"), week.pulls.get("G-1")) == ([10, 11], [20])
    assert (week.issues.get("G-2"), week.pulls.get("G-2")) == ([15], [20])
    assert not week.any("G-3")
    assert (week.issues.get("quality bar", []), week.pulls.get("quality bar")) == ([], [21])
    assert (before.counts("G-1").issues, before.counts("G-1").pulls) == (0, 1)
    assert (before.counts("G-2").issues, before.counts("G-2").pulls) == (1, 0)


def test_s169_24_a_verdicts_author_is_trusted_by_write_access(tmp_path: Path) -> None:
    """D-223 (#3299): a verdict whose author's association reads NONE counts with write access"""
    serves = verdicts.verdict("implement", serves=("G-1",))
    issues = [
        issue(n, ago(1), comment(serves, ago(3), association="NONE", login=login))
        for n, login in ((10, "wes"), (11, "rita"))
    ]

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        assert cmd[2].endswith("/permission"), cmd
        return done(json.dumps({"permission": "write" if "/wes/" in cmd[2] else "read"}))

    given = sources(tmp_path, git=FakeGit(product("G-1: Ship")), graphql=GitHub(issues))
    with gh_call.executing(execute):
        found = retro.read(REPO, GOALS, tmp_path, given)
    assert found.goals is not None and found.goals.goals[0].issues == (10,)


def test_s027_8_a_plan_is_read_as_the_gate_reads_it() -> None:
    assert plan_serves(plan("G-1, quality bar")) == {"G-1", "quality bar"}
    assert plan_serves("```\n## Plan\n- Serves: G-1\n```") == set()  # in a fence
    assert plan_serves(plan("G-1") + "\n" + plan("G-2")) == set()  # two plans
    assert plan_serves(None) == set()


def test_a_plan_serving_quality_bar_ids_counts_as_the_quality_bar() -> None:
    """#1016: the gate passes `Q-6` and `quality bar (Q-4, Q-6)`; the retro rows them as the quality bar"""
    assert plan_serves(plan("Q-6")) == {"quality bar"}
    assert plan_serves(plan("G-1, quality bar (Q-4, Q-6)")) == {"G-1", "quality bar"}


def target(metric: str, comparison: str, value: float) -> direction.Measure:
    """A goal's measure line, its target in the metric's own unit"""
    of = Metric(metric)
    return direction.Measure(of, Comparison(comparison), value, f"{metric} {comparison} x")


def week_of(*found: Measure, end: dt.datetime = END) -> WeekReport:
    return WeekReport(end - dt.timedelta(days=7), end, found)


def test_s027_9_status_compares_in_the_metrics_unit() -> None:
    week = week_of(hours("Issue to release", 20.0, 40.0), ratio("Human touch", 0.2), hours("Time to restore", None))

    def read(measure: direction.Measure | None) -> tuple[str, float | None, str | None]:
        found = reading(measure, week)
        return found.status.value, found.value, found.text

    assert read(target("issue_to_release_median", "<", 24.0)) == ("met", 20.0, "median 20.0 h")
    assert read(target("issue_to_release_p90", "<", 24.0)) == ("not met", 40.0, "p90 40.0 h")
    assert read(target("human_touch", "<=", 0.2)) == ("met", 0.2, "20%")
    assert read(target("time_to_restore_median", "<", 4.0)) == ("no data", None, "no data")
    assert read(None) == ("no measure", None, None)


def goals_of(*goals: str) -> tuple[direction.DirectionItem, ...]:
    found = direction.read(product(*goals).get, "here")
    assert found.direction is not None, found.problems
    return found.direction.goals


TOUCH = "G-1: Ship\n  measure: human_touch <= 20%"


def test_s027_9_met_weeks_counts_back_and_asks_only_while_a_goal_is_met() -> None:
    values = [0.1, 0.2, 0.5, 0.1, 0.1]
    asked: list[int] = []

    def back(k: int) -> WeekReport:
        asked.append(k)
        return week_of(ratio("Human touch", values[k]), end=END - dt.timedelta(days=7 * k))

    assert met_streaks(goals_of(TOUCH, "G-2: Grow"), back, 5) == {"G-1": 2}
    assert asked == [0, 1, 2]
    asked.clear()
    assert met_streaks(goals_of("G-2: Grow"), back, 5) == {}
    assert asked == []


def test_s027_9_no_measure_runs_no_extra_week_and_a_measure_does(tmp_path: Path) -> None:
    plain, measured = Weeks([(ratio("Human touch", 0.1),)]), Weeks([(ratio("Human touch", 0.1),)])
    retro.read(REPO, GOALS, tmp_path, sources(tmp_path, measure=plain, git=FakeGit(product("G-1: Ship"))))
    assert len(plain.asked) == 2
    given = sources(tmp_path, measure=measured, git=FakeGit(product(TOUCH)))
    found = retro.read(REPO, GOALS, tmp_path, given)
    assert len(measured.asked) == 4
    # each earlier week ends where the later starts
    assert all(later.start == earlier.end for later, earlier in zip(measured.asked, measured.asked[1:], strict=False))
    assert found.goals is not None
    assert (found.goals.goals[0].status, found.goals.goals[0].met_weeks) == (Status.MET, 4)


def test_s027_10_a_goal_unserved_for_the_weeks_is_stalled_unless_it_is_new(tmp_path: Path) -> None:
    pulls = [merged(30, ago(16), plan("G-2"))]  # G-2 served three weeks back
    for entered, stalled in ((ago(30), True), (ago(10), False)):
        checkout = FakeGit(product("G-1: Ship", "G-2: Grow"), entered=f"{entered}\n{iso(END)}")
        found = retro.read(REPO, GOALS, tmp_path, sources(tmp_path, git=checkout, graphql=GitHub(pulls=pulls)))
        assert found.goals is not None
        one, two = found.goals.goals
        assert (one.stalled, one.weeks_unserved) == (stalled, 3)
        assert (two.stalled, two.weeks_unserved) == (False, 2)
        assert one.status is Status.NO_MEASURE
        assert [c for c in checkout.ran if c[0] == "log"] == [
            ["log", "--reverse", "--format=%cI", "-G", "^- G-1: ", SHA, "--", "docs/product.md", "docs/product"]
        ]
        assert ("stalled: nothing served it for 3 weeks" in as_text(found)) is stalled


def test_s027_11_off_direction_verdicts_and_unlinked_agent_pulls(tmp_path: Path) -> None:
    def hits(non_goal: str) -> str:
        return verdicts.wont_fix(non_goal, "words", " Why.")

    issues = [
        issue(40, None, comment(verdicts.no_goal(" It asks for x.", revisit=True), ago(1))),
        *(
            issue(n, ago(1), comment(hits(non_goal), ago(1)), reason="NOT_PLANNED")
            for n, non_goal in ((41, "N-3"), (42, "N-2"), (43, "N-3"), (44, "N-2"))
        ),
        issue(45, ago(1), comment(hits("N-9"), ago(1), association="NONE"), reason="NOT_PLANNED"),  # untrusted
        issue(46, None, comment(hits("N-4"), ago(9))),  # the week before
        # postponed, then implemented: its latest verdict is not off direction
        issue(47, None, comment(verdicts.no_goal(), ago(9)), comment(verdicts.verdict("implement", "."), ago(1))),
    ]
    agent = "\n\nGenerated with [Claude Code](https://claude.com/claude-code)"
    pulls = [
        merged(50, ago(1), "Fix it" + agent),  # agent-made, no plan: unlinked
        merged(51, ago(1), plan("G-9") + agent),  # names a goal the direction doesn't list
        merged(52, ago(1), plan("G-1") + agent),
        merged(53, ago(1), plan("quality bar") + agent),
        merged(54, ago(1), "A person's change"),
        merged(55, ago(1), "Trailer only", "Fix\n\nCo-Authored-By: Claude Opus <noreply@anthropic.com>"),
    ]
    given = sources(tmp_path, git=FakeGit(product("G-1: Ship")), graphql=GitHub(issues, pulls))
    found = retro.read(REPO, GOALS, tmp_path, given)
    goals = as_json(found)["goals"]
    assert goals["off_direction"] == {
        "postponed": [40],
        "wont_fix": [
            {"number": 41, "non_goal": "N-3"},
            {"number": 42, "non_goal": "N-2"},
            {"number": 43, "non_goal": "N-3"},
            {"number": 44, "non_goal": "N-2"},
        ],
        "top_non_goal": "N-2",  # two each: the lowest id
        "previous": {"postponed": 0, "wont_fix": 1, "top_non_goal": "N-4"},
    }
    assert [u["number"] for u in goals["unlinked"]] == [50, 51, 55]
    assert goals["quality_bar"] == {"issues": [], "pulls": [53], "previous": {"issues": 0, "pulls": 0}}
    text = as_text(found)
    assert "most cited N-2" in text and "#50 PR 50" in text


def test_s169_24_an_issues_comments_are_paged_back_to_its_latest_trusted_verdict(tmp_path: Path) -> None:
    late = issue(10, ago(1), comment("Any news?", ago(1)))
    late["comments"]["pageInfo"] = {"hasPreviousPage": True, "startCursor": "c1"}
    older = {10: [comment(verdicts.verdict("implement", serves=("G-1",)), ago(3))]}
    github = GitHub([late], older=older)
    given = sources(tmp_path, git=FakeGit(product("G-1: Ship")), graphql=github)
    found = retro.read(REPO, GOALS, tmp_path, given)
    assert found.goals is not None and found.goals.goals[0].issues == (10,)
    assert github.queries.count(reads.ISSUE_COMMENTS) == 1


def weekly_retro() -> str:
    """The skill's Weekly retro section, unwrapped"""
    skill = (SKILLS / "github-ship-watch" / "SKILL.md").read_text(encoding="utf-8")
    return " ".join(skill.split("\n## Weekly retro\n", 1)[1].split("\n## ", 1)[0].split())


def offered_measures() -> str:
    """The registry's metrics shipmill-setup offers for a goal"""
    setup = " ".join((SKILLS / "shipmill-setup" / "SKILL.md").read_text(encoding="utf-8").split())
    return setup.split("offer a measure from the registry", 1)[1].split("Write only the measures", 1)[0]


def usage(*words: str) -> str:
    asked = [sys.executable, "-m", "shipmill", *words, "--help"]
    return " ".join(subprocess.run(asked, capture_output=True, text=True, check=True).stdout.split())


def test_s027_12_the_weekly_retro_reports_goals_and_proposes_but_never_edits_the_direction() -> None:
    skill = weekly_retro()
    flags = usage("script", "retro", "gather")
    for flag in ("--goals", "--checkout", "--met-weeks", "--stalled-weeks", "--bot"):
        assert f"{flag} " in flags and flag in skill, flag  # the skill names only flags gather has
    assert "`shipmill script retro gather <owner/repo>" in skill and "retro.py gather" not in skill
    assert "Always pass `--goals --checkout <dir>`, a checkout of the repo fetched with `git -C <dir> fetch" in skill
    assert "with `[agents] app_id` also pass `--bot <slug>[bot]`, the App that posts triage's verdicts" in skill
    assert "a section **Goals**: a row per goal (id, served this week and the week before, measure status" in skill
    assert "the quality-bar row, the off-direction counts with the most-cited non-goal, and the unlinked" in skill
    assert "Without a direction it says so in one line" in skill
    assert "`met_weeks` reached `--met-weeks`: `Direction: G-n met for N weeks`" in skill
    assert "`stalled` is true: `Direction: G-n stalled for N weeks`" in skill
    assert "`shipmill script retro dedupe <owner/repo> --title" in skill
    assert "At most one is open per goal: dedupe passes both of the goal's titles" in skill
    assert (
        "It never edits `docs/product.md` or `docs/product/`, never runs a `shipmill product` edit command"
        " (`add`, `edit`, `retire`, `measure`), and never opens a pull request that changes the direction"
    ) in skill


# -- issue to release by stage (spec 066) --------------------------------------------------------

OPENED, MERGED, RELEASED = "Issue to PR opened", "PR opened to merged", "Merged to release"
STAGES = (OPENED, MERGED, RELEASED)
type Pair = tuple[float, float] | None


def staged(release: Pair, lead: Pair, stages: Mapping[str, Pair], touch: float = 0.5) -> tuple[Measure, ...]:
    """Issue to release, Lead time, Human touch, and the three stages after an issue's opening, each
    (median, p90) or None for no data"""
    return (
        hours("Lead time for changes", *(lead or (None,))),
        hours("Issue to release", *(release or (None,))),
        *(hours(name, *(stages.get(name) or (None,))) for name in STAGES),
        ratio("Human touch", touch),
    )


def goal_rows(tmp_path: Path, goals: Sequence[str], weeks: Sequence[tuple[Measure, ...]]) -> tuple[Any, str]:
    """The goal rows by id over these weeks, and the text"""
    given = sources(tmp_path, measure=Weeks(weeks), git=FakeGit(product(*goals), entered=ago(100)))
    found = retro.read(REPO, GOALS, tmp_path, given)
    return {g["id"]: g for g in as_json(found)["goals"]["goals"]}, as_text(found)


def status_of(metric: Metric, comparison: str, value: float, found: tuple[Measure, ...]) -> tuple[str, float | None]:
    read = reading(target(metric.value, comparison, value), week_of(*found))
    return read.status.value, read.value


def number(found: tuple[Measure, ...], metric: Metric) -> float:
    source = SOURCES[metric]
    (one,) = [m for m in found if m.measure == source.measure]
    value = one.p90 if source.statistic is Statistic.P90 and isinstance(one, Durations) else one.value
    assert value is not None
    return value


def test_s066_8_each_registry_metric_names_its_measure_and_reads_metrics_numbers() -> None:
    assert set(SOURCES) == set(Metric)
    stages = [m for m in Metric if m.value.startswith(("issue_to_agent_", "issue_to_pr", "pr_to_", "merge_to_"))]
    assert len(stages) == 12 and all(m.unit is direction.Unit.HOURS for m in stages)
    w = tm.window()
    full, empty = measures.measures(tm.staged(), w), measures.measures(tm.data(), w)
    for metric in stages:
        assert (SOURCES[metric].statistic is Statistic.P90) == metric.value.endswith("_p90")
        value = number(full, metric)
        assert status_of(metric, "<=", value, full) == ("met", value)
        assert status_of(metric, "<", value, full) == ("not met", value)
        assert status_of(metric, "<", value, empty) == ("no data", None)


def test_s078_7_each_quality_metric_names_its_measure_and_setup_offers_it() -> None:
    quality = {
        "first_pass_merge_rate": ("First-pass merge rate", "value", "ratio"),
        "plan_match": ("Plan match", "value", "ratio"),
        "review_time_median": ("Review time", "median", "hours"),
        "review_time_p90": ("Review time", "p90", "hours"),
    }
    for name, (measure, statistic, unit) in quality.items():
        source = SOURCES[Metric(name)]
        assert (source.measure, source.statistic.value, Metric(name).unit.value) == (measure, statistic, unit)
    assert "rework_cycles" not in {m.value for m in Metric}
    approved, files = tm.review("APPROVED", tm.day(2)), tm.plan("- Files: `src/a.py`")
    pulls = [
        tm.agent(1, reviews=(approved,), files=("src/a.py",), body=files),
        tm.agent(2, reviews=(tm.review("APPROVED", tm.day(1.5)),), files=("src/b.py",), body=files),
        tm.pull(3, tm.day(2)),  # a person's PR: not measured
    ]
    w = tm.window()
    full, empty = measures.measures(tm.data(pulls=pulls), w), measures.measures(tm.data(), w)
    for name in quality:
        value = number(full, Metric(name))
        assert status_of(Metric(name), "<=", value, full) == ("met", value), name
        assert status_of(Metric(name), "<", value, full) == ("not met", value), name
        assert status_of(Metric(name), "<", value, empty) == ("no data", None), name
    assert status_of(Metric.PLAN_MATCH, ">=", 0.5, full) == ("met", 0.5)
    offered = offered_measures()
    for name in quality:
        assert f"`{name}`" in offered, name
    assert "rework_cycles" not in offered


DECIDED_METRICS = {
    Metric.DECIDED_CREDITED: "Decided work credited",
    Metric.DECIDED_WRITTEN_AS_DECIDER: "Decided work written as the decider",
}


def test_s109_9_each_decided_metric_names_its_measures_value() -> None:
    assert {m: SOURCES[m].measure for m in DECIDED_METRICS} == DECIDED_METRICS
    assert all(m.unit is direction.Unit.RATIO for m in DECIDED_METRICS)
    bob = (tm.approved("bob"),)
    decided = tm.decided_data(
        tm.decision(bob, merge=tm.merge_commit("bob", "bob", message=f"Fix\n\n{tm.BOT_TRAILER}")),  # both
        tm.decision(bob, merge=tm.merge_commit("alice", "alice")),  # neither
        tm.decision(bob, merge=tm.merge_commit("alice", "alice")),  # neither
        tm.decision(bob, merge=tm.merge_commit("bob", "bob")),  # credited, bob's own merge
    )
    w = tm.window()
    full, empty = measures.measures(decided, w), measures.measures(tm.data(), w)
    for metric, value in ((Metric.DECIDED_CREDITED, 0.5), (Metric.DECIDED_WRITTEN_AS_DECIDER, 0.25)):
        assert status_of(metric, ">=", value, full) == ("met", value), metric
        assert status_of(metric, ">", value, full) == ("not met", value), metric
        assert status_of(metric, ">=", value, empty) == ("no data", None), metric


def test_s109_10_setup_offers_both_decided_metrics_and_ship_watch_names_both_measures() -> None:
    watch = " ".join((SKILLS / "github-ship-watch" / "SKILL.md").read_text(encoding="utf-8").split())
    listed = watch.split("`shipmill script metrics <owner/repo>", 1)[1].split("## Trends", 1)[0]
    for metric, name in DECIDED_METRICS.items():
        assert f"`{metric.value}`" in offered_measures(), metric
        assert f"**{name}**" in listed, name


def test_s066_9_a_missed_lead_time_goal_names_the_stage_that_grew_most(tmp_path: Path) -> None:
    # medians grow 2, 8, 1 h; p90s grow 15, 2, 9 h
    now = {OPENED: (10.0, 20.0), MERGED: (12.0, 30.0), RELEASED: (8.0, 10.0)}
    before = {OPENED: (8.0, 5.0), MERGED: (4.0, 28.0), RELEASED: (7.0, 1.0)}
    goals = [
        "G-1: a\n  measure: issue_to_release_median < 1h",
        "G-2: b\n  measure: issue_to_release_p90 < 1h",
        "G-3: c\n  measure: lead_time_median < 1h",
        "G-4: d\n  measure: lead_time_p90 < 1h",  # Issue to PR opened grew most, but isn't a lead-time stage
    ]
    weeks = [staged((30.0, 60.0), (20.0, 40.0), now), staged((19.0, 34.0), (8.0, 29.0), before)]
    rows, text = goal_rows(tmp_path, goals, weeks)
    assert {k: tuple(r["grew_most"].values()) for k, r in rows.items()} == {
        "G-1": (MERGED, "median", 12.0, 4.0, 8.0),
        "G-2": (OPENED, "p90", 20.0, 5.0, 15.0),
        "G-3": (MERGED, "median", 12.0, 4.0, 8.0),
        "G-4": (RELEASED, "p90", 10.0, 1.0, 9.0),
    }
    assert list(rows["G-1"]["grew_most"]) == ["measure", "statistic", "value", "previous", "change"]
    assert "    grew most: PR opened to merged, median 4.0 h to 12.0 h" in text
    assert "    grew most: Issue to PR opened, p90 5.0 h to 20.0 h" in text


def test_s066_10_grew_most_skips_missing_stages_ties_to_the_earlier_and_names_none_when_none_compares() -> None:
    def week(stages: Mapping[str, Pair]) -> WeekReport:
        return week_of(*staged((30.0, 60.0), (20.0, 40.0), stages))

    tie = {OPENED: (10.0, 1.0), MERGED: (5.0, 1.0), RELEASED: (9.0, 1.0)}
    was = {OPENED: (4.0, 1.0), MERGED: (4.0, 1.0), RELEASED: (3.0, 1.0)}
    release = Metric.ISSUE_TO_RELEASE_MEDIAN
    assert grew_most(release, week(tie), week(was)).measure == OPENED
    # Issue to PR opened grew most but has no data the week before; Merged to release none this week
    found = grew_most(release, week({**tie, RELEASED: None}), week({**was, OPENED: None}))
    assert (found.measure, found.statistic, found.value, found.previous, found.change) == (
        MERGED,
        Statistic.MEDIAN,
        5.0,
        4.0,
        1.0,
    )
    shrunk = grew_most(Metric.LEAD_TIME_MEDIAN, week(was), week(tie))  # every stage shrank: the least
    assert (shrunk.measure, shrunk.change) == (MERGED, -1.0)
    none = grew_most(Metric.ISSUE_TO_RELEASE_P90, week(tie), week({}))
    assert (none.measure, none.value, none.change) == (None, None, None)
    assert set(LEAD_TIME_STAGES) == {m for m in Metric if m.value.startswith(("lead_time_", "issue_to_release_"))}


def test_s066_10_grew_most_is_null_unless_a_lead_time_goal_is_missed(tmp_path: Path) -> None:
    now = {OPENED: (10.0, 20.0), MERGED: (12.0, 30.0), RELEASED: (8.0, 10.0)}
    goals = [
        "G-1: a\n  measure: issue_to_release_median < 100h",  # met
        "G-2: b\n  measure: lead_time_median < 1h",  # no data
        "G-3: c\n  measure: human_touch <= 10%",  # not met, not a lead-time metric
        "G-4: d\n  measure: pr_to_merge_median < 1h",  # not met, a stage, not a lead-time metric
        "G-5: e\n  measure: issue_to_release_p90 < 1h",  # not met, no stage the week before
    ]
    rows, text = goal_rows(tmp_path, goals, [staged((30.0, 60.0), None, now), staged((200.0, 300.0), None, {})])
    assert [r["status"] for r in rows.values()] == ["met", "no data", "not met", "not met", "not met"]
    assert [k for k, r in rows.items() if r["grew_most"] is not None] == ["G-5"]
    assert rows["G-5"]["grew_most"]["measure"] is None
    assert text.count("grew most") == text.count("    grew most: no stage to compare") == 1


def test_s066_11_the_retro_and_setup_skills_name_the_grew_most_line_and_the_stage_metrics() -> None:
    row = weekly_retro().split("a section **Goals**: a row per goal (", 1)[1].split("), then the quality-bar row", 1)[0]
    assert "`grew most: <measure>, <statistic> <previous> to <value>`" in row
    assert "`grew most: no stage to compare`" in row
    stages = [m.value for m in Metric if m.value.startswith(("issue_to_agent_", "issue_to_pr", "pr_to_", "merge_to_"))]
    offered = offered_measures()
    for metric in stages:
        assert f"`{metric}`" in offered, metric


# -- the report per zone of the decision policy (spec 030) ---------------------------------------


def thread(
    number: int,
    *comments: dict[str, Any],
    cursor: str | None = None,
    reopened: tuple[str, ...] = (),
    title: str | None = None,
    body: str = "",
    merged_at: str | None = None,
) -> dict[str, Any]:
    """An issue or pull request node: an issue reads its reopenings, a pull its title, body,
    and merge time"""
    moments = [c["createdAt"] for c in comments] + list(reopened) + ([merged_at] if merged_at else [])
    page = {"hasPreviousPage": cursor is not None, "startCursor": cursor}
    return {
        "number": number,
        "updatedAt": max(moments, default=iso(END)),
        "comments": {"pageInfo": page, "nodes": list(comments)},
        "timelineItems": {"pageInfo": {"hasNextPage": False}, "nodes": [{"createdAt": r} for r in reopened]},
        "title": title or f"PR {number}",
        "body": body,
        "mergedAt": merged_at,
    }


def decided(zone: str) -> str:
    return questions.decided(zone, dt.datetime(2026, 10, 4, tzinfo=dt.UTC), "x", to="amy")


def asked(zone: str, answer: str, rest: str = "") -> str:
    """A question whose needs-decision marker states its answer=, as `shipmill markers migrate`
    writes it from a legacy zone line (spec 160 section 4)"""
    pair = question_family.pair(question_family.QUESTION_KIND, zone=zone, to="amy", answer=answer)
    return marked(f"{pair}\n@amy Decision needed: x{rest}")


def handled(zone: str) -> str:
    return threads.veto_handled(zone, "Reverted in #9.")


def gathered(
    tmp_path: Path,
    issues: Sequence[dict[str, Any]],
    pulls: Sequence[dict[str, Any]] = (),
    older: Mapping[int, list[dict[str, Any]]] | None = None,
    config: str | None = None,
    given: Decisions | None = None,
) -> tuple[dict[str, Any], str]:
    """The decision retro over these items, as JSON and as the text"""
    files = {} if config is None else {".github/shipmill.toml": config}
    with_items = sources(tmp_path, git=FakeGit(files), graphql=GitHub(issues, pulls, older or {}))
    found = retro.read(REPO, replace(DECIDED, decisions=given or Decisions()), tmp_path, with_items)
    report: dict[str, Any] = as_json(found)["decisions"]
    return report, as_text(found)


def zone_rows(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {z["zone"]: z for z in report["zones"]}


def test_s030_18_gather_counts_each_zones_markers_in_the_window(tmp_path: Path) -> None:
    issues = [
        thread(
            60,
            bot(decided("interpretation"), ago(3)),
            bot(handled("interpretation"), ago(1)),
            comment(handled("interpretation"), ago(1), association="NONE", login="outsider"),  # untrusted
            bot(
                "See above.\n" + decided("interpretation"), ago(1)
            ),  # a quoted pair mid-comment is no marker (spec 160)
            bot(decided("interpretations"), ago(1)),  # no zone id
        ),
    ]
    pulls = [
        thread(
            70,
            bot(asked("scope", "recommended"), ago(1)),
            bot(asked("contract-change", "recommended"), ago(1)),
            bot(questions.question("unzoned", to="amy"), ago(1)),
            cursor="c1",
        ),
    ]
    older = {
        70: [
            bot(asked("scope", "other"), ago(3)),
            bot(decided("triage-verdict"), ago(9)),  # the week before
            bot(asked("contract-change", "recommended"), ago(9)),
        ]
    }
    report, text = gathered(tmp_path, issues, pulls, older)
    rows = zone_rows(report)
    assert (report["veto_hours"], report["windows"]) == (24, 4)
    assert list(rows) == [zone.value for zone in zones()]
    pick = ("level", "decided", "vetoes", "asks", "recommended", "asks_over_windows", "recommended_over_windows")
    assert [rows["interpretation"][k] for k in pick] == ["notify", 1, 1, 0, 0, 0, 0]
    assert [rows["scope"][k] for k in pick] == ["ask", 0, 0, 2, 1, 2, 1]
    assert [rows["contract-change"][k] for k in pick] == ["ask", 0, 0, 1, 1, 2, 2]
    assert [rows["triage-verdict"][k] for k in pick] == ["notify", 0, 0, 0, 0, 0, 0]
    assert rows["scope"]["floor"] == "ask" and rows["contract-change"]["floor"] is None
    assert report["unknown_zones"] == [{"kind": "issue", "number": 60, "zone": "interpretations"}]
    assert report["proposals"] == []
    assert "Decisions (veto window 24 h; questions over 4 windows):" in text
    assert "  scope (ask): decided 0, vetoes 0, asks 2 (1 recommended); over the windows 2 asks (1 recommended)" in text
    assert "a marker on #60 names no zone id: interpretations" in text and "Proposals: none" in text


def test_s067_10_gather_counts_accepted_spec_in_its_own_row_not_in_scope(tmp_path: Path) -> None:
    pulls = [
        thread(
            71,
            bot(asked("accepted-spec", "recommended"), ago(3)),
            bot(decided("accepted-spec"), ago(1)),
            bot(asked("scope", "other"), ago(1)),
        ),
    ]
    report, _ = gathered(tmp_path, [], pulls)
    listed = [z["zone"] for z in report["zones"]]
    assert listed[listed.index("scope") + 1] == "accepted-spec"
    rows = zone_rows(report)
    pick = ("level", "floor", "decided", "asks", "answered", "recommended")
    assert [rows["accepted-spec"][k] for k in pick] == ["ask", "notify", 1, 1, 1, 1]
    assert [rows["scope"][k] for k in pick] == ["ask", "ask", 0, 1, 1, 0]
    assert report["unknown_zones"] == []


def test_s030_18_gather_reads_the_levels_from_the_checkouts_config(tmp_path: Path) -> None:
    config = 'name = "acme"\nmode = "off"\n\n[decisions]\nveto_hours = 12\ncontract-change = "notify"\n'
    issues = [thread(61, bot(handled("contract-change"), ago(1)), bot(handled("contract-change"), ago(1)))]
    report, _ = gathered(tmp_path, issues, config=config)
    assert report["veto_hours"] == 12
    assert report["proposals"] == [
        {
            "zone": "contract-change",
            "before": "notify",
            "after": "ask",
            "title": "Decision policy: contract-change from notify to ask",
            "why": "2 vetoes this window, at least 2",
        }
    ]
    with pytest.raises(ShipmillError) as refused:
        gathered(tmp_path, [], config='name = "acme"\nmode = "off"\n\n[decisions]\nscope = "notify"\n')
    assert f"{tmp_path}: origin/HEAD:.github/shipmill.toml" in str(refused.value)
    assert '[decisions]: scope = "notify" is below its floor ask' in str(refused.value)


def policy(**levels: str) -> list[ZoneLevel]:
    """Every zone at its default level, or the level named, with its floor"""
    set_to = {zone.replace("_", "-"): level for zone, level in levels.items()}
    return [
        ZoneLevel(zone.value, set_to.get(zone.value, rule.default.value), rule.floor.value if rule.floor else None)
        for zone, rule in zones().items()
    ]


def zone_counts(**per_zone: list[tuple[int, int, int]]) -> list[dict[str, ZoneWeek]]:
    """per zone, per window back from this one: (vetoes, answered, recommended); asks as answered"""
    windows = [{zone.value: ZoneWeek() for zone in zones()} for _ in range(5)]
    for zone, weeks_back in per_zone.items():
        for week, (vetoes, answered, recommended) in zip(windows, weeks_back, strict=False):
            week[zone.replace("_", "-")] = ZoneWeek(0, vetoes, AskedCount(answered, answered, recommended))
    return windows


def titles(found: list[dict[str, ZoneWeek]], levels: list[ZoneLevel] | None = None, **bounds: int) -> list[str]:
    return [p.title for p in decision_tally.proposals(levels or policy(), found, Bounds(**bounds))]


LOWERED = "Decision policy: contract-change from ask to notify"
RAISED = "Decision policy: interpretation from notify to ask"


def test_s030_18_proposals_raise_at_vetoes_and_lower_on_the_rate() -> None:
    # notify zones: raised at --raise-at vetoes this window; last week's vetoes don't count
    assert titles(zone_counts(interpretation=[(2, 0, 0)])) == [RAISED]
    assert titles(zone_counts(interpretation=[(1, 0, 0), (3, 0, 0)])) == []
    assert titles(zone_counts(interpretation=[(1, 0, 0)]), raise_at=1) == [RAISED]
    # ask zones: lowered on the rate over the windows (spec 058)
    ten = [(0, 4, 4), (0, 3, 2), (0, 0, 0), (0, 3, 3)]
    assert titles(zone_counts(contract_change=ten)) == [LOWERED]
    too_old = [(0, 0, 0), (0, 4, 4), (0, 0, 0), (0, 0, 0), (0, 9, 9)]
    assert titles(zone_counts(contract_change=too_old)) == []  # the fifth window is past --lower-after
    assert titles(zone_counts(contract_change=ten), lower_after=3) == []  # 7 in the last 3 windows
    # a zone at act or never is never proposed
    assert titles(zone_counts(implementation=[(5, 9, 9)] * 4, direction=[(5, 9, 9)] * 4)) == []


def test_s058_1_ask_to_notify_at_the_rate_over_the_minimum_sample() -> None:
    (found,) = decision_tally.proposals(policy(), zone_counts(contract_change=[(0, 5, 5), (0, 5, 4)]), Bounds())
    assert (found.zone, found.before, found.after, found.title) == ("contract-change", "ask", "notify", LOWERED)
    assert found.why == (
        "9 of 10 answered questions (90%) over 4 windows took the recommended option, at least 90% of at least 10"
    )
    assert titles(zone_counts(contract_change=[(0, 10, 9), (0, 10, 8)])) == []  # 17 of 20, 85%
    assert titles(zone_counts(contract_change=[(0, 5, 5), (0, 4, 4)])) == []  # 9 of 9, below 10
    # the thresholds are the flags'
    assert titles(zone_counts(contract_change=[(0, 10, 9), (0, 10, 8)]), lower_rate=85) == [LOWERED]
    assert titles(zone_counts(contract_change=[(0, 5, 5), (0, 4, 4)]), lower_min=9) == [LOWERED]


def test_s058_3_never_below_a_floor_and_never_notify_to_act() -> None:
    every = [(0, 20, 20)] * 4
    # scope, rule-departure, unknown sit at their floor ask at any rate; security's floor is notify
    assert titles(zone_counts(scope=every, rule_departure=every, unknown=every)) == []
    assert titles(zone_counts(scope=every), lower_rate=1, lower_min=1) == []
    assert titles(zone_counts(security=every)) == ["Decision policy: security from ask to notify"]
    # a zone at notify, every question recommended, is never proposed act
    assert titles(zone_counts(interpretation=every, security=every), policy(security="notify")) == []


# -- an answer read from the thread when the zone line has no answer= (#997) ---------------------

AGENT = "\n\n<!-- shipmill:agent -->"
OPTIONS = (
    "\n\n1. Derive it in `retro.py` (recommended): every answer counts\n"
    "2. Keep the zone line: prose only\n\nReply here with a number or your own answer."
)


def question(*, zone: str | None = "contract-change") -> str:
    """The App's question on contract-change (none names no zone), as `shipmill decision ask` writes it"""
    listed = ("Derive it in `retro.py`: every answer counts", "Keep the zone line: prose only")
    return questions.question("x", listed, to="amy", zone=zone)


def stated(answer: str) -> str:
    """A question whose needs-decision marker states its answer="""
    return asked("contract-change", answer, OPTIONS)


def relay(answer: str, login: str = "`@amy`") -> str:
    """A legacy relay (D-93, before spec 160): prose no reader counts, parse_relay's own input"""
    return f"Decision by {login}, relayed by Claude Code\n\n{answer}{AGENT}"


def relayed(prose: str = "", **keys: object) -> str:
    """The App's relay as `shipmill decision answer` writes it: its relay marker (spec 160 section 2)"""
    keys.setdefault("by", "amy")
    return marked(f"{question_family.relay_pair('o/r', **keys)}\n\nRelayed by Claude Code.{prose}")


def read(node: dict[str, Any]) -> dict[str, Any]:
    """A thread whose person's typed replies a session read (threads.typed, spec 160 section 3) in the
    App's readings comment: the retro counts a person's answer by its reading alone"""
    return threads.read_typed(node, f"{BOT}[bot]")


def talk(number: int, *comments: dict[str, Any]) -> Talk:
    """An issue's comments, its typed replies read"""
    return Talk("issue", number, read(thread(number, *comments))["comments"]["nodes"])


def took(reply: dict[str, Any], option: int = 1) -> dict[str, Any]:
    """reply as a session reads it taking option: its reading, not its text, is what counts"""
    return {**reply, threads.READ: {"question": CommentRef(1), "option": option}}


def after(n: float) -> str:
    return iso(END - dt.timedelta(days=3) + dt.timedelta(hours=n))


ASKED = after(0)


def counted(talks: Sequence[Talk], count: int = 1) -> list[dict[str, ZoneWeek]]:
    windows = retro_weeks.weeks(END, 7, count)
    listed = [zone.value for zone in zones()]
    return decision_tally.tally(talks, windows, listed, BOTS, frozenset({"amy"})).zones


@pytest.mark.parametrize(
    ("replies", "recommended"),
    [
        ([comment("1", after(1))], 1),  # a person's bare number
        ([took(comment("Option 1\n\nThanks.", after(1)))], 1),  # read as taking option 1
        ([took(comment("Derive it in retro.py", after(1), association="MEMBER"))], 1),  # the option's name
        ([bot(relayed(option=1), after(1))], 1),  # the App's relay of option 1, the recommended one
        ([bot(relayed("\nOption 1. Derive it", option=1), after(1))], 1),  # the prose under it is not read
        ([bot(relay("1."), after(1))], 0),  # a legacy relay is prose no reader counts (spec 160 section 6)
        ([bot(relay("Answered in the session: 1", "@amy"), after(1))], 0),
        ([comment("1, narrowed: only the retro", after(1))], 0),  # narrows the option
        ([bot(relayed(option=2), after(1))], 0),  # option 2 is `other`
        ([comment("2", after(1))], 0),  # another option
        ([comment("sounds good, do whatever", after(1))], 0),  # unreadable
        ([bot(relayed(), after(1))], 0),  # a relay with no option
        ([bot(relayed("\nNote: checked in the session", option=1), after(1))], 1),
        ([bot(relayed(option=1, basis="round"), after(1))], 1),
        ([bot(relayed(option=1, refused="format"), after(1))], 0),  # refused: not counted
        ([bot(relayed("\nTheir own answer: Derive it in retro.py", own=True), after(1))], 0),  # takes no option
        ([comment("2", after(1)), comment("1", after(2))], 0),  # the first answer counts
        ([comment("1", after(1), association="NONE", login="outsider")], 0),  # no trusted reply
        ([comment("1" + AGENT, after(1))], 0),  # the agent marker: an agent's text (D-62)
        ([bot(relayed(by="bob", option=1), after(1))], 0),  # a relay naming no maintainer
        ([comment("1", after(1), login=BOT, kind="Bot", association="NONE")], 0),  # the App, no relay
        ([bot(question(), after(1)), comment("1", after(2))], 1),  # of 2 asks: the reply answers the newer
        (
            [bot(verdicts.verdict("implement", ".") + AGENT, after(1)), took(comment("1.", after(2)))],
            1,
        ),  # agent text skipped
    ],
)
def test_s030_18_a_question_without_answer_reads_the_first_answer_after_it(
    replies: list[dict[str, Any]], recommended: int
) -> None:
    row = counted([talk(7, bot(question(), ASKED), *replies)])[0]["contract-change"].asked
    assert row.asks >= 1
    assert row.recommended == recommended
    # a typed reply no reading covers answers nothing (spec 160 section 3)
    unread = Talk("issue", 7, [bot(question(), ASKED), comment("1", after(1))])
    assert counted([unread])[0]["contract-change"].asked.recommended == 0


@pytest.mark.parametrize(("answer", "reply", "recommended"), [("other", "1", 0), ("recommended", "2", 1)])
def test_s030_18_an_explicit_answer_on_the_zone_line_wins_over_the_thread(
    answer: str, reply: str, recommended: int
) -> None:
    row = counted([Talk("issue", 7, [bot(stated(answer), ASKED), comment(reply, after(1))])])[0]["contract-change"]
    assert (row.asked.recommended, row.asked.answered) == (recommended, 1)


def test_s030_18_gather_reads_a_relay_only_for_the_role_flags_maintainer(tmp_path: Path) -> None:
    issues = [thread(62, bot(question(), ASKED), bot(relayed(option=1), after(1)))]
    for role, recommended in ((["maintainer=amy,@o/team", "qa=bob"], 1), ([], 0)):
        given = Decisions(maintainers=maintainer_logins(role))
        row = zone_rows(gathered(tmp_path, issues, given=given)[0])["contract-change"]
        assert (row["asks"], row["recommended"]) == (1, recommended)


@pytest.mark.parametrize(
    ("flags", "error"),
    [
        (["qa=bob"], "--role flags must include maintainer=FILLER[,FILLER...]"),
        (["maintainer"], "--role wants NAME=FILLER[,FILLER...], got 'maintainer'"),
        (["maintainer="], "--role maintainer has no fillers"),
        (["maintainer=amy", "maintainer=bob"], "--role maintainer is given twice"),
        (["maintainer=no login"], "is neither a GitHub login nor a team as @org/team"),
        (["maintainer=app[bot]"], "is an App's bot"),
    ],
)
def test_s169_24_a_role_flag_that_names_no_one_is_refused(flags: list[str], error: str) -> None:
    code, told = ran("script", "retro", "gather", "o/r", "--decisions", *(f"--role={flag}" for flag in flags))
    (refusal,) = told["refusals"]
    assert (code, refusal["code"]) == (2, "BAD_ARGUMENTS")
    assert error in refusal["message"]


# -- the rate, the questions with no zone line, and what became of a decided item (spec 058) ------

UNZONED = question(zone=None)


def test_s058_2_an_unanswered_question_is_left_out_and_an_unreadable_one_is_answered() -> None:
    def about(number: int, *replies: dict[str, Any], body: str | None = None) -> Talk:
        return talk(number, bot(body or question(), ASKED), *replies)

    talks = [
        about(1),  # no answer yet
        about(2, comment("sounds good, do whatever", after(1))),  # can't be read as an option
        about(3, comment("2", after(1))),  # departs from the recommended option
        about(4, comment("2", after(1)), body=stated("recommended")),  # the zone line wins
        about(5, comment("1", after(1)), body=stated("other")),
        about(6, body=stated("recommended")),  # answered with no reply in the thread
    ]
    row = counted(talks)[0]["contract-change"].asked
    assert (row.asks, row.answered, row.recommended) == (6, 5, 2)
    # an open question doesn't block a proposal: 9 of 10 answered recommended, 3 more unanswered
    talks = [about(n, comment("1", after(1))) for n in range(9)]
    talks += [about(9, comment("2", after(1)))] + [about(n) for n in range(10, 13)]
    assert titles(counted(talks, 4)) == [LOWERED]


@pytest.mark.parametrize(
    "flags",
    [
        ["--days", "0"],
        ["--stalled-weeks", "0"],
        ["--met-weeks", "0"],
        ["--raise-at", "0"],
        ["--lower-after", "0"],
        ["--lower-rate", "0"],
        ["--lower-rate", "101"],
        ["--lower-min", "0"],
        ["--revert-days", "0"],
        ["--reviews"],  # S-075-8: it needs --bot
    ],
)
def test_s058_4_a_flag_out_of_range_is_refused_before_any_read(flags: list[str]) -> None:
    code, told = ran("script", "retro", "gather", "o/r", *flags)
    (refusal,) = told["refusals"]
    assert (code, refusal["code"]) == (2, "BAD_ARGUMENTS") and flags[0] in refusal["message"]


def test_s058_4_the_flags_defaults() -> None:
    assert Bounds() == Bounds(raise_at=2, lower_after=4, lower_rate=90, lower_min=10, revert_days=14)
    assert goal_report.Bounds() == goal_report.Bounds(stalled_weeks=3, met_weeks=4)


def test_s058_5_each_zone_reports_its_answered_questions_and_rate(tmp_path: Path) -> None:
    issues = [
        thread(70, bot(question(), ago(3)), comment("1", ago(2))),
        thread(71, bot(question(), ago(10)), comment("1", ago(9))),  # an earlier window
        thread(72, bot(question(), ago(3)), comment("2", ago(2))),
        thread(73, bot(question(), ago(3))),  # unanswered
    ]
    rows = zone_rows(gathered(tmp_path, [read(i) for i in issues])[0])
    pick = ("asks_over_windows", "answered_over_windows", "recommended_over_windows", "rate_over_windows")
    assert [rows["contract-change"][k] for k in pick] == [4, 3, 2, 66]  # 2 of 3, rounded down
    assert (rows["security"]["answered_over_windows"], rows["security"]["rate_over_windows"]) == (0, None)


def test_s058_6_questions_with_no_zone_line_are_counted_apart_and_in_all(tmp_path: Path) -> None:
    issues = [
        thread(12, bot(UNZONED, ago(3)), comment("1", ago(2))),
        thread(13, bot(UNZONED, ago(10)), comment("2", ago(9))),  # an earlier window: no item
        thread(40, comment(UNZONED, ago(3), association="NONE", login="outsider"), comment("1", ago(2))),
        thread(50, bot(question(), ago(3)), comment("1", ago(2))),
    ]
    pulls = [thread(34, bot(UNZONED, ago(1)))]  # unanswered
    report, text = gathered(tmp_path, [read(i) for i in issues], pulls)
    assert report["unzoned"] == {
        "asks": 2,
        "answered": 1,
        "recommended": 1,
        "asks_over_windows": 3,
        "answered_over_windows": 2,
        "recommended_over_windows": 1,
        "rate_over_windows": 50,
        "items": [{"kind": "issue", "number": 12}, {"kind": "pull", "number": 34}],
    }
    assert report["all"] == {
        "asks": 3,
        "answered": 2,
        "recommended": 2,
        "asks_over_windows": 4,
        "answered_over_windows": 3,
        "recommended_over_windows": 2,
        "rate_over_windows": 66,
    }
    assert sum(z["asks_over_windows"] for z in report["zones"]) == 1  # never part of a zone
    assert "  no zone line: asks 2 (1 answered, 1 recommended): #12, #34" in text
    assert "  every question over the windows: asks 4 (3 answered, 2 recommended), rate 66%" in text


OUTCOME = ("decided_over_windows", "vetoed_over_windows", "reverted_over_windows", "held_over_windows")


def test_s058_7_a_decided_issue_reopened_within_the_days_is_reverted_unless_vetoed(tmp_path: Path) -> None:
    issues = [
        thread(80, bot(decided("interpretation"), ago(20)), reopened=(ago(15),)),  # 5 days after
        thread(81, bot(decided("interpretation"), ago(20)), reopened=(ago(2),)),  # 18 days after: held
        thread(  # vetoed, though reopened in time
            82,
            bot(decided("interpretation"), ago(20)),
            bot(handled("interpretation"), ago(19)),
            reopened=(ago(18),),
        ),
        thread(  # a veto-handled marker for another zone, or an untrusted one, isn't a veto
            83,
            bot(decided("interpretation"), ago(20)),
            bot(handled("triage-verdict"), ago(19)),
            comment(handled("interpretation"), ago(19), association="NONE", login="outsider"),
            reopened=(ago(17),),
        ),
        thread(84, bot(decided("interpretation"), ago(20)), reopened=(ago(21),)),  # before it: held
        thread(85, comment(decided("interpretation"), ago(20), association="NONE", login="outsider")),
    ]
    row = zone_rows(gathered(tmp_path, issues)[0])["interpretation"]
    assert [row[k] for k in OUTCOME] == [5, 1, 2, 2]


def test_s058_8_a_merged_pull_request_reverted_by_another_merged_one(tmp_path: Path) -> None:
    def done_pull(number: int, title: str, when: float = 21) -> dict[str, Any]:
        return thread(number, bot(decided("interpretation"), ago(when)), title=title, merged_at=ago(when + 1))

    pulls = [
        done_pull(90, "Add x"),
        thread(91, body="Reverts o/r#90\n\nWhy: broke CI", merged_at=ago(15)),  # the Revert button's line
        done_pull(92, "Add y"),
        thread(93, title='Revert "Add y"', merged_at=ago(16)),  # the Revert button's title
        done_pull(94, "Add z"),
        thread(95, body="Reverts #94", merged_at=ago(18)),
        done_pull(96, "Add w"),  # held: its reverts are open or closed unmerged
        thread(97, body="Reverts #96"),
        thread(98, title='Revert "Add w"'),
        done_pull(99, "Add v"),  # held: the revert names another repo's #99
        thread(100, body="Reverts other/repo#99", merged_at=ago(15)),
        done_pull(101, "Add u", when=25),  # held: reverted 20 days after its marker
        thread(102, body="Reverts #101", merged_at=ago(5)),
        thread(103, bot(decided("interpretation"), ago(21)), title="Add t"),  # held: never merged
        thread(104, title='Revert "Add t"', merged_at=ago(15)),
    ]
    row = zone_rows(gathered(tmp_path, [], pulls)[0])["interpretation"]
    assert [row[k] for k in OUTCOME] == [7, 0, 3, 4]


def test_s058_9_a_decided_marker_is_held_once_the_days_pass_and_counted_nowhere_before(tmp_path: Path) -> None:
    issues = [
        thread(110, bot(decided("interpretation"), ago(14))),  # 14 days old: held
        thread(111, bot(decided("interpretation"), ago(3))),  # younger: in none of the three
        thread(112, bot(decided("interpretation"), ago(30))),  # before the windows: not counted
    ]
    report, text = gathered(tmp_path, issues)
    assert [zone_rows(report)["interpretation"][k] for k in OUTCOME] == [2, 0, 0, 1]
    assert all(set(OUTCOME) <= set(z) for z in report["zones"])
    assert "decided 2 over the windows: 0 vetoed, 0 reverted, 1 held" in text
    sooner, _ = gathered(tmp_path, issues, given=Decisions(Bounds(revert_days=2)))
    assert zone_rows(sooner)["interpretation"]["held_over_windows"] == 2


def test_s058_10_reverted_items_propose_nothing_and_raise_at_reads_vetoes_alone(tmp_path: Path) -> None:
    given = Decisions(Bounds(raise_at=1))
    issues = [thread(n, bot(decided("interpretation"), ago(5)), reopened=(ago(4),)) for n in range(120, 125)]
    report, _ = gathered(tmp_path, issues, given=given)
    row = zone_rows(report)["interpretation"]
    assert (row["level"], row["vetoes"], row["reverted_over_windows"]) == ("notify", 0, 5)
    assert report["proposals"] == []
    issues.append(thread(125, bot(handled("interpretation"), ago(1))))
    report, _ = gathered(tmp_path, issues, given=given)
    assert [(p["title"], p["why"]) for p in report["proposals"]] == [(RAISED, "1 vetoes this window, at least 1")]


def test_s058_11_the_weekly_retro_and_the_usage_name_the_rate_and_the_outcomes() -> None:
    skill = weekly_retro()
    for flag in ("`--lower-rate` (90)", "`--lower-min` (10)", "`--revert-days` (14)"):
        assert flag in skill, flag
    section = skill.split("a section **Decisions**", 1)[1]
    for named in ("rate_over_windows", "vetoed", "reverted", "held", "marker names no zone"):
        assert named in section, named
    flags = usage("script", "retro", "gather")
    for flag, default in (("--lower-rate", 90), ("--lower-min", 10), ("--revert-days", 14)):
        assert re.search(rf"{flag} [A-Z_]+ with --decisions: [^()]*\(default {default}\)", flags), flag


# -- the review records (spec 075) ------------------------------------------------------------


def record_review(
    verdict: str, when: str, second: str = "", login: str = BOT, kind: str = "Bot", state: str = "COMMENTED"
) -> dict[str, Any]:
    """A review as GraphQL reads it, its body `shipmill review record`'s: its review pair, optional
    findings lines right after it, then the report"""
    head = reviews.pairs(verdict, writer=None) + (f"\n{second}" if second else "")
    body = marked(f"{head}\n\nThe report.")
    return {"state": state, "body": body, "submittedAt": when, "author": {"__typename": kind, "login": login}}


def reviewed(number: int, *found: dict[str, Any], updated: str | None = None, cursor: str | None = None) -> Any:
    """A pull request with its newest reviews, older ones left at cursor"""
    moments = [r["submittedAt"] for r in found]
    page = {"hasPreviousPage": cursor is not None, "startCursor": cursor}
    return {
        "number": number,
        "updatedAt": updated or max(moments, default=iso(END)),
        "reviews": {"pageInfo": page, "nodes": list(found)},
    }


REVIEWS = Asked(counted=APP, reviews=True)


def test_s075_8_gather_reviews_counts_the_bots_records_of_the_window(tmp_path: Path) -> None:
    unmarked = {**record_review("refuse", ago(1)), "body": f"Looks wrong\n{reviews.pairs('refuse', writer=None)}"}
    legacy = {**record_review("refuse", ago(1)), "body": marked("<!-- shipmill:review refuse -->\n\nThe report.")}
    unreadable = "Findings: 2.\n<!-- shipmill:findings confirmed=2 -->"
    pulls = [
        reviewed(81, record_review("refuse", ago(1), reviews.findings(2, 1, 0))),  # verified
        reviewed(82, record_review("refuse", ago(2))),  # unverified: no findings line
        reviewed(83, record_review("refuse", ago(2), unreadable)),
        reviewed(84, record_review("merge", ago(3), reviews.findings(0, 2, 1))),  # overturned
        reviewed(85, record_review("merge", ago(3))),  # a merge without a second look counts for nothing
        reviewed(86, record_review("refuse", ago(4), reviews.findings(1, 0, 0))),  # verified
        reviewed(
            87,
            record_review("refuse", ago(1), login="mallory", kind="User"),  # anyone else's
            record_review("refuse", ago(1), reviews.findings(9, 9, 9), login="amy", kind="User"),
            record_review("refuse", ago(9)),  # before the window
            record_review("refuse", ago(1), state="PENDING"),
            unmarked,  # no pair opens it
            legacy,  # spec 160 part 3d: a record in the legacy spelling counts for nothing (D-199)
        ),
        reviewed(88, record_review("refuse", ago(8)), updated=ago(8)),  # updated before the window: paging stops
    ]
    github = GitHub(pulls=pulls)
    found = retro.read(REPO, REVIEWS, tmp_path, sources(tmp_path, graphql=github))
    assert as_json(found)["reviews"] == {
        "refused": 4,
        "verified": 2,
        "unverified": 2,
        "unverified_pulls": [82, 83],
        "overturned": 1,
        "confirmed": 3,
        "rejected": 3,
        "minor": 1,
        "first_reviewer_wrong": 42,  # 3 of 7, rounded down
    }
    assert github.queries == [reads.REVIEW_PULLS]  # one query, one page
    assert as_text(found).splitlines()[-2:] == [
        "Review records: 4 refusals, 2 verified, 2 unverified (#82, #83); 1 overturned",
        "  findings: 3 confirmed, 3 rejected, 1 minor; first reviewer wrong: 42%",
    ]


def test_s075_8_no_findings_line_is_no_data(tmp_path: Path) -> None:
    github = GitHub(pulls=[reviewed(82, record_review("refuse", ago(2)))])
    found = retro.read(REPO, REVIEWS, tmp_path, sources(tmp_path, graphql=github))
    assert found.reviews is not None
    assert (found.reviews.unverified_pulls, found.reviews.first_reviewer_wrong) == ((82,), "no data")
    told = "  findings: 0 confirmed, 0 rejected, 0 minor; first reviewer wrong: no data"
    assert as_text(found).splitlines()[-1] == told


def test_s075_8_a_pull_with_more_reviews_than_its_page_reads_the_older_ones_alone(tmp_path: Path) -> None:
    pulls = [reviewed(81, record_review("refuse", ago(1), reviews.findings(1, 1, 0)), cursor="c1")]
    github = GitHub(pulls=pulls, older={81: [record_review("refuse", ago(9)), record_review("refuse", ago(3))]})
    found = retro.read(REPO, REVIEWS, tmp_path, sources(tmp_path, graphql=github)).reviews
    assert found is not None
    assert (found.verified, found.unverified, found.first_reviewer_wrong) == (1, 1, 50)
    assert github.queries == [reads.REVIEW_PULLS, reads.PULL_REVIEWS]


# -- the retro's weeks on the UTC day, and the closed weeks' cache (spec 112) ------------------

NOW = dt.datetime(2026, 10, 4, 15, 30, tzinfo=dt.UTC)


def midnight(day: int) -> dt.datetime:
    """September's day, October's days after the 30th"""
    return dt.datetime(2026, 9, 1, tzinfo=dt.UTC) + dt.timedelta(days=day - 1)


def test_s112_1_this_week_runs_from_a_utc_midnight_and_each_earlier_week_ends_where_the_later_starts(
    tmp_path: Path,
) -> None:
    measured, github = Weeks([(ratio("Human touch", 0.1),)]), GitHub()
    checkout = FakeGit(product(TOUCH), entered=ago(100))
    given = sources(tmp_path, measure=measured, graphql=github, git=checkout, now=lambda: NOW)
    found = retro.read(REPO, GOALS, tmp_path, given)
    assert [(w.start, w.end) for w in measured.asked] == [
        (midnight(27), NOW),  # 7 days and the hours since today's midnight
        (midnight(20), midnight(27)),
        (midnight(13), midnight(20)),  # the met streak's earlier weeks are aligned too
        (midnight(6), midnight(13)),
    ]
    assert as_json(found)["window"] == {
        "start": "2026-09-27T00:00:00+00:00",
        "end": "2026-10-04T15:30:00+00:00",
        "previous_start": "2026-09-20T00:00:00+00:00",
    }
    assert found.goals is not None and found.goals.goals[0].met_weeks == 4
    # the third week the work is counted in, --stalled-weeks 3, starts at a midnight
    assert [v["since"] for q, v in github.asked if q == reads.ISSUES] == ["2026-09-13T00:00:00Z"]


def cached(folder: Path | None, measured: Weeks, **changes: Any) -> WeekMeasures:
    given = {
        "repo": REPO,
        "arguments": ("--bot=b", "--incident-label=incident"),
        "digest": "d1",
        "now": NOW,
        **changes,
    }
    return WeekMeasures(folder=folder, measure=lambda window: measured(REPO, window, PLAIN, None), **given)


def git_checkout(path: Path) -> Path:
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path


FULL = (ratio("Human touch", 0.1), hours("Issue to release", 20.0, 40.0), hours("Time to restore", None))


def test_s112_3_a_closed_week_is_measured_once_and_the_next_gather_reads_its_file(tmp_path: Path) -> None:
    from shipmill.host.origin_head import run_git

    checkout = git_checkout(tmp_path / "repo")
    state = state_folder(checkout)
    assert state is not None and state == (checkout / ".git" / "shipmill").resolve()
    measured = Weeks([FULL])
    given = sources(tmp_path, measure=measured, git=run_git, now=lambda: NOW)
    told = [as_json(retro.read(REPO, Asked(counted=APP), checkout, given)) for _ in range(2)]
    assert told[0] == told[1]
    previous = Window(midnight(20), midnight(27))
    assert measured.asked.count(previous) == 1  # the second gather read the closed week from its file
    (path,) = (state / "metrics").iterdir()
    kept = json.loads(path.read_text(encoding="utf-8"))
    assert kept["key"] == {
        "repo": "o/r",
        "start": "2026-09-20T00:00:00Z",
        "end": "2026-09-27T00:00:00Z",
        "arguments": ["--blocker-label=release-blocker", f"--bot={BOT}[bot]", "--incident-label=incident"],
        "metrics": retro.digest(),
    }
    canonical = json.dumps(kept["key"], sort_keys=True, separators=(",", ":"))
    assert path.name == hashlib.sha256(canonical.encode("utf-8")).hexdigest() + ".json"
    assert week_measures.read(path).report() == WeekReport(previous.start, previous.end, FULL)


def test_s112_4_the_key_hashes_the_files_the_measures_are_worked_out_in() -> None:
    source = ROOT / "src" / "shipmill"
    assert {"commands/script_metrics.py", "domain/measures/weekly.py", "forge/measure_reads.py"} <= set(
        retro.MEASURED_IN
    )
    whole = b"".join((source / name).read_bytes() for name in retro.MEASURED_IN)
    assert retro.digest() == hashlib.sha256(whole).hexdigest()


def test_3491_the_key_hashes_every_domain_module_the_measures_reach() -> None:
    """A change of a rule they count by (whom to trust, what an agent wrote, which label) measures anew"""
    source = ROOT / "src"
    listed = {f"shipmill.{name.removesuffix('.py').replace('/', '.')}" for name in retro.MEASURED_IN}
    reached = {
        target
        for name in retro.MEASURED_IN
        for imp in imports(source / "shipmill", source / "shipmill" / name)
        for target in (imp.target, *(f"{imp.target}.{part}" for part in imp.names))
        if under(target, ("shipmill.domain",)) and (source / Path(*target.split("."))).with_suffix(".py").is_file()
    }
    assert reached <= listed


def test_s112_4_the_key_changes_with_the_repo_bounds_arguments_and_the_codes_digest(tmp_path: Path) -> None:
    folder, measured = tmp_path / "cache", Weeks([FULL])
    week = Window(midnight(20), midnight(27))
    cached(folder, measured)(week)
    cached(folder, measured)(week)
    assert len(measured.asked) == 1  # the same key: read from its file
    changed: list[dict[str, Any]] = [
        {"repo": RepoName("o/other")},
        {"arguments": ("--bot=b", "--incident-label=outage")},
        {"arguments": ("--bot=b", "--incident-label=incident", "--environment=prod")},
        {"digest": "d2"},
    ]
    for k, change in enumerate(changed, start=2):
        cached(folder, measured, **change)(week)
        assert len(measured.asked) == k, change
    cached(folder, measured)(Window(week.start - dt.timedelta(days=1), week.end))
    assert len(measured.asked) == 6  # other bounds
    cached(folder, measured, repo=RepoName("O/R"))(week)
    assert len(measured.asked) == 6  # the repo is lowercased


def test_3553_the_key_names_the_blocker_label() -> None:
    """A week counted by one label is never served for another"""
    asked = {Asked(counted=Counted(blocker_label=label)).arguments() for label in ("release-blocker", "stop", None)}
    assert len(asked) == 3


def test_s112_5_the_open_week_and_one_ended_under_an_hour_ago_are_always_measured_and_never_written(
    tmp_path: Path,
) -> None:
    folder, measured = tmp_path / "cache", Weeks([FULL])
    recent = Window(NOW - dt.timedelta(days=7, minutes=59), NOW - dt.timedelta(minutes=59))
    closed = Window(NOW - dt.timedelta(days=7, hours=1), NOW - dt.timedelta(hours=1))
    for window in (retro_weeks.open_window(NOW, 7), recent):
        cached(folder, measured)(window)
        cached(folder, measured)(window)
    assert len(measured.asked) == 4 and not folder.exists()
    cached(folder, measured)(closed)  # ended exactly an hour ago: closed
    cached(folder, measured)(closed)
    assert len(measured.asked) == 5 and len(list(folder.glob("*.json"))) == 1


def keep(folder: Path, key: week_measures.Key, measures: list[dict[str, Any]]) -> Path:
    """A kept week's file, its key hashing to its name, with the measures as given"""
    folder.mkdir(exist_ok=True)
    path = folder / f"{week_measures.key_name(key)}.json"
    report = {"start": key["start"], "end": key["end"], "measures": measures}
    path.write_text(json.dumps({"key": key, "report": report}), encoding="utf-8")
    return path


SINCE, UNTIL = "2026-09-20T00:00:00Z", "2026-09-27T00:00:00Z"
WELL = {"measure": "Human touch", "value": 0.1, "unit": "ratio", "text": "10%", "detail": ""}


@pytest.mark.parametrize(
    "content",
    [
        pytest.param("not json", id="not JSON"),
        pytest.param("[]", id="not an object"),
        pytest.param('{"report": {}}', id="no key"),
        pytest.param('{"key": {"repo": "o/r"}, "report": {"start": "", "end": "", "measures": []}}', id="a short key"),
        pytest.param({"repo": "o/other"}, id="a key that doesn't hash to its name"),
        pytest.param({"end": "2026-09-27T00:00:00"}, id="a key whose end has no offset"),
        pytest.param([5, 6, []], id="a report whose bounds aren't times"),
        pytest.param(["2026-09-13T00:00:00Z", SINCE, []], id="a report of another week"),
        pytest.param([SINCE, UNTIL, "none"], id="a report whose measures aren't a list"),
    ],
)
def test_s112_6_a_malformed_cache_file_is_refused_naming_it(tmp_path: Path, content: object) -> None:
    folder, measured = tmp_path / "cache", Weeks([FULL])
    week = Window(midnight(20), midnight(27))
    reader = cached(folder, measured)
    key = reader.key(week)
    path = folder / f"{week_measures.key_name(key)}.json"
    folder.mkdir()
    if isinstance(content, dict):
        text = json.dumps({"key": {**key, **content}, "report": {"start": SINCE, "end": UNTIL, "measures": []}})
    elif isinstance(content, list):  # a key that hashes to its name, with a report gather never writes for it
        text = json.dumps({"key": key, "report": dict(zip(("start", "end", "measures"), content, strict=True))})
    else:
        text = str(content)
    path.write_text(text, encoding="utf-8")
    for step in (lambda: reader(week), reader.prune):
        with pytest.raises(ShipmillError) as refused:
            step()
        assert str(path) in str(refused.value) and refused.value.fix == "delete it and gather again"
    assert measured.asked == [] and path.read_text(encoding="utf-8") == text  # never silently read again


@pytest.mark.parametrize(
    "measure",
    [
        pytest.param({**WELL, "unit": "days"}, id="a measure in no unit"),
        pytest.param({**WELL, "value": "0.1"}, id="a measure whose value is text"),
        pytest.param({**WELL, "p90": 1.0}, id="a p90 with no count"),
        pytest.param({k: v for k, v in WELL.items() if k != "detail"}, id="a measure with no detail"),
    ],
)
def test_s112_6_a_malformed_measure_is_refused_where_its_week_is_served_alone(
    tmp_path: Path, measure: dict[str, Any]
) -> None:
    folder, measured = tmp_path / "cache", Weeks([FULL])
    week = Window(midnight(20), midnight(27))
    reader = cached(folder, measured)
    path = keep(folder, reader.key(week), [measure])
    with pytest.raises(ShipmillError) as refused:
        reader(week)
    assert str(path) in str(refused.value) and refused.value.fix == "delete it and gather again"
    assert measured.asked == []
    reader.prune()
    assert path.exists()


def test_s112_7_a_week_an_earlier_release_kept_stops_no_gather_and_goes_after_60_days(tmp_path: Path) -> None:
    # before 0.390.0 a measure had no `detail`, and another digest: no gather serves such a file
    earlier = {"measure": "Human touch", "value": 0.1, "unit": "ratio", "text": "10%"}
    folder = tmp_path / "cache"
    before = cached(folder, Weeks([FULL]), digest="an earlier release's")
    old = Window(NOW - dt.timedelta(days=68), NOW - dt.timedelta(days=61))
    young = Window(NOW - dt.timedelta(days=66), NOW - dt.timedelta(days=59))
    gone, left = (keep(folder, before.key(week), [earlier]) for week in (old, young))
    measured = Weeks([FULL])
    now = cached(folder, measured)
    now.prune()
    assert not gone.exists() and left.exists()
    assert now(young).measures == FULL and len(measured.asked) == 1  # measured again beside it


def test_s112_7_a_gather_prunes_weeks_ended_over_60_days_ago_and_keeps_nothing_outside_git(tmp_path: Path) -> None:
    from shipmill.host.origin_head import run_git

    folder, measured = tmp_path / "cache", Weeks([FULL])
    old = Window(NOW - dt.timedelta(days=68), NOW - dt.timedelta(days=61))
    young = Window(NOW - dt.timedelta(days=66), NOW - dt.timedelta(days=59))
    for window in (old, young):
        cached(folder, measured)(window)
    assert len(list(folder.glob("*.json"))) == 2
    cached(folder, measured).prune()
    (kept,) = folder.glob("*.json")
    assert week_measures.read(kept).window.end == young.end
    # outside a git checkout: no state folder, so every week is measured and nothing is written
    plain = tmp_path / "plain"
    plain.mkdir()
    assert state_folder(plain) is None and state_folder(tmp_path / "missing") is None
    measured = Weeks([FULL])
    for _ in range(2):
        retro.read(REPO, Asked(), plain, sources(tmp_path, measure=measured, git=run_git, now=lambda: NOW))
    assert len(measured.asked) == 4 and list(plain.iterdir()) == []


# -- one report at a time on a host (spec 112) --------------------------------------------------

# Holds the report lock as gather does: writes "held" once it has it, keeps it until the release
# file exists, then writes "done"
HOLD_REPORT = (
    "import pathlib, sys, time; from shipmill.store import report_lock\n"
    "with report_lock.held(sys.argv[1], pathlib.Path(sys.argv[2])):\n"
    "    marker, release = pathlib.Path(sys.argv[3]), pathlib.Path(sys.argv[4])\n"
    "    marker.write_text('held'); deadline = time.monotonic() + 60\n"
    "    while not release.exists() and time.monotonic() < deadline: time.sleep(0.02)\n"
    "    marker.write_text('done')\n"
)
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals and flock")


def wait_until(ready: Callable[[], object], what: str) -> None:
    deadline = time.monotonic() + 20
    while not ready():
        assert time.monotonic() < deadline, what
        time.sleep(0.02)


def holding(lock: Path, repo: str, marker: Path, release: Path, **popen: Any) -> subprocess.Popen[str]:
    command = [sys.executable, "-c", HOLD_REPORT, repo, str(lock), str(marker), str(release)]
    return subprocess.Popen(command, text=True, **popen)


def hold_report(lock: Path, repo: str, marker: Path, release: Path) -> subprocess.Popen[str]:
    holder = holding(lock, repo, marker, release)
    wait_until(lambda: marker.exists() and marker.read_text() == "held", "the holder never took the lock")
    return holder


def test_s112_8_a_second_gather_waits_for_the_host_lock_and_runs_once_the_first_exits(tmp_path: Path) -> None:
    lock = tmp_path / "report.lock"
    first_marker, second_marker, release, err = (tmp_path / n for n in ("first", "second", "release", "err"))
    first = hold_report(lock, "o/first", first_marker, release)
    try:
        with err.open("w") as stderr:
            second = holding(lock, "o/second", second_marker, release, stderr=stderr)
        wait_until(lambda: "waiting for this host's report lock" in err.read_text(), "the second never waited")
        assert "o/first (pid " in err.read_text()
        assert not second_marker.exists(), "the second gather ran while the first held the lock"
    finally:
        release.touch()
    assert first.wait(timeout=20) == 0
    assert second.wait(timeout=20) == 0
    assert (first_marker.read_text(), second_marker.read_text()) == ("done", "done")


def test_s112_8_the_locks_path_is_the_users_cache() -> None:
    tail = Path("shipmill", "locks", "report.lock")
    assert report_lock.path_of({"XDG_CACHE_HOME": "/x"}) == Path("/x") / tail
    assert report_lock.path_of({}) == Path.home() / ".cache" / tail


@pytest.mark.parametrize("words", [("script", "retro", "gather"), ("goals", "report")])
def test_s112_8_each_command_takes_the_host_lock_before_any_read(words: tuple[str, ...], tmp_path: Path) -> None:
    xdg = tmp_path / "xdg"
    marker, release, err = tmp_path / "marker", tmp_path / "release", tmp_path / "err"
    holder = hold_report(xdg / "shipmill" / "locks" / "report.lock", "o/holder", marker, release)
    gather = None
    try:
        with err.open("w") as stderr:
            env = {**os.environ, "XDG_CACHE_HOME": str(xdg), "PATH": os.defpath}
            command = [sys.executable, "-m", "shipmill", *words, "o/r", "--checkout", str(tmp_path)]
            gather = subprocess.Popen(command, stderr=stderr, stdout=subprocess.DEVNULL, env=env)
        wait_until(lambda: "waiting for this host's report lock" in err.read_text(), "gather never waited")
        assert gather.poll() is None
    finally:
        if gather is not None:
            gather.kill()
            gather.wait()
        release.touch()
    assert holder.wait(timeout=20) == 0


def test_s112_8_after_10_minutes_waiting_a_gather_is_refused_naming_the_holder(tmp_path: Path) -> None:
    lock, marker, release = tmp_path / "report.lock", tmp_path / "marker", tmp_path / "release"
    holder = hold_report(lock, "o/holder", marker, release)
    ticks = iter(range(0, 10_000, 100))  # each read of the clock is 100 s later
    slept: list[float] = []
    said: list[str] = []
    held = report_lock.held("o/r", lock, clock=lambda: next(ticks), sleep=slept.append, say=said.append)
    try:
        assert report_lock.WAIT == 600
        with pytest.raises(ShipmillError) as raised, held:
            pytest.fail("the lock was taken while another process held it")
        assert str(raised.value) == f"another report holds this host's lock: o/holder (pid {holder.pid}) for 0 min"
        assert len(slept) == 5  # waited at 100 to 500 s, gave up at 600
        assert len(said) == 1  # said once
    finally:
        release.touch()
    assert holder.wait(timeout=20) == 0


@posix_only
def test_s112_9_a_killed_holder_frees_the_lock_at_once(tmp_path: Path) -> None:
    lock, marker, release = tmp_path / "report.lock", tmp_path / "marker", tmp_path / "release"
    holder = hold_report(lock, "o/holder", marker, release)
    holder.send_signal(signal.SIGKILL)
    holder.wait()
    slept: list[float] = []
    with report_lock.held("o/next", lock, wait=0, sleep=slept.append):
        assert json.loads(lock.read_text())["repo"] == "o/next"
    assert slept == []


def test_s112_8_a_holder_that_hasnt_named_itself_is_said_so(tmp_path: Path) -> None:
    now = dt.datetime(2026, 12, 2, 12, 30, tzinfo=dt.UTC)
    lock = tmp_path / "report.lock"
    for text in ("", '{"repo": "o/r"', "[]", '{"repo": "o/r", "pid": 7}'):
        lock.write_text(text)
        with lock.open("a+") as handle:
            assert report_lock.holder(handle, now) == "a holder that hasn't named itself yet"
    lock.write_text('{"repo": "o/r", "pid": 7, "since": "2026-12-02T12:00:00+00:00"}\n')
    with lock.open("a+") as handle:
        assert report_lock.holder(handle, now) == "o/r (pid 7) for 30 min"
