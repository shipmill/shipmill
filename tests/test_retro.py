"""The github-ship-watch retro's comparison, PR classification, proposal dedupe, and report
per goal (spec 027), from fixtures"""

import argparse
import ast
import datetime as dt
import hashlib
import importlib.util
import inspect
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import question_family
from shipmill.agent_marker import marked
from shipmill.model import CommentRef

from . import asks, questions, reviews, threads, verdicts

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "github-ship-watch" / "scripts"
SCRIPT = SCRIPTS / "retro.py"
END = dt.datetime(2026, 10, 4, tzinfo=dt.timezone.utc)  # noqa: UP017 (runs under 3.10 too, as the script does)
START = END - dt.timedelta(days=7)
SHA = "a" * 40


@pytest.fixture(scope="module")
def rt() -> ModuleType:
    sys.path.insert(0, str(SCRIPTS))  # retro imports metrics, as when run from its folder
    try:
        spec = importlib.util.spec_from_file_location("retro", SCRIPT)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module  # dataclasses look their module up by name
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(SCRIPTS))
    return module


def day(n: float) -> str:
    return (END - dt.timedelta(days=n)).isoformat().replace("+00:00", "Z")


def pull(number: int, merged: str | None, closed: str, *reviews: tuple[str, str]) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"PR {number}",
        "url": f"https://github.com/o/r/pull/{number}",
        "mergedAt": merged,
        "closedAt": closed,
        "reviews": [{"author": {"login": login}, "state": state} for login, state in reviews],
    }


def test_proposals_matching_an_open_issue_are_duplicates(rt: ModuleType) -> None:
    issues = [{"number": 12, "title": "Add a check: CHANGELOG entries end with (#N)"}, {"number": 3, "title": "Other"}]
    titles = ["add a check  changelog entries end with #N.", "Teach the watch about stuck lanes"]
    verdicts = rt.dedupe(titles, issues)
    assert [(v.duplicate, v.existing) for v in verdicts] == [
        (12, "Add a check: CHANGELOG entries end with (#N)"),
        (None, ""),
    ]


def test_an_empty_proposal_title_is_refused(rt: ModuleType) -> None:
    with pytest.raises(SystemExit) as refused:
        rt.dedupe(["  ...  "], [])
    assert refused.value.code == 2


def test_two_proposals_with_one_title_are_refused(rt: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as refused:
        rt.dedupe(["Add a lint", "add a LINT."], [])
    assert refused.value.code == 2
    assert "two proposals share a title" in capsys.readouterr().err


MET = "Direction: G-7 met for 4 weeks"
STALLED = "Direction: G-7 stalled for 3 weeks"


def issue_reads(
    open_issues: list[dict[str, Any]], closed: Mapping[str, list[dict[str, Any]]]
) -> tuple[list[list[str]], Callable[[list[str]], subprocess.CompletedProcess[str]]]:
    """A fake gh: `issue list --state open` gives open_issues, a closed search gives the
    closed issues keyed by its query; every command is recorded"""
    ran: list[list[str]] = []

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        ran.append(cmd)
        assert cmd[:3] == ["gh", "issue", "list"], cmd
        state = cmd[cmd.index("--state") + 1]
        if state == "open":
            return subprocess.CompletedProcess(cmd, 0, json.dumps(open_issues), "")
        assert state == "closed", cmd
        return subprocess.CompletedProcess(cmd, 0, json.dumps(closed[cmd[cmd.index("--search") + 1]]), "")

    return ran, run


def dedupe_args(*titles: str, as_json: bool = False) -> argparse.Namespace:
    return argparse.Namespace(repo="o/r", title=list(titles), json=as_json)


def test_a_proposal_closed_as_not_planned_reads_declined(rt: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    """#1765: a Direction proposal the maintainer declined is never opened again (D-10)"""
    closed = {
        "in:title direction g 7 met for 4 weeks": [
            {"number": 40, "title": "Direction: G-7 met for 4 weeks", "stateReason": "NOT_PLANNED"},
            {"number": 41, "title": "Direction: G-7 met for 4 weeks, again?", "stateReason": "NOT_PLANNED"},
        ],
        "in:title direction g 7 stalled for 3 weeks": [
            {"number": 30, "title": "direction: g-7 stalled for 3 weeks", "stateReason": "COMPLETED"},
        ],
    }
    ran, run = issue_reads([], closed)
    assert rt.dedupe_command(dedupe_args(MET, STALLED), run) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"DECLINED   {MET} (closed as not planned as #40)",
        f"NEW        {STALLED}",
    ]
    searched = [cmd for cmd in ran if "closed" in cmd]
    assert len(searched) == 2
    assert all("stateReason" in cmd[cmd.index("--json") + 1] for cmd in searched)


def test_a_declined_proposal_has_its_field_in_json(rt: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    closed = {"in:title direction g 7 met for 4 weeks": [{"number": 40, "title": MET, "stateReason": "NOT_PLANNED"}]}
    _, run = issue_reads([], closed)
    assert rt.dedupe_command(dedupe_args(MET, as_json=True), run) == 1
    assert json.loads(capsys.readouterr().out) == {"title": MET, "duplicate": None, "existing": "", "declined": 40}


def test_an_open_match_reads_duplicate_without_a_closed_search(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    ran, run = issue_reads([{"number": 50, "title": MET}], {})
    assert rt.dedupe_command(dedupe_args(MET), run) == 1
    assert capsys.readouterr().out.splitlines() == [f"DUPLICATE  {MET} (open as #50: {MET})"]
    assert [cmd for cmd in ran if "closed" in cmd] == []


def test_every_title_new_exits_zero(rt: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    _, run = issue_reads([], {"in:title direction g 7 met for 4 weeks": []})
    assert rt.dedupe_command(dedupe_args(MET), run) == 0
    assert capsys.readouterr().out.splitlines() == [f"NEW        {MET}"]


def test_a_closed_search_at_the_limit_is_refused(rt: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    many = [{"number": n, "title": f"Direction {n}", "stateReason": "COMPLETED"} for n in range(rt.ISSUE_LIMIT)]
    _, run = issue_reads([], {"in:title direction g 7 met for 4 weeks": many})
    with pytest.raises(SystemExit) as refused:
        rt.dedupe_command(dedupe_args(MET), run)
    assert refused.value.code == 2
    assert "closed issues" in capsys.readouterr().err


def test_refused_and_reworked_pulls_are_the_windows(rt: ModuleType) -> None:
    pulls = [
        pull(1, None, day(2)),  # refused
        pull(2, None, day(9)),  # refused before the window
        pull(3, day(1), day(1), ("bob", "CHANGES_REQUESTED"), ("bob", "APPROVED"), ("amy", "CHANGES_REQUESTED")),
        pull(4, day(1), day(1), ("bob", "APPROVED")),  # merged as first reviewed
        pull(5, day(8), day(8), ("bob", "CHANGES_REQUESTED")),  # merged before the window
    ]
    refused, reworked = rt.classify(pulls, START, END)
    assert [(p.number, p.why) for p in refused] == [(1, "closed without a merge")]
    assert [(p.number, p.why) for p in reworked] == [(3, "changes requested by @amy, @bob")]


def measures(*pairs: tuple[str, str]) -> dict[str, Any]:
    return {"measures": [{"measure": name, "text": text} for name, text in pairs]}


def test_the_windows_compare_measure_by_measure(rt: ModuleType) -> None:
    previous = measures(("Lead time for changes", "median 2.0 d"), ("Deploy frequency", "no data"))
    current = measures(("Deploy frequency", "1.0 per week"), ("Lead time for changes", "median 1.0 d"))
    assert [(c.measure, c.previous, c.current) for c in rt.compare(previous, current)] == [
        ("Deploy frequency", "no data", "1.0 per week"),
        ("Lead time for changes", "median 2.0 d", "median 1.0 d"),
    ]
    with pytest.raises(SystemExit):
        rt.compare(measures(), current)


# -- the report per goal (spec 027) -------------------------------------------------------------


def iso(moment: dt.datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def report(end: dt.datetime, *found: dict[str, Any]) -> dict[str, Any]:
    """metrics.py's --json for the 7 days to end"""
    return {"start": iso(end - dt.timedelta(days=7)), "end": iso(end), "measures": list(found)}


def hours_measure(name: str, median: float | None, p90: float | None = None) -> dict[str, Any]:
    if median is None:
        return {"measure": name, "value": None, "unit": "hours", "text": "no data"}
    text = f"median {median:.1f} h, p90 {(p90 or median):.1f} h"
    return {"measure": name, "value": median, "unit": "hours", "text": text, "p90": p90 or median}


def ratio_measure(name: str, value: float | None) -> dict[str, Any]:
    text = "no data" if value is None else f"{value:.0%}"
    return {"measure": name, "value": value, "unit": "ratio", "text": text}


def measure(metric: str, comparison: str, target: float, unit: str, text: str) -> dict[str, Any]:
    return {"metric": metric, "comparison": comparison, "target": target, "unit": unit, "text": text}


def comment(body: str, when: str, association: str = "OWNER", login: str = "amy", kind: str = "User") -> dict[str, Any]:
    return {
        "body": body,
        "createdAt": when,
        "authorAssociation": association,
        "author": {"__typename": kind, "login": login},
    }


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


def plan(serves: str) -> str:
    return f"## Plan\n\n- Serves: {serves}\n- Files: a\n- Order: b\n- Proof: c\n\nSummary"


def connection(nodes: list[dict[str, Any]]) -> dict[str, Any]:
    return {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}


def graphql(rt: ModuleType, issues: list[dict[str, Any]], pulls: list[dict[str, Any]]) -> Callable[..., dict[str, Any]]:
    def run(query: str, variables: dict[str, Any]) -> dict[str, Any]:
        if query == rt.ISSUES:
            return {"data": {"repository": {"issues": connection(issues)}}}
        assert query == rt.MERGED, query
        return {"data": {"repository": {"pullRequests": connection(pulls)}}}

    return run


def done(stdout: str = "", code: int = 0, stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, stdout, stderr)


def commands(
    heads: str = f"{SHA}\n{SHA}\n",
    product: subprocess.CompletedProcess[str] | None = None,
    entered: str = "",
    origin: subprocess.CompletedProcess[str] | None = None,
) -> tuple[list[list[str]], Callable[[list[str]], subprocess.CompletedProcess[str]]]:
    """A fake command run: git rev-parse prints heads (origin for `--verify origin/HEAD`, SHA by
    default), git ls-tree and git show give the checkout's files as origin/HEAD's commit,
    shipmill product show gives product, git log prints entered; every command is recorded"""
    ran: list[list[str]] = []

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        ran.append(cmd)
        if cmd[0] == "git" and "rev-parse" in cmd and "--verify" in cmd:
            return origin or done(f"{SHA}\n")
        if cmd[0] == "git" and "rev-parse" in cmd:
            return done(heads)
        if cmd[0] == "git" and "ls-tree" in cmd:
            root = Path(cmd[2])
            tops = [root / name for name in cmd[cmd.index("--") + 1 :]]
            found = sorted(f for top in tops for f in ([top] if top.is_file() else top.rglob("*")) if f.is_file())
            return done("".join(f"{f.relative_to(root).as_posix()}\0" for f in found))
        if cmd[0] == "git" and "show" in cmd:
            commit, name = cmd[-1].split(":", 1)
            assert commit == SHA, cmd
            return done((Path(cmd[2]) / name).read_text(encoding="utf-8"))
        if cmd[0] == "git" and "log" in cmd:
            return done(entered)
        assert cmd[:3] == ["shipmill", "product", "show"], cmd
        assert product is not None
        return product

    return ran, run


def arguments(checkout: Path, **overrides: Any) -> argparse.Namespace:
    values: dict[str, Any] = {
        "repo": "o/r",
        "days": 7,
        "bot": ["shipmill-app[bot]"],
        "json": True,
        "goals": True,
        "checkout": checkout,
        "stalled_weeks": 3,
        "met_weeks": 4,
        "decisions": False,
        "raise_at": 2,
        "lower_after": 4,
        "lower_rate": 90,
        "lower_min": 10,
        "revert_days": 14,
        "role": [],
        "reviews": False,
    }
    return argparse.Namespace(**{**values, **overrides})


def sources(rt: ModuleType, run: Callable[[list[str]], Any], **kw: Any) -> Any:
    reports: list[dict[str, Any]] = kw.pop("reports", [report(END), report(START)])
    asked: list[str] = kw.pop("asked", [])

    def metrics(window: Any) -> dict[str, Any]:
        asked.append(iso(window.end))
        return reports.pop(0)

    return rt.Sources(lambda cmd: [], metrics, command=run, shipmill=("shipmill",), **kw)


def test_s027_7_no_direction_reports_false_and_exits_0(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, run = commands()
    assert rt.gather(arguments(tmp_path), sources(rt, run)) == 0
    assert json.loads(capsys.readouterr().out)["goals"] == {"direction": False}
    assert rt.gather(arguments(tmp_path, json=False), sources(rt, run)) == 0
    assert "No direction (docs/product.md): no per-goal report" in capsys.readouterr().out


def test_s027_7_without_goals_the_output_has_no_goals_key(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ran, run = commands()
    assert rt.gather(arguments(tmp_path, goals=False), sources(rt, run)) == 0
    assert "goals" not in json.loads(capsys.readouterr().out)
    assert ran == []


def test_s027_7_a_checkout_without_origin_head_exits_2(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, run = commands(heads=f"{SHA}\n", origin=done(code=1))
    with pytest.raises(SystemExit) as stopped:
        rt.gather(arguments(tmp_path), sources(rt, run))
    assert stopped.value.code == 2
    err = capsys.readouterr().err
    assert "fetch origin" in err and "remote set-head origin --auto" in err


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def test_s027_7_a_checkout_behind_origin_head_gathers_origin_heads_files(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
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

    commit(
        {"README.md": "old\n", ".github/shipmill.toml": "[decisions]\nveto_hours = 6\n"},
        iso(START - dt.timedelta(days=40)),
    )
    behind = git(repo, "rev-parse", "HEAD")
    commit(
        {
            "docs/product.md": "# Product\n\n## Goals\n\n- G-1: Ship\n",
            "docs/specs/007-thing.md": "# S-007: Thing\n\nserves: G-1\n\n## Issues\n\n- #15: S-007-1\n",
            ".github/shipmill.toml": "[decisions]\nveto_hours = 12\n",
        },
        iso(END - dt.timedelta(days=30)),
    )
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    git(repo, "reset", "-q", "--hard", behind)  # another worktree's fetch moved origin/main only
    (repo / ".github" / "shipmill.toml").write_text("[decisions]\nveto_hours = 3\n", encoding="utf-8")

    read: list[str] = []

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "git":
            return subprocess.run(cmd, capture_output=True, text=True, check=False)
        assert cmd[:3] == ["shipmill", "product", "show"], cmd
        folder = Path(cmd[cmd.index("--repo") + 1])
        read.append((folder / "docs" / "product.md").read_text(encoding="utf-8"))
        assert rt.spec_goals(folder, "o/r") == {15: {"G-1"}}
        return done(json.dumps({"goals": [{"id": "G-1", "text": "Ship", "measure": None}]}))

    assert rt.gather(arguments(repo, stalled_weeks=1), sources(rt, run, graphql=graphql(rt, [], []))) == 0
    goals = json.loads(capsys.readouterr().out)["goals"]["goals"]
    assert read == ["# Product\n\n## Goals\n\n- G-1: Ship\n"]
    assert [(g["id"], g["stalled"]) for g in goals] == [("G-1", True)]  # listed 30 days ago, at origin/HEAD only
    assert rt.gather(policy_args(repo), sources(rt, run, graphql=thread_graphql(rt, [], []))) == 0
    assert json.loads(capsys.readouterr().out)["decisions"]["veto_hours"] == 12
    assert git(repo, "rev-parse", "HEAD") == behind and git(repo, "status", "--porcelain") == "M .github/shipmill.toml"


def test_s027_7_a_direction_shipmill_refuses_exits_2(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "product.md").write_text("# Broken\n", encoding="utf-8")
    _, run = commands(product=done(code=1, stderr="docs/product.md:1: no Mission"))
    with pytest.raises(SystemExit) as stopped:
        rt.gather(arguments(tmp_path), sources(rt, run))
    assert stopped.value.code == 2
    assert f"run `shipmill product check --ref origin/HEAD --repo {tmp_path}`" in capsys.readouterr().err


HOME_REFUSED = (
    "shipmill: acme/home's product direction can't be read, so nothing of this component's is given either: "
    "the read token can't be minted: no key; fix: put the App's key at ~/.shipmill/app.pem, "
    "or pass --local to read only this checkout's docs/product.md (spec 071)\n"
)


def test_a_components_retro_reads_its_own_goals_so_an_unreadable_home_never_stops_it(
    rt: ModuleType, tmp_path: Path
) -> None:
    """#1417: the report per goal reads only the repo's own goals, so `product show` runs with
    --local and a product home it can't read (S-071-7's exit 2) no longer stops the retro"""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "product.md").write_text("# Product\n", encoding="utf-8")
    own: dict[str, Any] = {"goals": [{"id": "G-1", "text": "Ship", "measure": None, "serves": []}]}
    ran: list[list[str]] = []

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        ran.append(cmd)
        if cmd[0] == "git":
            return done(f"{SHA}\n{SHA}\n")
        if "--local" not in cmd:  # a stub shipmill in a component whose home can't be read
            return done(code=2, stderr=HOME_REFUSED)
        return done(json.dumps(own))

    assert rt.read_direction(sources(rt, run), at(rt, tmp_path)) == own
    assert ran[-1] == ["shipmill", "product", "show", "--json", "--local", "--repo", str(tmp_path)]


def test_s027_8_work_counts_under_the_goals_its_trusted_verdict_spec_or_plan_names(
    rt: ModuleType, tmp_path: Path
) -> None:
    specs = tmp_path / "docs" / "specs"
    specs.mkdir(parents=True)
    (specs / "007-thing.md").write_text(
        "# S-007: Thing\n\nstatus: approved\nserves: G-2\n\n## Problem\n\n## Issues\n\n"
        "- o/r#14: S-007-1\n- #15: S-007-2\n- other/repo#16: S-007-3\n",
        encoding="utf-8",
    )
    spec_goals = rt.spec_goals(tmp_path, "o/r")
    assert spec_goals == {14: {"G-2"}, 15: {"G-2"}}
    bots = frozenset({"shipmill-app[bot]"})
    issues = [
        # the latest trusted verdict names G-1; a newer outsider's verdict naming G-3 is ignored
        issue(
            10,
            iso(END - dt.timedelta(days=1)),
            comment(verdicts.verdict("implement", serves=("G-1",)), iso(END - dt.timedelta(days=3))),
            comment(
                verdicts.verdict("implement", serves=("G-3",)), iso(END - dt.timedelta(days=2)), association="NONE"
            ),
        ),
        # the --bot App's verdict counts; spec 160: a verdict's serves names goals alone, so the
        # quality bar is a plan's
        issue(
            11,
            iso(END - dt.timedelta(days=2)),
            comment(
                verdicts.verdict("implement", serves=("G-1",)),
                iso(END - dt.timedelta(days=3)),
                association="NONE",
                login="shipmill-app",
                kind="Bot",
            ),
        ),
        issue(
            12,
            iso(END - dt.timedelta(days=2)),
            comment(verdicts.verdict("implement", serves=("G-1",)), iso(START)),
            reason="NOT_PLANNED",
        ),
        issue(13, None, comment(verdicts.verdict("implement", serves=("G-1",)), iso(START))),  # still open
        issue(14, iso(END - dt.timedelta(days=9))),  # a listed build issue, the week before
        issue(
            15,
            iso(END - dt.timedelta(days=1)),
            comment(verdicts.verdict("feature", "."), iso(START), association="NONE"),
        ),
    ]
    pulls = [
        merged(20, iso(END - dt.timedelta(days=1)), plan("G-1, G-2")),
        merged(21, iso(END - dt.timedelta(days=1)), plan("quality bar")),
        merged(22, iso(END - dt.timedelta(days=8)), plan("G-1")),
        merged(23, iso(END - dt.timedelta(days=1)), "no plan; Serves: G-1"),
    ]
    week, before = rt.served(issues, pulls, rt.weeks(END, 7, 2), spec_goals, bots)
    assert week.row("G-1") == {"issues": [10, 11], "pulls": [20]}
    assert week.row("G-2") == {"issues": [15], "pulls": [20]}
    assert week.row("G-3") == {"issues": [], "pulls": []}
    assert week.row("quality bar") == {"issues": [], "pulls": [21]}
    assert before.counts("G-1") == {"issues": 0, "pulls": 1}
    assert before.counts("G-2") == {"issues": 1, "pulls": 0}


def test_s027_8_a_plan_is_read_as_the_gate_reads_it(rt: ModuleType) -> None:
    assert rt.plan_serves(plan("G-1, quality bar")) == {"G-1", "quality bar"}
    assert rt.plan_serves("```\n## Plan\n- Serves: G-1\n```") == set()  # in a fence
    assert rt.plan_serves(plan("G-1") + "\n" + plan("G-2")) == set()  # two plans
    assert rt.plan_serves(None) == set()


def test_a_plan_serving_quality_bar_ids_counts_as_the_quality_bar(rt: ModuleType) -> None:
    """#1016: the gate passes `Q-6` and `quality bar (Q-4, Q-6)`; the retro rows them as the quality bar"""
    assert rt.plan_serves(plan("Q-6")) == {"quality bar"}
    assert rt.plan_serves(plan("G-1, quality bar (Q-4, Q-6)")) == {"G-1", "quality bar"}


def test_s027_9_status_compares_in_the_metrics_unit(rt: ModuleType) -> None:
    week = report(
        END,
        hours_measure("Issue to release", 20.0, 40.0),
        ratio_measure("Human touch", 0.2),
        hours_measure("Time to restore", None),
    )
    fast = measure("issue_to_release_median", "<", 24.0, "hours", "issue_to_release_median < 1d")
    slow_p90 = measure("issue_to_release_p90", "<", 24.0, "hours", "issue_to_release_p90 < 1d")
    touch = measure("human_touch", "<=", 0.2, "ratio", "human_touch <= 20%")
    restore = measure("time_to_restore_median", "<", 4.0, "hours", "time_to_restore_median < 4h")
    assert rt.status(fast, week) == ("met", 20.0, "median 20.0 h")
    assert rt.status(slow_p90, week) == ("not met", 40.0, "p90 40.0 h")
    assert rt.status(touch, week) == ("met", 0.2, "20%")
    assert rt.status(restore, week) == ("no data", None, "no data")
    assert rt.status(None, week) == ("no measure", None, None)


def test_s027_9_met_weeks_counts_back_and_asks_only_while_a_goal_is_met(rt: ModuleType) -> None:
    touch = measure("human_touch", "<=", 0.2, "ratio", "human_touch <= 20%")
    goals = [{"id": "G-1", "text": "a", "measure": touch}, {"id": "G-2", "text": "b", "measure": None}]
    values = [0.1, 0.2, 0.5, 0.1, 0.1]
    asked: list[int] = []

    def back(k: int) -> dict[str, Any]:
        asked.append(k)
        return report(END - dt.timedelta(days=7 * k), ratio_measure("Human touch", values[k]))

    assert rt.met_streaks(goals, back, 5) == {"G-1": 2}
    assert asked == [0, 1, 2]
    asked.clear()
    assert rt.met_streaks(goals[1:], back, 5) == {}
    assert asked == []


def at(rt: ModuleType, checkout: Path) -> Any:
    """The checkout's own files as origin/HEAD's commit, SHA"""
    return rt.Snapshot(checkout, SHA, checkout)


def test_s027_9_no_measure_runs_no_extra_week_and_a_measure_does(rt: ModuleType, tmp_path: Path) -> None:
    def direction(m: dict[str, Any] | None) -> dict[str, Any]:
        return {"goals": [{"id": "G-1", "text": "a", "measure": m}]}

    met = [report(END - dt.timedelta(days=7 * k), ratio_measure("Human touch", 0.1)) for k in range(4)]
    _, run = commands(entered=iso(END - dt.timedelta(days=100)))
    asked: list[str] = []
    src = sources(rt, run, graphql=graphql(rt, [], []), reports=met[2:], asked=asked)
    rt.goals_report(arguments(tmp_path), at(rt, tmp_path), src, direction(None), met[:2])
    assert asked == []
    touch = measure("human_touch", "<=", 0.2, "ratio", "human_touch <= 20%")
    found = rt.goals_report(arguments(tmp_path), at(rt, tmp_path), src, direction(touch), met[:2])
    assert asked == [met[1]["start"], met[2]["start"]]  # each earlier week ends where the later starts
    assert (found["goals"][0]["status"], found["goals"][0]["met_weeks"]) == ("met", 4)


def test_s027_10_a_goal_unserved_for_the_weeks_is_stalled_unless_it_is_new(rt: ModuleType, tmp_path: Path) -> None:
    direction = {"goals": [{"id": "G-1", "text": "a"}, {"id": "G-2", "text": "b", "measure": None}]}
    pulls = [merged(30, iso(END - dt.timedelta(days=16)), plan("G-2"))]  # G-2 served three weeks back
    for entered, stalled in ((END - dt.timedelta(days=30), True), (END - dt.timedelta(days=10), False)):
        ran, run = commands(entered=iso(entered) + "\n" + iso(END))
        src = sources(rt, run, graphql=graphql(rt, [], pulls))
        found = rt.goals_report(arguments(tmp_path), at(rt, tmp_path), src, direction, [report(END), report(START)])
        rows = {g["id"]: g for g in found["goals"]}
        assert (rows["G-1"]["stalled"], rows["G-1"]["weeks_unserved"]) == (stalled, 3)
        assert (rows["G-2"]["stalled"], rows["G-2"]["weeks_unserved"]) == (False, 2)
        assert rows["G-1"]["status"] == "no measure"
        assert [c for c in ran if "log" in c] == [
            [
                "git",
                "-C",
                str(tmp_path),
                "log",
                "--reverse",
                "--format=%cI",
                "-G",
                "^- G-1: ",
                SHA,
                "--",
                "docs/product.md",
                "docs/product",
            ]
        ]


def test_s027_11_off_direction_verdicts_and_unlinked_agent_pulls(rt: ModuleType, tmp_path: Path) -> None:
    direction = {"goals": [{"id": "G-1", "text": "a", "measure": None}]}
    day1, day9 = iso(END - dt.timedelta(days=1)), iso(END - dt.timedelta(days=9))

    def hits(non_goal: str) -> str:
        return verdicts.wont_fix(non_goal, "words", " Why.")

    issues = [
        issue(40, None, comment(verdicts.no_goal(" It asks for x.", revisit=True), day1)),
        issue(41, day1, comment(hits("N-3"), day1), reason="NOT_PLANNED"),
        issue(42, day1, comment(hits("N-2"), day1), reason="NOT_PLANNED"),
        issue(43, day1, comment(hits("N-3"), day1), reason="NOT_PLANNED"),
        issue(44, day1, comment(hits("N-2"), day1), reason="NOT_PLANNED"),
        issue(45, day1, comment(hits("N-9"), day1, association="NONE"), reason="NOT_PLANNED"),  # untrusted
        issue(46, None, comment(hits("N-4"), day9)),  # the week before
        # postponed, then implemented: its latest verdict is not off direction
        issue(
            47,
            None,
            comment(verdicts.no_goal(), day9),
            comment(verdicts.verdict("implement", "."), day1),
        ),
    ]
    agent = "\n\nGenerated with [Claude Code](https://claude.com/claude-code)"
    pulls = [
        merged(50, day1, "Fix it" + agent),  # agent-made, no plan: unlinked
        merged(51, day1, plan("G-9") + agent),  # names a goal the direction doesn't list
        merged(52, day1, plan("G-1") + agent),
        merged(53, day1, plan("quality bar") + agent),
        merged(54, day1, "A person's change"),
        merged(55, day1, "Trailer only", "Fix\n\nCo-Authored-By: Claude Opus <noreply@anthropic.com>"),
    ]
    _, run = commands()
    src = sources(rt, run, graphql=graphql(rt, issues, pulls))
    found = rt.goals_report(arguments(tmp_path), at(rt, tmp_path), src, direction, [report(END), report(START)])
    off = found["off_direction"]
    assert off["postponed"] == [40]
    assert off["wont_fix"] == [
        {"number": 41, "non_goal": "N-3"},
        {"number": 42, "non_goal": "N-2"},
        {"number": 43, "non_goal": "N-3"},
        {"number": 44, "non_goal": "N-2"},
    ]
    assert off["top_non_goal"] == "N-2"  # two each: the lowest id
    assert off["previous"] == {"postponed": 0, "wont_fix": 1, "top_non_goal": "N-4"}
    assert [u["number"] for u in found["unlinked"]] == [50, 51, 55]
    assert found["quality_bar"] == {"issues": [], "pulls": [53], "previous": {"issues": 0, "pulls": 0}}
    text = "\n".join(rt.goals_text(found))
    assert "most cited N-2" in text and "#50 PR 50" in text


def test_s027_12_the_weekly_retro_reports_goals_and_proposes_but_never_edits_the_direction() -> None:
    skill = (SCRIPTS.parent / "SKILL.md").read_text(encoding="utf-8")
    retro = " ".join(skill.split("## Weekly retro\n", 1)[1].split("\n## ", 1)[0].split())
    flags = subprocess.run(
        [sys.executable, str(SCRIPT), "gather", "--help"], capture_output=True, text=True, check=True
    ).stdout
    for flag in ("--goals", "--checkout", "--met-weeks", "--stalled-weeks", "--bot"):
        assert f"{flag} " in flags and flag in retro, flag  # the skill names only flags gather has
    assert "Always pass `--goals --checkout <dir>`, a checkout of the repo fetched with `git -C <dir> fetch" in retro
    assert "with `[agents] app_id` also pass `--bot <slug>[bot]`, the App that posts triage's verdicts" in retro
    assert "a section **Goals**: a row per goal (id, served this week and the week before, measure status" in retro
    assert "the quality-bar row, the off-direction counts with the most-cited non-goal, and the unlinked" in retro
    assert "Without a direction it says so in one line" in retro
    assert "`met_weeks` reached `--met-weeks`: `Direction: G-n met for N weeks`" in retro
    assert "`stalled` is true: `Direction: G-n stalled for N weeks`" in retro
    assert "`scripts/retro.py dedupe <owner/repo> --title" in retro
    assert "At most one is open per goal: dedupe passes both of the goal's titles" in retro
    assert (
        "It never edits `docs/product.md` or `docs/product/`, never runs a `shipmill product` edit command"
        " (`add`, `edit`, `retire`, `measure`), and never opens a pull request that changes the direction"
    ) in retro


# -- issue to release by stage (spec 066) --------------------------------------------------------

STAGE_NAMES = ("Issue to PR opened", "PR opened to merged", "Merged to release")


def staged_week(
    end: dt.datetime,
    release: tuple[float, float] | None,
    lead: tuple[float, float] | None,
    stages: Mapping[str, tuple[float, float] | None],
    touch: float = 0.5,
) -> dict[str, Any]:
    """metrics.py's JSON with Issue to release, Lead time, Human touch, and the three stages
    after an issue's opening, each (median, p90) or None for no data"""
    found = [
        hours_measure("Lead time for changes", *(lead or (None,))),
        hours_measure("Issue to release", *(release or (None,))),
        *(hours_measure(name, *(stages.get(name) or (None,))) for name in STAGE_NAMES),
        ratio_measure("Human touch", touch),
    ]
    return report(end, *found)


def goal(n: int, metric: str, comparison: str, target: float, unit: str = "hours") -> dict[str, Any]:
    return {"id": f"G-{n}", "text": f"goal {n}", "measure": measure(metric, comparison, target, unit, f"{metric} x")}


def goal_rows(
    rt: ModuleType, tmp_path: Path, goals: list[dict[str, Any]], weeks: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    _, run = commands(entered=iso(END - dt.timedelta(days=100)))
    src = sources(rt, run, graphql=graphql(rt, [], []), reports=[])
    found = rt.goals_report(arguments(tmp_path), at(rt, tmp_path), src, {"goals": goals}, weeks)
    return {g["id"]: g for g in found["goals"]}


def test_s066_8_metric_measures_maps_each_registry_metric_and_reads_metrics_py_json(
    rt: ModuleType, tmp_path: Path
) -> None:
    from shipmill.product import Metric, Unit

    from .test_metrics import data, staged, window

    assert set(rt.METRIC_MEASURES) == {m.value for m in Metric}
    stage_metrics = [m for m in Metric if m.value.startswith(("issue_to_agent_", "issue_to_pr", "pr_to_", "merge_to_"))]
    assert len(stage_metrics) == 12 and all(m.unit is Unit.HOURS for m in stage_metrics)
    mx = importlib.import_module("shipmill.scripts.metrics")  # the module retro imports
    w = window(mx)
    full = json.loads(mx.render("o/r", 30, w, mx.measures(staged(mx), w), "json"))
    empty = json.loads(mx.render("o/r", 30, w, mx.measures(data(mx), w), "json"))
    for metric in stage_metrics:
        name, key = rt.METRIC_MEASURES[metric.value]
        assert key == ("p90" if metric.value.endswith("_p90") else "value")
        found = next(m for m in full["measures"] if m["measure"] == name)
        value = float(found[key])
        assert rt.status(measure(metric.value, "<=", value, "hours", "x"), full)[:2] == ("met", value)
        assert rt.status(measure(metric.value, "<", value, "hours", "x"), full)[:2] == ("not met", value)
        assert rt.status(measure(metric.value, "<", value, "hours", "x"), empty)[:2] == ("no data", None)


def test_s078_7_metric_measures_maps_each_quality_metric_and_setup_offers_it(rt: ModuleType) -> None:
    from shipmill.product import Metric

    from . import test_metrics as tm

    quality = {
        "first_pass_merge_rate": ("First-pass merge rate", "value", "ratio"),
        "plan_match": ("Plan match", "value", "ratio"),
        "review_time_median": ("Review time", "value", "hours"),
        "review_time_p90": ("Review time", "p90", "hours"),
    }
    assert {m: rt.METRIC_MEASURES[m] for m in quality} == {m: (n, k) for m, (n, k, _) in quality.items()}
    assert {m: Metric(m).unit.value for m in quality} == {m: u for m, (_, _, u) in quality.items()}
    assert "rework_cycles" not in rt.METRIC_MEASURES and "rework_cycles" not in {m.value for m in Metric}
    mx = importlib.import_module("shipmill.scripts.metrics")  # the module retro imports
    approved, files = tm.review("APPROVED", tm.day(2)), tm.plan("- Files: `src/a.py`")
    pulls = [
        tm.agent(1, reviews=(approved,), files=("src/a.py",), body=files),
        tm.agent(2, reviews=(tm.review("APPROVED", tm.day(1.5)),), files=("src/b.py",), body=files),
        tm.pull(3, tm.day(2)),  # a person's PR: not measured
    ]
    w = tm.window(mx)
    full = json.loads(mx.render("o/r", 30, w, mx.measures(tm.data(mx, pulls=pulls), w), "json"))
    empty = json.loads(mx.render("o/r", 30, w, mx.measures(tm.data(mx), w), "json"))
    for metric, (name, key, unit) in quality.items():
        value = float(next(m for m in full["measures"] if m["measure"] == name)[key])
        assert rt.status(measure(metric, "<=", value, unit, "x"), full)[:2] == ("met", value), metric
        assert rt.status(measure(metric, "<", value, unit, "x"), full)[:2] == ("not met", value), metric
        assert rt.status(measure(metric, "<", value, unit, "x"), empty)[:2] == ("no data", None), metric
    assert rt.status(measure("plan_match", ">=", 0.5, "ratio", "x"), full)[:2] == ("met", 0.5)
    setup = " ".join((SCRIPTS.parents[1] / "shipmill-setup" / "SKILL.md").read_text(encoding="utf-8").split())
    offered = setup.split("offer a measure from the registry", 1)[1].split("Write only the measures", 1)[0]
    for metric in quality:
        assert f"`{metric}`" in offered, metric
    assert "rework_cycles" not in offered


DECIDED_METRICS = {
    "decided_credited": "Decided work credited",
    "decided_written_as_decider": "Decided work written as the decider",
}


def test_s109_9_metric_measures_maps_each_decided_metric_to_its_measures_value(rt: ModuleType) -> None:
    from shipmill.product import Metric, Unit

    from . import test_metrics as tm

    assert {m: rt.METRIC_MEASURES[m] for m in DECIDED_METRICS} == {m: (n, "value") for m, n in DECIDED_METRICS.items()}
    assert all(Metric(m).unit is Unit.RATIO for m in DECIDED_METRICS)
    mx = importlib.import_module("shipmill.scripts.metrics")  # the module retro imports
    bob = (tm.approved("bob"),)
    full = tm.decided_data(
        mx,
        tm.decision(mx, bob, merge=tm.merge_commit("bob", "bob", message=f"Fix\n\n{tm.BOT_TRAILER}")),  # both
        tm.decision(mx, bob, merge=tm.merge_commit("alice", "alice")),  # neither
        tm.decision(mx, bob, merge=tm.merge_commit("alice", "alice")),  # neither
        tm.decision(mx, bob, merge=tm.merge_commit("bob", "bob")),  # credited, bob's own merge
    )
    w = tm.window(mx)
    found = json.loads(mx.render("o/r", 30, w, mx.measures(full, w), "json"))
    empty = json.loads(mx.render("o/r", 30, w, mx.measures(tm.data(mx), w), "json"))
    expected = {"decided_credited": 0.5, "decided_written_as_decider": 0.25}
    for metric, value in expected.items():
        assert rt.status(measure(metric, ">=", value, "ratio", "x"), found)[:2] == ("met", value), metric
        assert rt.status(measure(metric, ">", value, "ratio", "x"), found)[:2] == ("not met", value), metric
        assert rt.status(measure(metric, ">=", value, "ratio", "x"), empty)[:2] == ("no data", None), metric


def test_s109_10_setup_offers_both_decided_metrics_and_ship_watch_names_both_measures() -> None:
    def text(skill: str) -> str:
        return " ".join((SCRIPTS.parents[1] / skill / "SKILL.md").read_text(encoding="utf-8").split())

    offered = (
        text("shipmill-setup").split("offer a measure from the registry", 1)[1].split("Write only the measures", 1)[0]
    )
    listed = text("github-ship-watch").split("`scripts/metrics.py <owner/repo>", 1)[1].split("## Trends", 1)[0]
    for metric, name in DECIDED_METRICS.items():
        assert f"`{metric}`" in offered, metric
        assert name.lower() in listed.lower(), name
        assert f"**{name}**" in listed, name


def test_s066_9_a_missed_lead_time_goal_names_the_stage_that_grew_most(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # medians grow 2, 8, 1 h; p90s grow 15, 2, 9 h
    now = {"Issue to PR opened": (10.0, 20.0), "PR opened to merged": (12.0, 30.0), "Merged to release": (8.0, 10.0)}
    before = {"Issue to PR opened": (8.0, 5.0), "PR opened to merged": (4.0, 28.0), "Merged to release": (7.0, 1.0)}
    weeks = [staged_week(END, (30.0, 60.0), (20.0, 40.0), now), staged_week(START, (19.0, 34.0), (8.0, 29.0), before)]
    goals = [
        goal(1, "issue_to_release_median", "<", 1.0),
        goal(2, "issue_to_release_p90", "<", 1.0),
        goal(3, "lead_time_median", "<", 1.0),
        goal(4, "lead_time_p90", "<", 1.0),  # Issue to PR opened grew most, but isn't a lead-time stage
    ]
    rows = goal_rows(rt, tmp_path, goals, weeks)
    assert {k: r["grew_most"] for k, r in rows.items()} == {
        "G-1": {"measure": "PR opened to merged", "statistic": "median", "value": 12.0, "previous": 4.0, "change": 8.0},
        "G-2": {"measure": "Issue to PR opened", "statistic": "p90", "value": 20.0, "previous": 5.0, "change": 15.0},
        "G-3": {"measure": "PR opened to merged", "statistic": "median", "value": 12.0, "previous": 4.0, "change": 8.0},
        "G-4": {"measure": "Merged to release", "statistic": "p90", "value": 10.0, "previous": 1.0, "change": 9.0},
    }
    text = rt.goals_text({"direction": True, "goals": list(rows.values()), **EMPTY_GOALS_REST})
    assert "    grew most: PR opened to merged, median 4.0 h to 12.0 h" in text
    assert "    grew most: Issue to PR opened, p90 5.0 h to 20.0 h" in text


EMPTY_GOALS_REST: dict[str, Any] = {
    "quality_bar": {"issues": [], "pulls": [], "previous": {"issues": 0, "pulls": 0}},
    "off_direction": {
        "postponed": [],
        "wont_fix": [],
        "top_non_goal": None,
        "previous": {"postponed": 0, "wont_fix": 0, "top_non_goal": None},
    },
    "unlinked": [],
}


def test_s066_10_grew_most_skips_missing_stages_ties_to_the_earlier_and_is_null_when_none_compares(
    rt: ModuleType,
) -> None:
    def week(end: dt.datetime, stages: Mapping[str, tuple[float, float] | None]) -> dict[str, Any]:
        return staged_week(end, (30.0, 60.0), (20.0, 40.0), stages)

    tie = {"Issue to PR opened": (10.0, 1.0), "PR opened to merged": (5.0, 1.0), "Merged to release": (9.0, 1.0)}
    was = {"Issue to PR opened": (4.0, 1.0), "PR opened to merged": (4.0, 1.0), "Merged to release": (3.0, 1.0)}
    assert rt.grew_most("issue_to_release_median", week(END, tie), week(START, was))["measure"] == "Issue to PR opened"
    # Issue to PR opened grew most but has no data the week before; Merged to release none this week
    missing = {**was, "Issue to PR opened": None}
    found = rt.grew_most("issue_to_release_median", week(END, {**tie, "Merged to release": None}), week(START, missing))
    assert found == {
        "measure": "PR opened to merged",
        "statistic": "median",
        "value": 5.0,
        "previous": 4.0,
        "change": 1.0,
    }
    shrunk = rt.grew_most("lead_time_median", week(END, was), week(START, tie))  # every stage shrank: the least
    assert (shrunk["measure"], shrunk["change"]) == ("PR opened to merged", -1.0)
    assert rt.grew_most("issue_to_release_p90", week(END, tie), week(START, {})) is None
    assert rt.grew_most_text(None) == "grew most: no stage to compare"


def test_s066_10_grew_most_is_absent_unless_a_lead_time_goal_is_missed(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    now = {"Issue to PR opened": (10.0, 20.0), "PR opened to merged": (12.0, 30.0), "Merged to release": (8.0, 10.0)}
    weeks = [staged_week(END, (30.0, 60.0), None, now), staged_week(START, (200.0, 300.0), None, {})]
    goals = [
        goal(1, "issue_to_release_median", "<", 100.0),  # met
        goal(2, "lead_time_median", "<", 1.0),  # no data
        goal(3, "human_touch", "<=", 0.1, "ratio"),  # not met, not a lead-time metric
        goal(4, "pr_to_merge_median", "<", 1.0),  # not met, a stage, not a lead-time metric
        goal(5, "issue_to_release_p90", "<", 1.0),  # not met, no stage the week before
    ]
    rows = goal_rows(rt, tmp_path, goals, weeks)
    assert [r["status"] for r in rows.values()] == ["met", "no data", "not met", "not met", "not met"]
    assert [k for k, r in rows.items() if "grew_most" in r] == ["G-5"]
    assert rows["G-5"]["grew_most"] is None
    text = rt.goals_text({"direction": True, "goals": list(rows.values()), **EMPTY_GOALS_REST})
    assert text.count("    grew most: no stage to compare") == 1
    assert sum("grew most" in line for line in text) == 1


def test_s066_11_the_retro_and_setup_skills_name_the_grew_most_line_and_the_stage_metrics() -> None:
    from shipmill.product import Metric

    skill = (SCRIPTS.parent / "SKILL.md").read_text(encoding="utf-8")
    retro = " ".join(skill.split("## Weekly retro\n", 1)[1].split("\n## ", 1)[0].split())
    goals_row = retro.split("a section **Goals**: a row per goal (", 1)[1].split("), then the quality-bar row", 1)[0]
    assert "`grew most: <measure>, <statistic> <previous> to <value>`" in goals_row
    assert "`grew most: no stage to compare`" in goals_row
    setup = " ".join((SCRIPTS.parents[1] / "shipmill-setup" / "SKILL.md").read_text(encoding="utf-8").split())
    offered = setup.split("offer a measure from the registry", 1)[1].split("Write only the measures", 1)[0]
    stages = [m.value for m in Metric if m.value.startswith(("issue_to_agent_", "issue_to_pr", "pr_to_", "merge_to_"))]
    assert len(stages) == 12
    for metric in stages:
        assert f"`{metric}`" in offered, metric


# -- the report per zone of the decision policy (spec 030) ---------------------------------------

BOT = "shipmill-app"


def bot(body: str, when: str) -> dict[str, Any]:
    return comment(body, when, association="NONE", login=BOT, kind="Bot")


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


def thread_graphql(
    rt: ModuleType,
    issues: list[dict[str, Any]],
    pulls: list[dict[str, Any]],
    older: dict[int, list[dict[str, Any]]] | None = None,
) -> Callable[..., dict[str, Any]]:
    def run(query: str, variables: dict[str, Any]) -> dict[str, Any]:
        if query == rt.ISSUE_THREADS:
            return {"data": {"repository": {"issues": connection(issues)}}}
        if query == rt.PULL_THREADS:
            return {"data": {"repository": {"pullRequests": connection(pulls)}}}
        assert query == rt.PULL_COMMENTS, query
        page = {
            "pageInfo": {"hasPreviousPage": False, "startCursor": None},
            "nodes": (older or {})[variables["number"]],
        }
        return {"data": {"repository": {"pullRequest": {"comments": page}}}}

    return run


def policy_args(checkout: Path, **overrides: Any) -> argparse.Namespace:
    values = {"goals": False, "decisions": True, "bot": [f"{BOT}[bot]"], **overrides}
    return arguments(checkout, **values)


def test_s030_18_gather_counts_each_zones_markers_in_the_window(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    day1, day3, day9 = iso(END - dt.timedelta(days=1)), iso(END - dt.timedelta(days=3)), iso(END - dt.timedelta(days=9))
    issues = [
        thread(
            60,
            bot(decided("interpretation"), day3),
            bot(handled("interpretation"), day1),
            comment(handled("interpretation"), day1, association="NONE", login="outsider"),  # untrusted
            bot("See above.\n" + decided("interpretation"), day1),  # a quoted pair mid-comment is no marker (spec 160)
            bot(decided("interpretations"), day1),  # no zone id
        ),
    ]
    pulls = [
        thread(
            70,
            bot(asked("scope", "recommended"), day1),
            bot(asked("contract-change", "recommended"), day1),
            bot(questions.question("unzoned", to="amy"), day1),
            cursor="c1",
        ),
    ]
    older = {
        70: [
            bot(asked("scope", "other"), day3),
            bot(decided("triage-verdict"), day9),  # the week before
            bot(asked("contract-change", "recommended"), day9),
        ]
    }
    _, run = commands()
    src = sources(rt, run, graphql=thread_graphql(rt, issues, pulls, older))
    assert rt.gather(policy_args(tmp_path), src) == 0
    report = json.loads(capsys.readouterr().out)["decisions"]
    rows = {z["zone"]: z for z in report["zones"]}
    assert (report["veto_hours"], report["windows"]) == (24, 4)
    assert list(rows) == list(rt.decisions_module().ZONES)
    pick = ("level", "decided", "vetoes", "asks", "recommended", "asks_over_windows", "recommended_over_windows")
    assert [rows["interpretation"][k] for k in pick] == ["notify", 1, 1, 0, 0, 0, 0]
    assert [rows["scope"][k] for k in pick] == ["ask", 0, 0, 2, 1, 2, 1]
    assert [rows["contract-change"][k] for k in pick] == ["ask", 0, 0, 1, 1, 2, 2]
    assert [rows["triage-verdict"][k] for k in pick] == ["notify", 0, 0, 0, 0, 0, 0]
    assert rows["scope"]["floor"] == "ask" and rows["contract-change"]["floor"] is None
    assert report["unknown_zones"] == [{"kind": "issue", "number": 60, "zone": "interpretations"}]
    assert report["proposals"] == []
    src = sources(rt, run, graphql=thread_graphql(rt, issues, pulls, older))
    assert rt.gather(policy_args(tmp_path, json=False), src) == 0
    text = capsys.readouterr().out
    assert "Decisions (veto window 24 h; questions over 4 windows):" in text
    assert "  scope (ask): decided 0, vetoes 0, asks 2 (1 recommended); over the windows 2 asks (1 recommended)" in text
    assert "a marker on #60 names no zone id: interpretations" in text and "Proposals: none" in text


def test_s067_10_gather_counts_accepted_spec_in_its_own_row_not_in_scope(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    day1, day3 = iso(END - dt.timedelta(days=1)), iso(END - dt.timedelta(days=3))
    pulls = [
        thread(
            71,
            bot(asked("accepted-spec", "recommended"), day3),
            bot(decided("accepted-spec"), day1),
            bot(asked("scope", "other"), day1),
        ),
    ]
    _, run = commands()
    src = sources(rt, run, graphql=thread_graphql(rt, [], pulls))
    assert rt.gather(policy_args(tmp_path), src) == 0
    report = json.loads(capsys.readouterr().out)["decisions"]
    zones = [z["zone"] for z in report["zones"]]
    assert zones[zones.index("scope") + 1] == "accepted-spec"
    rows = {z["zone"]: z for z in report["zones"]}
    pick = ("level", "floor", "decided", "asks", "answered", "recommended")
    assert [rows["accepted-spec"][k] for k in pick] == ["ask", "notify", 1, 1, 1, 1]
    assert [rows["scope"][k] for k in pick] == ["ask", "ask", 0, 1, 1, 0]
    assert report["unknown_zones"] == []


def test_s030_18_gather_reads_the_levels_from_the_checkouts_config(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".github").mkdir()
    config = tmp_path / ".github" / "shipmill.toml"
    config.write_text('[decisions]\nveto_hours = 12\ncontract-change = "notify"\n', encoding="utf-8")
    day1 = iso(END - dt.timedelta(days=1))
    issues = [thread(61, bot(handled("contract-change"), day1), bot(handled("contract-change"), day1))]
    _, run = commands()
    src = sources(rt, run, graphql=thread_graphql(rt, issues, []))
    assert rt.gather(policy_args(tmp_path), src) == 0
    report = json.loads(capsys.readouterr().out)["decisions"]
    assert report["veto_hours"] == 12
    assert report["proposals"] == [
        {
            "zone": "contract-change",
            "from": "notify",
            "to": "ask",
            "title": "Decision policy: contract-change from notify to ask",
            "why": "2 vetoes this window, at least 2",
        }
    ]
    config.write_text('[decisions]\nscope = "notify"\n', encoding="utf-8")
    with pytest.raises(SystemExit) as stopped:
        rt.gather(policy_args(tmp_path), sources(rt, run))
    assert stopped.value.code == 2
    err = capsys.readouterr().err
    assert f"{tmp_path}: origin/HEAD:.github/shipmill.toml: [decisions] scope = 'notify' is below its floor ask" in err
    _, unset = commands(origin=done(code=1))
    with pytest.raises(SystemExit) as stopped:
        rt.gather(policy_args(tmp_path), sources(rt, unset))
    assert stopped.value.code == 2
    assert "fetch origin" in capsys.readouterr().err


def default_policy(rt: ModuleType, **levels: str) -> Any:
    zones = rt.decisions_module().ZONES
    found = {zone: default for zone, (default, _) in zones.items()}
    found.update({zone.replace("_", "-"): level for zone, level in levels.items()})
    return rt.Levels(found, {zone: floor for zone, (_, floor) in zones.items()}, 24)


def zone_counts(rt: ModuleType, **per_zone: list[tuple[int, int, int]]) -> list[dict[str, dict[str, int]]]:
    """per zone, per window back from this one: (vetoes, answered, recommended); asks as answered"""
    zones = rt.decisions_module().ZONES
    windows = [{z: dict.fromkeys(rt.COUNTS, 0) for z in zones} for _ in range(5)]
    for zone, weeks_back in per_zone.items():
        for week, (vetoes, answered, recommended) in zip(windows, weeks_back, strict=False):
            week[zone.replace("_", "-")].update(
                vetoes=vetoes, asks=answered, answered=answered, recommended=recommended
            )
    return windows


def proposed(
    rt: ModuleType,
    found: list[dict[str, dict[str, int]]],
    policy: Any = None,
    raise_at: int = 2,
    lower_after: int = 4,
    lower_rate: int = 90,
    lower_min: int = 10,
) -> list[dict[str, str]]:
    policy = policy or default_policy(rt)
    result: list[dict[str, str]] = rt.decision_proposals(policy, found, raise_at, lower_after, lower_rate, lower_min)
    return result


def test_s030_18_proposals_raise_at_vetoes_and_lower_on_the_rate(rt: ModuleType) -> None:
    def titles(found: list[dict[str, dict[str, int]]], **kw: Any) -> list[str]:
        return [p["title"] for p in proposed(rt, found, **kw)]

    # notify zones: raised at --raise-at vetoes this window; last week's vetoes don't count
    assert titles(zone_counts(rt, interpretation=[(2, 0, 0)])) == ["Decision policy: interpretation from notify to ask"]
    assert titles(zone_counts(rt, interpretation=[(1, 0, 0), (3, 0, 0)])) == []
    assert titles(zone_counts(rt, interpretation=[(1, 0, 0)]), raise_at=1) == [
        "Decision policy: interpretation from notify to ask"
    ]
    # ask zones: lowered on the rate over the windows (spec 058)
    ten = [(0, 4, 4), (0, 3, 2), (0, 0, 0), (0, 3, 3)]
    assert titles(zone_counts(rt, contract_change=ten)) == ["Decision policy: contract-change from ask to notify"]
    too_old = [(0, 0, 0), (0, 4, 4), (0, 0, 0), (0, 0, 0), (0, 9, 9)]
    assert titles(zone_counts(rt, contract_change=too_old)) == []  # the fifth window is past --lower-after
    assert titles(zone_counts(rt, contract_change=ten), lower_after=3) == []  # 7 in the last 3 windows
    # a zone at act or never is never proposed
    assert titles(zone_counts(rt, implementation=[(5, 9, 9)] * 4, direction=[(5, 9, 9)] * 4)) == []


def test_s058_1_ask_to_notify_at_the_rate_over_the_minimum_sample(rt: ModuleType) -> None:
    nine_of_ten = [(0, 5, 5), (0, 5, 4)]
    assert proposed(rt, zone_counts(rt, contract_change=nine_of_ten)) == [
        {
            "zone": "contract-change",
            "from": "ask",
            "to": "notify",
            "title": "Decision policy: contract-change from ask to notify",
            "why": "9 of 10 answered questions (90%) over 4 windows took the recommended option,"
            " at least 90% of at least 10",
        }
    ]
    assert proposed(rt, zone_counts(rt, contract_change=[(0, 10, 9), (0, 10, 8)])) == []  # 17 of 20, 85%
    assert proposed(rt, zone_counts(rt, contract_change=[(0, 5, 5), (0, 4, 4)])) == []  # 9 of 9, below 10
    # the thresholds are the flags'
    assert proposed(rt, zone_counts(rt, contract_change=[(0, 10, 9), (0, 10, 8)]), lower_rate=85) != []
    assert proposed(rt, zone_counts(rt, contract_change=[(0, 5, 5), (0, 4, 4)]), lower_min=9) != []


def test_s058_3_never_below_a_floor_and_never_notify_to_act(rt: ModuleType) -> None:
    every = [(0, 20, 20)] * 4
    # scope, rule-departure, unknown sit at their floor ask at any rate; security's floor is notify
    assert proposed(rt, zone_counts(rt, scope=every, rule_departure=every, unknown=every)) == []
    assert proposed(rt, zone_counts(rt, scope=every), lower_rate=1, lower_min=1) == []
    assert [p["title"] for p in proposed(rt, zone_counts(rt, security=every))] == [
        "Decision policy: security from ask to notify"
    ]
    # a zone at notify, every question recommended, is never proposed act
    assert (
        proposed(rt, zone_counts(rt, interpretation=every, security=every), default_policy(rt, security="notify")) == []
    )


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
    """A thread whose comments are a list or GraphQL's connection, each person's typed reply read
    as a session reads it (threads.typed, spec 160 section 3) in the App's readings comment: the
    retro counts a person's answer by its reading alone"""
    found = node["comments"]
    listed = isinstance(found, list)
    node = threads.read_typed({**node, "comments": {"nodes": found} if listed else found}, f"{BOT}[bot]")
    return {**node, "comments": node["comments"]["nodes"]} if listed else node


def took(reply: dict[str, Any], option: int = 1) -> dict[str, Any]:
    """reply as a session reads it taking option: its reading, not its text, is what counts"""
    return {**reply, threads.READ: {"question": CommentRef(1), "option": option}}


def after(n: float) -> str:
    return iso(END - dt.timedelta(days=3) + dt.timedelta(hours=n))


ASKED = after(0)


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
    rt: ModuleType, replies: list[dict[str, Any]], recommended: int
) -> None:
    threads = [read({"kind": "issue", "number": 7, "comments": [bot(question(), ASKED), *replies]})]
    bots, maintainers = frozenset({f"{BOT}[bot]"}), frozenset({"amy"})
    counts = rt.decision_counts(threads, rt.weeks(END, 7, 1), ["contract-change"], bots, maintainers).counts
    assert counts[0]["contract-change"]["asks"] >= 1
    assert counts[0]["contract-change"]["recommended"] == recommended
    # a typed reply no reading covers answers nothing (spec 160 section 3)
    unread = [{"kind": "issue", "number": 7, "comments": [bot(question(), ASKED), comment("1", after(1))]}]
    counts = rt.decision_counts(unread, rt.weeks(END, 7, 1), ["contract-change"], bots, maintainers).counts
    assert counts[0]["contract-change"]["recommended"] == 0


@pytest.mark.parametrize(
    ("answer", "takes"),
    [
        ("1. Derive it in `retro.py`", True),  # the option as listed, number and text (#1150)
        ("1) Derive it in retro.py", True),
        ("1: Derive it in retro.py", True),
        ("Option 1: Derive it in retro.py", True),
        ("Option 1. Derive it in retro.py.", True),
        ("**1. Derive it in `retro.py`**", True),  # bold
        ("**1.** Derive it in retro.py", True),
        ("1. Derive it in `retro.py` (recommended)", True),  # with its mark repeated
        ("2. Derive it in retro.py", False),  # a number and a text naming different options
        ("1. Keep the zone line", False),
        ("2. Keep the zone line", False),  # another option, as listed
        ("1. Derive it in retro.py but rename the count", False),  # extra words after the option
        ("1. Derive it in retro.py, only the asks", False),  # narrows it
        ("1. Derive it", False),  # a prefix of its text
        ("1. Derive it in retro.py (recommended): every answer counts", False),  # past the mark
        ("1.Derive it in retro.py", False),  # no space after the number's stop
        ("1", True),  # the number alone and the text alone stay as they were
        ("Option 1", True),
        ("Derive it in retro.py", True),
        ("Derive it", False),
    ],
)
def test_s055_19_the_option_as_listed_number_and_text_takes_it(rt: ModuleType, answer: str, takes: bool) -> None:
    assert rt.takes_recommended(OPTIONS, answer) is takes


@pytest.mark.parametrize(
    ("answer", "read"),
    [
        ("1", ("1", False, None, None)),  # a header and one line, as before
        ("Answered in the session: 1", ("1", False, None, None)),
        ("Answered in the session:\n\n1", ("1", False, None, None)),
        ("", ("", False, None, None)),
        ("1\n\nNote: approved in chat\n\nwhatever follows", ("1", False, None, None)),
        ("1\n\nBasis: round", ("1", False, "round", None)),
        ("1\n\nBasis: standing\n\nNote: x", ("1", False, "standing", None)),
        ("own: only h2", ("only h2", True, None, None)),
        ("Answered in the session: own: only h2\n\nBasis: item", ("only h2", True, "item", None)),
        ("1\n\nmore words", ("1", False, None, "format")),
        ("1\n\n<!-- shipmill:zone scope -->\n\nNote: x", ("1", False, None, "format")),
        ("1\n\nBasis: sometimes", ("1", False, None, "format")),
        ("own:", ("", True, None, "format")),
        ("1 Note: inline", ("1 Note: inline", False, None, None)),  # Note: inside the answer line
    ],
)
def test_d93_parse_relay_reads_the_relay_grammar(rt: ModuleType, answer: str, read: tuple[Any, ...]) -> None:
    found = rt.parse_relay(relay(answer))
    assert (found.answer, found.own, found.basis, found.refused) == read


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        ("1. Take every recommendation: extra words", "format"),  # names no option of the question
        ("1. Take every recommendation and more", "format"),
        ("1. --", "format"),  # no words past the punctuation
        ("1. Derive it in retro.py: and more", None),  # punctuation stripped: as `... and more` (#1261)
        ("1. Derive it in retro.py and more", None),
        ("1. Derive it in retro.py, only the asks", None),
        ("1. Derive it in `retro.py`", None),
        ("2. Derive it in retro.py", None),  # another option's name: read as listed (S-055-19)
        ("1. Keep the zone line", None),
        ("1. Derive it", None),
        ("1. Derive it in retro.py but rename the count", None),
        ("1", None),
        ("Hold it", None),  # no number: not this check's
        ("own: 1. Something else", None),
    ],
)
def test_d93_relay_refusal_reads_a_number_and_words_against_the_options(
    rt: ModuleType, answer: str, why: str | None
) -> None:
    assert rt.relay_refusal(OPTIONS, rt.parse_relay(relay(answer))) == why


def test_d93_punctuation_after_an_options_name_gives_the_reason_words_give(rt: ModuleType) -> None:
    """#1261: `1. Take every recommendation: more` reads as `1. Take every recommendation and
    more` does, a narrowing the gate holds as not taking the option, not a relay out of format"""
    options = "\n\n1. Take every recommendation (recommended): items 1-7\n2. Hold it: nothing lands"
    for answer in ("1. Take every recommendation: more", "1. Take every recommendation and more"):
        assert rt.relay_refusal(options, rt.parse_relay(relay(answer))) is None
        assert rt.takes_recommended(options, answer) is False


@pytest.mark.parametrize(("answer", "reply", "recommended"), [("other", "1", 0), ("recommended", "2", 1)])
def test_s030_18_an_explicit_answer_on_the_zone_line_wins_over_the_thread(
    rt: ModuleType, answer: str, reply: str, recommended: int
) -> None:
    threads = [{"kind": "issue", "number": 7, "comments": [bot(stated(answer), ASKED), comment(reply, after(1))]}]
    counts = rt.decision_counts(
        threads, rt.weeks(END, 7, 1), ["contract-change"], frozenset({f"{BOT}[bot]"}), frozenset({"amy"})
    ).counts
    assert counts[0]["contract-change"]["recommended"] == recommended
    assert counts[0]["contract-change"]["answered"] == 1


def test_s030_18_gather_reads_a_relay_only_for_the_role_flags_maintainer(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    issues = [thread(62, bot(question(), ASKED), bot(relayed(option=1), after(1)))]
    _, run = commands()
    for role, recommended in ((["maintainer=amy,@o/team", "qa=bob"], 1), ([], 0)):
        src = sources(rt, run, graphql=thread_graphql(rt, issues, []))
        assert rt.gather(policy_args(tmp_path, role=role), src) == 0
        rows = {z["zone"]: z for z in json.loads(capsys.readouterr().out)["decisions"]["zones"]}
        assert (rows["contract-change"]["asks"], rows["contract-change"]["recommended"]) == (1, recommended)
    with pytest.raises(SystemExit) as stopped:
        rt.gather(policy_args(tmp_path, role=["qa=bob"]), sources(rt, run))
    assert stopped.value.code == 2
    assert "--role flags must include maintainer" in capsys.readouterr().err


def test_s030_18_the_relay_and_agent_marker_patterns_are_triage_states(rt: ModuleType) -> None:
    path = SCRIPTS.parent.parent / "github-issue-triage" / "scripts" / "triage_state.py"
    spec = importlib.util.spec_from_file_location("triage_state_for_retro", path)
    assert spec is not None and spec.loader is not None
    triage = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = triage
    spec.loader.exec_module(triage)
    # spec 160 section 2: both read a relay through question_family.relay, its marker alone
    assert rt.question_family.relay is triage.question_family.relay
    assert rt.AGENT_MARKER.pattern == triage.AGENT_MARKER.pattern


# -- the rate, the questions with no zone line, and what became of a decided item (spec 058) ------

UNZONED = question(zone=None)


def days_ago(n: float) -> str:
    return iso(END - dt.timedelta(days=n))


def asked_thread(number: int, *replies: dict[str, Any], body: str | None = None) -> dict[str, Any]:
    return read({"kind": "issue", "number": number, "comments": [bot(body or question(), ASKED), *replies]})


def gathered(
    rt: ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    issues: list[dict[str, Any]],
    pulls: list[dict[str, Any]],
    **overrides: Any,
) -> dict[str, Any]:
    _, run = commands()
    src = sources(rt, run, graphql=thread_graphql(rt, issues, pulls))
    assert rt.gather(policy_args(tmp_path, **overrides), src) == 0
    found: dict[str, Any] = json.loads(capsys.readouterr().out)["decisions"]
    return found


def zone_rows(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {z["zone"]: z for z in report["zones"]}


def test_s058_2_an_unanswered_question_is_left_out_and_an_unreadable_one_is_answered(rt: ModuleType) -> None:
    bots, maintainers = frozenset({f"{BOT}[bot]"}), frozenset({"amy"})
    threads = [
        asked_thread(1),  # no answer yet
        asked_thread(2, comment("sounds good, do whatever", after(1))),  # can't be read as an option
        asked_thread(3, comment("2", after(1))),  # departs from the recommended option
        asked_thread(4, comment("2", after(1)), body=stated("recommended")),  # the zone line wins
        asked_thread(5, comment("1", after(1)), body=stated("other")),
        asked_thread(6, body=stated("recommended")),  # answered with no reply in the thread
    ]
    row = rt.decision_counts(threads, rt.weeks(END, 7, 1), ["contract-change"], bots, maintainers).counts[0]
    assert (row["contract-change"]["asks"], row["contract-change"]["answered"]) == (6, 5)
    assert row["contract-change"]["recommended"] == 2
    # an open question doesn't block a proposal: 9 of 10 answered recommended, 3 more unanswered
    threads = [asked_thread(n, comment("1", after(1))) for n in range(9)]
    threads += [asked_thread(9, comment("2", after(1)))] + [asked_thread(n) for n in range(10, 13)]
    counts = rt.decision_counts(threads, rt.weeks(END, 7, 4), ["contract-change"], bots, maintainers).counts
    full = [{**{z: dict.fromkeys(rt.COUNTS, 0) for z in rt.decisions_module().ZONES}, **week} for week in counts]
    assert [p["title"] for p in proposed(rt, full)] == ["Decision policy: contract-change from ask to notify"]


def test_s058_4_the_new_flags_default_and_refuse_values_out_of_range(rt: ModuleType) -> None:
    args = rt.parse(["gather", "o/r", "--decisions"])
    assert (args.lower_rate, args.lower_min, args.revert_days) == (90, 10, 14)
    assert (
        rt.parse(["gather", "o/r", "--lower-rate", "100", "--lower-min", "1", "--revert-days", "1"]).lower_rate == 100
    )
    for flags in (["--lower-rate", "0"], ["--lower-rate", "101"], ["--lower-min", "0"], ["--revert-days", "0"]):
        with pytest.raises(SystemExit) as stopped:
            rt.parse(["gather", "o/r", "--decisions", *flags])
        assert stopped.value.code == 2, flags


def test_s058_5_each_zone_reports_its_answered_questions_and_rate(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    issues = [
        thread(70, bot(question(), days_ago(3)), comment("1", days_ago(2))),
        thread(71, bot(question(), days_ago(10)), comment("1", days_ago(9))),  # an earlier window
        thread(72, bot(question(), days_ago(3)), comment("2", days_ago(2))),
        thread(73, bot(question(), days_ago(3))),  # unanswered
    ]
    rows = zone_rows(gathered(rt, tmp_path, capsys, [read(i) for i in issues], []))
    change = rows["contract-change"]
    assert (change["asks_over_windows"], change["answered_over_windows"], change["recommended_over_windows"]) == (
        4,
        3,
        2,
    )
    assert change["rate_over_windows"] == 66  # 2 of 3, rounded down
    assert (rows["security"]["answered_over_windows"], rows["security"]["rate_over_windows"]) == (0, None)


def test_s058_6_questions_with_no_zone_line_are_counted_apart_and_in_all(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    issues = [
        thread(12, bot(UNZONED, days_ago(3)), comment("1", days_ago(2))),
        thread(13, bot(UNZONED, days_ago(10)), comment("2", days_ago(9))),  # an earlier window: no item
        thread(40, comment(UNZONED, days_ago(3), association="NONE", login="outsider"), comment("1", days_ago(2))),
        thread(50, bot(question(), days_ago(3)), comment("1", days_ago(2))),
    ]
    pulls = [thread(34, bot(UNZONED, days_ago(1)))]  # unanswered
    issues = [read(i) for i in issues]
    report = gathered(rt, tmp_path, capsys, issues, pulls)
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
    _, run = commands()
    src = sources(rt, run, graphql=thread_graphql(rt, issues, pulls))
    assert rt.gather(policy_args(tmp_path, json=False), src) == 0
    text = capsys.readouterr().out
    assert "  no zone line: asks 2 (1 answered, 1 recommended): #12, #34" in text
    assert "  every question over the windows: asks 4 (3 answered, 2 recommended), rate 66%" in text


def test_s058_7_a_decided_issue_reopened_within_the_days_is_reverted_unless_vetoed(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    issues = [
        thread(80, bot(decided("interpretation"), days_ago(20)), reopened=(days_ago(15),)),  # 5 days after
        thread(81, bot(decided("interpretation"), days_ago(20)), reopened=(days_ago(2),)),  # 18 days after: held
        thread(  # vetoed, though reopened in time
            82,
            bot(decided("interpretation"), days_ago(20)),
            bot(handled("interpretation"), days_ago(19)),
            reopened=(days_ago(18),),
        ),
        thread(  # a veto-handled marker for another zone, or an untrusted one, isn't a veto
            83,
            bot(decided("interpretation"), days_ago(20)),
            bot(handled("triage-verdict"), days_ago(19)),
            comment(handled("interpretation"), days_ago(19), association="NONE", login="outsider"),
            reopened=(days_ago(17),),
        ),
        thread(84, bot(decided("interpretation"), days_ago(20)), reopened=(days_ago(21),)),  # before it: held
        thread(85, comment(decided("interpretation"), days_ago(20), association="NONE", login="outsider")),
    ]
    row = zone_rows(gathered(rt, tmp_path, capsys, issues, []))["interpretation"]
    outcome = [row[f"{k}_over_windows"] for k in ("decided", "vetoed", "reverted", "held")]
    assert outcome == [5, 1, 2, 2]


def test_s058_8_a_merged_pull_request_reverted_by_another_merged_one(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def done_pull(number: int, title: str, when: float = 21) -> dict[str, Any]:
        return thread(number, bot(decided("interpretation"), days_ago(when)), title=title, merged_at=days_ago(when + 1))

    pulls = [
        done_pull(90, "Add x"),
        thread(91, body="Reverts o/r#90\n\nWhy: broke CI", merged_at=days_ago(15)),  # the Revert button's line
        done_pull(92, "Add y"),
        thread(93, title='Revert "Add y"', merged_at=days_ago(16)),  # the Revert button's title
        done_pull(94, "Add z"),
        thread(95, body="Reverts #94", merged_at=days_ago(18)),
        done_pull(96, "Add w"),  # held: its reverts are open or closed unmerged
        thread(97, body="Reverts #96"),
        thread(98, title='Revert "Add w"'),
        done_pull(99, "Add v"),  # held: the revert names another repo's #99
        thread(100, body="Reverts other/repo#99", merged_at=days_ago(15)),
        done_pull(101, "Add u", when=25),  # held: reverted 20 days after its marker
        thread(102, body="Reverts #101", merged_at=days_ago(5)),
        thread(103, bot(decided("interpretation"), days_ago(21)), title="Add t"),  # held: never merged
        thread(104, title='Revert "Add t"', merged_at=days_ago(15)),
    ]
    row = zone_rows(gathered(rt, tmp_path, capsys, [], pulls))["interpretation"]
    outcome = [row[f"{k}_over_windows"] for k in ("decided", "vetoed", "reverted", "held")]
    assert outcome == [7, 0, 3, 4]


def test_s058_9_a_decided_marker_is_held_once_the_days_pass_and_counted_nowhere_before(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    issues = [
        thread(110, bot(decided("interpretation"), days_ago(14))),  # 14 days old: held
        thread(111, bot(decided("interpretation"), days_ago(3))),  # younger: in none of the three
        thread(112, bot(decided("interpretation"), days_ago(30))),  # before the windows: not counted
    ]
    report = gathered(rt, tmp_path, capsys, issues, [])
    row = zone_rows(report)["interpretation"]
    assert [row[f"{k}_over_windows"] for k in ("decided", "vetoed", "reverted", "held")] == [2, 0, 0, 1]
    for z in report["zones"]:
        assert {"decided_over_windows", "vetoed_over_windows", "reverted_over_windows", "held_over_windows"} <= set(z)
    report = gathered(rt, tmp_path, capsys, issues, [], revert_days=2)
    assert zone_rows(report)["interpretation"]["held_over_windows"] == 2
    _, run = commands()
    src = sources(rt, run, graphql=thread_graphql(rt, issues, []))
    assert rt.gather(policy_args(tmp_path, json=False), src) == 0
    assert "decided 2 over the windows: 0 vetoed, 0 reverted, 1 held" in capsys.readouterr().out


def test_s058_10_reverted_items_propose_nothing_and_raise_at_reads_vetoes_alone(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    issues = [thread(n, bot(decided("interpretation"), days_ago(5)), reopened=(days_ago(4),)) for n in range(120, 125)]
    report = gathered(rt, tmp_path, capsys, issues, [], raise_at=1)
    row = zone_rows(report)["interpretation"]
    assert (row["level"], row["vetoes"], row["reverted_over_windows"]) == ("notify", 0, 5)
    assert report["proposals"] == []
    issues.append(thread(125, bot(handled("interpretation"), days_ago(1))))
    report = gathered(rt, tmp_path, capsys, issues, [], raise_at=1)
    assert [(p["title"], p["why"]) for p in report["proposals"]] == [
        ("Decision policy: interpretation from notify to ask", "1 vetoes this window, at least 1")
    ]


def test_s058_11_the_weekly_retro_and_the_usage_name_the_rate_and_the_outcomes(rt: ModuleType) -> None:
    skill = (SCRIPTS.parent / "SKILL.md").read_text(encoding="utf-8")
    retro = " ".join(skill.split("\n## Weekly retro\n", 1)[1].split("\n## ", 1)[0].split())
    for flag in ("`--lower-rate` (90)", "`--lower-min` (10)", "`--revert-days` (14)"):
        assert flag in retro, flag
    decisions = retro.split("a section **Decisions**", 1)[1]
    for named in ("rate_over_windows", "vetoed", "reverted", "held", "marker names no zone"):
        assert named in decisions, named
    package = importlib.import_module("shipmill.scripts.retro")  # the usage is the package module's docstring
    assert package.__doc__ is not None
    usage = " ".join(package.__doc__.split())
    for named in ("--lower-rate (90", "--lower-min (10)", "--revert-days", "rate", "`unzoned`", "reverted", "held"):
        assert named in usage, named
    assert "MIN_ASKS" not in Path(inspect.getfile(package)).read_text(encoding="utf-8")


# -- findings (spec 077) ----------------------------------------------------------------------

REPO = "o/r"
APP = "shipmill-app"
SHA_B = "b" * 40
SHA_C = "c" * 40
MARKED = "\n\n<!-- shipmill:agent -->"


def rest(body: str, association: str = "COLLABORATOR", login: str = "amy", kind: str = "User", **extra: Any) -> Any:
    return {"body": body, "author_association": association, "user": {"login": login, "type": kind}, **extra}


def app(body: str, **extra: Any) -> Any:
    return rest(body + MARKED, "NONE", APP + "[bot]", "Bot", **extra)


def node(body: str, association: str = "COLLABORATOR", login: str = "amy", kind: str = "User", **extra: Any) -> Any:
    """A GraphQL review or comment; GraphQL spells an App's login without "[bot]" """
    return {"body": body, "authorAssociation": association, "author": {"__typename": kind, "login": login}, **extra}


def app_node(body: str, **extra: Any) -> Any:
    return node(body + MARKED, "NONE", APP, "Bot", **extra)


def said(body: str, when: str, **who: Any) -> Any:
    """A conversation comment"""
    return node(body, **who, createdAt=when)


def review(body: str, when: str, state: str = "CHANGES_REQUESTED", head: str = SHA, **who: Any) -> Any:
    return node(body, **who, state=state, commit={"oid": head}, submittedAt=when)


def app_review(body: str, when: str, head: str = SHA) -> Any:
    return app_node(body, state="COMMENTED", commit={"oid": head}, submittedAt=when)


COMMENT_IDS = iter(range(2_500_000_000, 3_000_000_000))  # past 2**31, as GitHub's are


def line_comment(
    body: str, when: str, path: str, line: int, head: str = SHA, state: str = "SUBMITTED", **who: Any
) -> Any:
    extra: dict[str, Any] = {
        "fullDatabaseId": str(next(COMMENT_IDS)),
        "state": state,
        "path": path,
        "originalLine": line,
        "line": None,
        "originalCommit": {"oid": head},
        "createdAt": when,
    }
    return node(body, **who, **extra)


def closed_pull(number: int, closed: str, merged: bool = False, head: str = SHA) -> Any:
    return {
        "number": number,
        "title": f"PR {number}",
        "url": f"https://github.com/{REPO}/pull/{number}",
        "mergedAt": closed if merged else None,
        "closedAt": closed,
        "headRefOid": head,
    }


def page(nodes: list[Any], size: int, cursor: Any = None) -> dict[str, Any]:
    """A connection's page after cursor, the index of the next node as a string"""
    start = int(cursor or 0)
    chunk = nodes[start : start + size]
    return {
        "pageInfo": {"hasNextPage": start + size < len(nodes), "endCursor": str(start + len(chunk))},
        "nodes": chunk,
    }


class Forge:
    """A scripted GitHub: the closed pull requests, each one's reviews, review threads, and
    conversation over GraphQL, paged as GitHub pages them, and the repo's rule-proposal issues
    over REST; it records every read and rejects a page past limit for its resource limits"""

    def __init__(
        self,
        pulls: list[Any],
        reviews: Mapping[int, list[Any]],
        threads: Mapping[int, list[list[Any]]],
        talk: Mapping[int, list[Any]],
        issues: list[Any],
        limit: int,
    ) -> None:
        self.pulls, self.reviews, self.threads, self.talk, self.issues = pulls, reviews, threads, talk, issues
        self.limit = limit
        self.calls: list[list[str]] = []
        self.queries: list[tuple[str, dict[str, Any]]] = []

    def read(self, cmd: list[str]) -> Any:
        self.calls.append(cmd)
        if cmd[:2] == ["pr", "list"]:
            return self.pulls
        assert cmd == ["api", "--paginate", f"repos/{REPO}/issues?labels=rule-proposal&state=all&per_page=100"] + [
            "--jq",
            ".[]",
        ], cmd
        return self.issues

    def thread_page(self, number: int, size: int, cursor: Any = None) -> dict[str, Any]:
        threads = self.threads.get(number, [])
        start = int(cursor or 0)
        edges = [
            {"cursor": str(i + 1), "node": {"id": f"T{number}-{i}", "comments": page(threads[i], size)}}
            for i in range(start, min(start + size, len(threads)))
        ]
        found = page(threads, size, cursor)
        return {"pageInfo": found["pageInfo"], "edges": edges}

    def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        self.queries.append((query, variables))
        assert (variables["owner"], variables["name"]) == tuple(REPO.split("/"))
        size, cursor = variables["size"], variables.get("cursor")
        if size > self.limit:
            return {"errors": [{"type": "RESOURCE_LIMITS_EXCEEDED", "message": "too costly"}]}
        if "fragment items" in query:
            repository: dict[str, Any] = {}
            for alias, n in variables.items():
                if alias.startswith("p") and alias[1:].isdigit():
                    repository[alias] = {
                        "reviews": page(self.reviews.get(n, []), size),
                        "reviewThreads": self.thread_page(n, size),
                        "comments": page(self.talk.get(n, []), size),
                    }
            return {"data": {"repository": repository}}
        number = int(variables["number"])
        if "reviewThreads(first: 1," in query:
            at = int(variables.get("thread", 0))
            thread = {"id": f"T{number}-{at}", "comments": page(self.threads[number][at], size, cursor)}
            pull: dict[str, Any] = {"reviewThreads": {"nodes": [thread]}}
        elif "reviewThreads(first: $size, after: $cursor)" in query:
            pull = {"reviewThreads": self.thread_page(number, size, cursor)}
        elif "reviews(first: $size, after: $cursor)" in query:
            pull = {"reviews": page(self.reviews[number], size, cursor)}
        else:
            assert "comments(first: $size, after: $cursor)" in query, query
            pull = {"comments": page(self.talk[number], size, cursor)}
        return {"data": {"repository": {"pullRequest": pull}}}


def forge(
    pulls: list[Any],
    reviews: Mapping[int, list[Any]] | None = None,
    comments: Mapping[int, list[Any]] | None = None,
    talk: Mapping[int, list[Any]] | None = None,
    issues: list[Any] | None = None,
    threads: Mapping[int, list[list[Any]]] | None = None,
    limit: int = 1000,
) -> Forge:
    """A Forge where each of comments is a review thread of its own, after threads' threads"""
    grouped = {n: list(found) for n, found in (threads or {}).items()}
    for n, flat in (comments or {}).items():
        grouped.setdefault(n, []).extend([c] for c in flat)
    return Forge(pulls, reviews or {}, grouped, talk or {}, issues or [], limit)


def run_findings(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], github: Forge, *flags: str
) -> tuple[dict[str, Any], str]:
    """findings' --json report and its text, over the same forge"""
    args = rt.parse(["findings", REPO, "--bot", APP, *flags])
    assert rt.findings(args, github.read, END, github.graphql) == 0
    text = capsys.readouterr().out
    args = rt.parse(["findings", REPO, "--bot", APP, "--json", *flags])
    assert rt.findings(args, github.read, END, github.graphql) == 0
    report: dict[str, Any] = json.loads(capsys.readouterr().out)
    return report, text


def listed_items(report: dict[str, Any]) -> dict[int, list[dict[str, Any]]]:
    return {p["number"]: p["items"] for p in report["findings"]}


def test_s077_1_records_reviews_and_inline_comments_of_the_window_are_listed(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    record = reviews.body("refuse", (1, 0, 0), report="Breaks I-2, D-16.")
    github = forge(
        [closed_pull(57, day(2), merged=True, head=SHA_C), closed_pull(40, day(30), merged=True)],
        reviews={
            57: [
                app_review(record, day(3)),
                review("Use start:dev, see N-3 and Q-1, not XQ-12.", day(2.6), head=SHA_B),
            ],
            40: [review("Outside the window", day(31))],
        },
        comments={
            57: [line_comment("The dev script is start:dev (I-4, I-4).", day(2.5), "apps/api/package.json", 12, SHA_B)]
        },
    )
    report, text = run_findings(rt, capsys, github)
    calls = github.calls
    assert [p["number"] for p in report["findings"]] == [57]
    found = listed_items(report)[57]
    assert [(i["id"], i["kind"], i["author"], i["head"], i["path"], i["line"], i["cites"]) for i in found] == [
        ("F-1", "record", APP + "[bot]", SHA, None, None, ["I-2", "D-16"]),
        ("F-2", "review", "amy", SHA_B, None, None, ["N-3", "Q-1"]),
        ("F-3", "comment", "amy", SHA_B, "apps/api/package.json", 12, ["I-4"]),
    ]
    assert found[0]["text"] == "Breaks I-2, D-16."
    assert f"F-3 comment by amy at {SHA_B} apps/api/package.json:12; cites I-4" in text
    assert "#57 PR 57 (merged" in text and "#40" not in text and "Outside the window" not in text
    assert calls[0][calls[0].index("--search") + 1] == f"closed:>={END - dt.timedelta(days=28):%Y-%m-%d}"


def test_s077_1_a_review_on_a_commit_github_no_longer_holds_is_listed_without_a_head(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    # GraphQL gives commit null for a commit force-pushed away and collected (kubernetes#37549)
    gone_review = {**review("Split this up.", day(2.6)), "commit": None}
    outsider = {**review("Looks odd", day(2.7), state="COMMENTED", association="NONE", login="zed"), "commit": None}
    gone_comment = {**line_comment("Rename it.", day(2.5), "a.py", 3), "originalCommit": None}
    github = forge([closed_pull(57, day(2))], reviews={57: [outsider, gone_review]}, comments={57: [gone_comment]})
    report, text = run_findings(rt, capsys, github)
    found = listed_items(report)[57]
    assert [(i["kind"], i["head"]) for i in found] == [("review", None), ("comment", None)]
    assert "F-1 review by amy at a commit GitHub no longer holds" in text


def test_s077_2_an_unmerged_pull_lists_its_newest_trusted_comment_at_the_close_as_a_refusal(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    conversation = [
        said("First thoughts", day(3)),
        app_node("Refused: it breaks D-16.", createdAt=day(1.5)),
        said("Outsider's last word", day(1.2), association="NONE", login="zed"),
        said("After the close", day(0.5)),
    ]
    github = forge(
        [closed_pull(60, day(1), head=SHA_B), closed_pull(61, day(1), merged=True), closed_pull(62, day(2))],
        talk={
            60: conversation,
            61: [said("Merged, thanks", day(1.5), association="OWNER")],
            62: [said("No.", day(2), association="MEMBER", login="bo")],
        },
    )
    report, text = run_findings(rt, capsys, github)
    assert [p["number"] for p in report["findings"]] == [60, 62]
    assert [(i["id"], i["kind"], i["author"], i["head"], i["text"], i["cites"]) for i in listed_items(report)[60]] == [
        ("F-1", "refusal", APP + "[bot]", SHA_B, "Refused: it breaks D-16.", ["D-16"])
    ]
    assert [(i["kind"], i["author"]) for i in listed_items(report)[62]] == [("refusal", "bo")]
    assert "#61" not in text and "Merged, thanks" not in text
    assert "#60 PR 60 (closed without a merge" in text


def test_s077_3_outsiders_and_marked_text_are_left_out_and_long_text_is_cut(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    github = forge(
        [closed_pull(70, day(1), merged=True), closed_pull(71, day(2)), closed_pull(72, day(3), merged=True)],
        reviews={
            70: [
                review("OUTSIDER-REVIEW", day(1.5), association="CONTRIBUTOR", login="zed"),
                review("AGENT-REVIEW" + MARKED, day(1.4)),
                review("APP-WITHOUT-RECORD", day(1.3), association="NONE", login=APP, kind="Bot"),
                review("Looks good", day(1.2), state="APPROVED"),
                review("PENDING-REVIEW", day(1.1), state="PENDING"),
            ],
            72: [review("x" * 700, day(3.5))],
        },
        comments={
            70: [
                line_comment("OUTSIDER-COMMENT", day(1.5), "a.py", 1, association="NONE", login="zed"),
                line_comment("AGENT-COMMENT" + MARKED, day(1.4), "a.py", 2),
                line_comment("PENDING-COMMENT", day(1.3), "a.py", 3, state="PENDING"),
            ]
        },
        talk={71: [said("OUTSIDER-CLOSE", day(2.5), association="FIRST_TIME_CONTRIBUTOR", login="zed")]},
    )
    report, text = run_findings(rt, capsys, github)
    dumped = json.dumps(report)
    for left_out in ("OUTSIDER", "AGENT-", "APP-WITHOUT-RECORD", "zed", "Looks good", "PENDING-"):
        assert left_out not in dumped and left_out not in text, left_out
    assert [p["number"] for p in report["findings"]] == [72]
    assert "#70" not in text and "#71" not in text
    assert listed_items(report)[72][0]["text"] == "x" * 600 + "…"
    assert "x" * 600 + "…" in text and "x" * 601 not in text


def proposal(number: int, state: str, reason: str | None, body: str, **who: Any) -> Any:
    url = f"https://github.com/{REPO}/issues/{number}"
    return rest(
        body, **who, number=number, title=f"Rule: rule {number}", state=state, state_reason=reason, html_url=url
    )


def test_s077_4_proposed_lists_trusted_marked_rule_proposals_in_any_state(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    mark = asks.rule_proposal("41,57", "lint") + "\n## Rule\n\nx"
    issues = [
        proposal(97, "open", None, mark),  # a person's, unmarked: prose, which holds no pair (spec 160)
        proposal(96, "open", None, marked("<!-- shipmill:rule-proposal pulls=41,57 place=lint -->\nx")),  # legacy
        proposal(95, "open", None, marked(mark), pull_request={"url": "x"}),  # a pull request, not an issue
        proposal(94, "open", None, marked("## Rule\n" + mark)),  # the pair doesn't open the body
        proposal(93, "open", None, marked(mark), association="NONE", login="zed"),  # an outsider's
        proposal(
            92, "closed", "not_planned", marked(asks.rule_proposal("41,57", "prose") + "\nx"), association="OWNER"
        ),
        proposal(91, "closed", "completed", marked(asks.rule_proposal("3,8,9", "lint") + "\nx")),
        app(mark, number=90, title="Rule: rule 90", state="open", state_reason=None, html_url="u90"),
    ]
    report, text = run_findings(rt, capsys, forge([], issues=issues))
    assert [(p["number"], p["title"], p["pulls"], p["place"], p["state"]) for p in report["proposed"]] == [
        (92, "Rule: rule 92", [41, 57], "prose", "declined"),
        (91, "Rule: rule 91", [3, 8, 9], "lint", "accepted"),
        (90, "Rule: rule 90", [41, 57], "lint", "open"),
    ]
    assert "Proposed: 3" in text
    assert "#92 declined: Rule: rule 92 (place prose; pulls #41, #57)" in text
    assert all(f"#{n}" not in text for n in (93, 94, 95, 96, 97))


def test_s077_5_json_has_its_three_keys_and_bad_input_or_a_failed_read_exits_2_with_no_list(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    report, _ = run_findings(rt, capsys, forge([]), "--days", "7")
    assert set(report) == {"window", "findings", "proposed"}
    assert report["window"] == {"start": "2026-09-27T00:00:00Z", "end": "2026-10-04T00:00:00Z", "days": 7}
    with pytest.raises(SystemExit) as refused:
        rt.parse(["findings", REPO, "--days", "0"])
    assert refused.value.code == 2
    assert "--days must be at least 1" in capsys.readouterr().err
    full = forge([closed_pull(n, day(1)) for n in range(rt.PR_LIMIT)])
    with pytest.raises(SystemExit) as refused:
        rt.findings(rt.parse(["findings", REPO, "--json"]), full.read, END, full.graphql)
    assert refused.value.code == 2
    out, err = capsys.readouterr()
    assert out == "" and "use a shorter --days" in err

    def failing(cmd: list[str]) -> Any:
        return subprocess.CompletedProcess(cmd, 1, "", "HTTP 404: Not Found")

    scripted = forge([closed_pull(57, day(1), merged=True)])

    def read(cmd: list[str]) -> Any:
        return scripted.read(cmd) if cmd[0] == "pr" else rt.gh_read(cmd, failing)

    def graphql(query: str, variables: dict[str, Any]) -> Any:
        return rt.findings_graphql(query, variables, failing)

    for reader, runner in ((read, scripted.graphql), (scripted.read, graphql)):  # a failed REST or GraphQL read
        for flags in ([], ["--json"]):
            with pytest.raises(SystemExit) as refused:
                rt.findings(rt.parse(["findings", REPO, *flags]), reader, END, runner)
            assert refused.value.code == 2
            out, err = capsys.readouterr()
            assert out == "" and "HTTP 404" in err and "gh auth status" in err


def test_findings_reads_120_pull_requests_in_3_queries(rt: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    """#1376: up to 50 pull requests per GraphQL query, not two or three REST reads each"""
    pulls = [closed_pull(n, day(1 + n / 1000), merged=True) for n in range(1, 121)]
    github = forge(pulls, reviews={n: [review(f"Fix {n}", day(2))] for n in range(1, 121)})
    args = rt.parse(["findings", REPO, "--bot", APP, "--json"])
    assert rt.findings(args, github.read, END, github.graphql) == 0
    report = json.loads(capsys.readouterr().out)
    assert len(report["findings"]) == 120
    assert [(p["number"], [i["text"] for i in p["items"]]) for p in report["findings"]][:2] == [
        (1, ["Fix 1"]),
        (2, ["Fix 2"]),
    ]
    assert [len([k for k in v if k.startswith("p")]) for _, v in github.queries] == [50, 50, 20]
    assert [c[:2] for c in github.calls] == [["pr", "list"], ["api", "--paginate"]]  # the pulls, then the proposals


# -- proposal (spec 077) ----------------------------------------------------------------------

RULE = "In apps/api the dev script is start:dev, not dev"
FENCE = "```"


def rule_body(place: str = "lint", pulls: str = "41,57", sections: Mapping[str, str | None] | None = None) -> str:
    """A proposal body as rule-proposal.md writes it; a section given None is left out, one
    given text replaces its content"""
    parts: dict[str, str | None] = {
        "Rule": RULE,
        "Raised in": "- #41: the reviewer asked for start:dev\n- #57: the maintainer corrected dev",
        "Place": "A lint rule: no-restricted-syntax in apps/api/.eslintrc.json.",
    }
    if place == "prose":
        parts["Why prose"] = "No check the repo runs can read a README's wording."
    else:
        parts["Enforced by"] = f"{FENCE}diff\n+ rule: start:dev\n## Rule\n{FENCE}"  # a heading in a block is its text
        parts["Shown failing"] = f"Command: npm run lint\nHead: {SHA}\nExit: 1\n\n{FENCE}\nerror: dev\n{FENCE}"
        parts["On the default branch"] = "passes"
    parts.update(sections or {})
    body = [asks.rule_proposal(pulls, place)]
    for name, text in parts.items():
        if text is not None:
            body += [f"## {name}", "", text, ""]
    return "\n".join(body)


def proposal_issue(
    number: int, title: str, state: str = "open", reason: str | None = None, *labels: str, **who: Any
) -> Any:
    mark = marked(f"{asks.rule_proposal('1,2', 'lint')}\n## Rule\n\n{title}")
    names = [{"name": n} for n in ("rule-proposal", *labels)]
    url = f"https://github.com/{REPO}/issues/{number}"
    extra: dict[str, Any] = {"number": number, "title": title, "state": state, "state_reason": reason, "html_url": url}
    return rest(mark, **who, **extra, labels=names, closed_at=None if state == "open" else "2021-01-04T00:00:00Z")


def run_proposal(
    rt: ModuleType,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    body: str,
    issues: list[Any] | None = None,
    *flags: str,
) -> tuple[int, str, str, Forge]:
    """proposal's exit code, stdout, and stderr over a forge holding issues, and the forge"""
    path = tmp_path / "body.md"
    path.write_text(body, encoding="utf-8")
    github = forge([], issues=issues or [])
    args = rt.parse(["proposal", str(path), "--repo", REPO, "--bot", APP, *flags])
    try:
        code = rt.proposal_command(args, github.read)
    except SystemExit as e:  # a malformed body: exit 2
        code = e.code
    out, err = capsys.readouterr()
    return int(code), out, err, github


@pytest.mark.parametrize(
    ("body", "fault"),
    [
        pytest.param("Intro.\n" + rule_body(), "doesn't open with the rule-proposal pair", id="pair not first"),
        pytest.param(rule_body().split("\n", 2)[2], "doesn't open with the rule-proposal pair", id="no pair"),
        pytest.param(rule_body().split("\n", 1)[1], "doesn't open with the rule-proposal pair", id="no visible line"),
        pytest.param(rule_body().replace(" -->", "-->", 1), "rule-proposal pair is malformed", id="a pair out of form"),
        pytest.param(
            rule_body().replace("place=lint -->", "place=docs -->", 1), "malformed (key place", id="unknown place"
        ),
        pytest.param(
            "<!-- shipmill:rule-proposal pulls=41,57 place=lint -->\n" + rule_body().split("\n", 2)[2],
            "doesn't open with the rule-proposal pair",
            id="a legacy marker",
        ),
        pytest.param(
            rule_body().replace("pulls=41,57 ", "pulls=41,41 ", 1), "malformed (key pulls", id="a PR named twice"
        ),
        pytest.param(rule_body(pulls="41"), "one distinct pull request", id="one PR"),
        pytest.param(rule_body(sections={"Rule": None}), "the Rule section is missing or empty", id="no Rule"),
        pytest.param(rule_body(sections={"Rule": "  "}), "the Rule section is missing or empty", id="empty Rule"),
        pytest.param(rule_body(sections={"Raised in": None}), "the Raised in section is missing", id="no Raised in"),
        pytest.param(rule_body(sections={"Place": ""}), "the Place section is missing or empty", id="empty Place"),
        pytest.param(
            rule_body(sections={"Rule": f"{RULE}\nand more"}), "the Rule is more than one line", id="Rule two lines"
        ),
        pytest.param(
            rule_body(sections={"Rule": "x" * 201}), "the Rule is 201 characters; it is at most 200", id="Rule too long"
        ),
        pytest.param(
            rule_body(sections={"Raised in": "- #41: asked\n- see #57"}), "no `- #57` line", id="Raised in lacks a PR"
        ),
    ],
)
def test_s077_6_a_malformed_body_exits_2_naming_its_fault_and_reads_nothing(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path, body: str, fault: str
) -> None:
    code, out, err, github = run_proposal(rt, capsys, tmp_path, body)
    assert (code, out) == (2, "")
    assert fault in err and "fix the body and check it again" in err
    assert github.calls == []


def test_s077_6_a_rule_of_200_characters_on_one_line_passes(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    rule = "x" * 200
    assert run_proposal(rt, capsys, tmp_path, rule_body(sections={"Rule": rule}))[:2] == (0, f"Rule: {rule}\n")


def output(lines: int) -> str:
    return f"Command: npm run lint\nHead: {SHA}\nExit: 1\n\n{FENCE}\n" + "\n".join(["e"] * lines) + f"\n{FENCE}"


@pytest.mark.parametrize(
    ("sections", "fault"),
    [
        ({"Enforced by": None}, "Enforced by has no fenced block"),
        ({"Enforced by": "add no-restricted-syntax to .eslintrc.json"}, "Enforced by has no fenced block"),
        ({"Enforced by": "    + rule: start:dev"}, "Enforced by has no fenced block"),  # indented, not fenced
        ({"Shown failing": None}, "no `Command:` line"),
        ({"Shown failing": output(1).replace("Command: npm run lint", "Command:")}, "no `Command:` line"),
        ({"Shown failing": output(1).replace(SHA, SHA[:12])}, "no `Head:` line holding a full 40-character SHA"),
        ({"Shown failing": output(1).replace(f"Head: {SHA}\n", "")}, "no `Head:` line"),
        ({"Shown failing": output(1).replace("Exit: 1", "Exit: 0")}, "no `Exit:` line holding a non-zero"),
        ({"Shown failing": output(1).replace("Exit: 1\n", "")}, "no `Exit:` line"),
        ({"Shown failing": output(0)}, "no fenced output"),
        ({"Shown failing": output(1).replace(f"\n\n{FENCE}\ne\n{FENCE}", "")}, "no fenced output"),
        ({"Shown failing": output(31)}, "output is 31 lines; keep at most 30"),
        ({"On the default branch": None}, "the On the default branch section is missing or empty"),
        ({"On the default branch": ""}, "the On the default branch section is missing or empty"),
    ],
)
def test_s077_7_a_check_place_needs_its_check_shown_failing_and_the_default_branch(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path, sections: dict[str, str | None], fault: str
) -> None:
    for place in ("lint", "type", "import", "test"):
        code, out, err, github = run_proposal(rt, capsys, tmp_path, rule_body(place, sections=sections))
        assert (code, out, github.calls) == (2, "", []), place
        assert fault in err, (place, err)


def test_s077_7_a_prose_body_needs_why_prose_and_none_of_the_check_sections(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert "Enforced by" not in rule_body(place="prose")
    assert run_proposal(rt, capsys, tmp_path, rule_body(place="prose"))[:2] == (0, f"Rule: {RULE}\n")
    in_cap = rule_body(sections={"Shown failing": output(30)})  # 30 lines of output is within the cap
    assert run_proposal(rt, capsys, tmp_path, in_cap)[:2] == (0, f"Rule: {RULE}\n")
    for why in (None, "", "\n  \n"):
        code, out, err, _ = run_proposal(rt, capsys, tmp_path, rule_body("prose", sections={"Why prose": why}))
        assert (code, out) == (2, "")
        assert "a prose proposal needs a non-empty Why prose section" in err


def test_s077_8_a_rule_proposed_before_in_any_state_is_a_duplicate(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    for state, reason, shown in (
        ("closed", "not_planned", "declined"),  # declined long ago (2021): still refused
        ("closed", "completed", "accepted"),
        ("open", None, "open"),
    ):
        issues = [
            proposal_issue(
                30, "Rule: in APPS/api, the dev script is start:dev not dev!", association="NONE", login="zed"
            ),
            proposal_issue(12, "Rule:  in APPS/api, the dev-script is start:dev not dev.", state, reason),
            proposal_issue(11, "Rule: another rule", "closed", "not_planned"),
        ]
        code, out, err, github = run_proposal(rt, capsys, tmp_path, rule_body(), issues)
        assert (code, err) == (1, "")
        assert out == f"DUPLICATE #12 ({shown}): Rule:  in APPS/api, the dev-script is start:dev not dev.\n"
        assert [c[:2] for c in github.calls] == [["api", "--paginate"]]
    # an outsider's issue with the same title is no Proposed issue
    issues = [proposal_issue(30, f"Rule: {RULE}", association="NONE", login="zed")]
    assert run_proposal(rt, capsys, tmp_path, rule_body(), issues)[:2] == (0, f"Rule: {RULE}\n")


def test_s077_9_three_open_proposals_waiting_on_an_answer_hold_back_another(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    waiting = [proposal_issue(n, f"Rule: rule {n}", "open", None, "needs-decision") for n in (21, 22, 23)]
    others = [
        proposal_issue(24, "Rule: rule 24"),  # open without needs-decision
        proposal_issue(25, "Rule: rule 25", "closed", "completed", "needs-decision"),  # closed
        proposal_issue(26, "Rule: rule 26", "open", None, "needs-decision", association="NONE", login="zed"),
    ]
    code, out, err, _ = run_proposal(rt, capsys, tmp_path, rule_body(), waiting + others)
    assert (code, out, err) == (1, "FULL: 3 proposals wait on an answer\n", "")
    assert run_proposal(rt, capsys, tmp_path, rule_body(), waiting[:2] + others)[:2] == (0, f"Rule: {RULE}\n")
    assert run_proposal(rt, capsys, tmp_path, rule_body(), waiting + others, "--max-open", "4")[:2] == (
        0,
        f"Rule: {RULE}\n",
    )
    code, out, _, _ = run_proposal(rt, capsys, tmp_path, rule_body(), waiting[:1], "--max-open", "1")
    assert (code, out) == (1, "FULL: 1 proposals wait on an answer\n")
    with pytest.raises(SystemExit) as refused:
        rt.parse(["proposal", "body.md", "--repo", REPO, "--max-open", "0"])
    assert refused.value.code == 2
    assert "--max-open must be at least 1" in capsys.readouterr().err


def test_proposal_refuses_a_body_file_it_cant_read(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    args = rt.parse(["proposal", str(tmp_path / "missing.md"), "--repo", REPO])
    with pytest.raises(SystemExit) as refused:
        rt.proposal_command(args, forge([]).read)
    assert refused.value.code == 2
    assert "can't read" in capsys.readouterr().err
    binary = tmp_path / "binary.md"
    binary.write_bytes(b"\xff\xfe" + asks.rule_proposal("1,2", "lint").encode() + b"\n")
    with pytest.raises(SystemExit) as refused:
        rt.proposal_command(rt.parse(["proposal", str(binary), "--repo", REPO]), forge([]).read)
    assert refused.value.code == 2  # not 1, which means a well-formed body refused
    assert "isn't UTF-8 text" in capsys.readouterr().err


def test_findings_pages_on_alone_a_connection_longer_than_its_page(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    """A pull request's reviews, review threads, a thread's comments, and conversation past
    one page are each read on for that pull request alone, and every finding is listed"""
    reviews = [review(f"R{i}", day(5 - i / 1000)) for i in range(120)]
    long_first = [line_comment(f"A{i}", day(4 - i / 1000), "a.py", i + 1) for i in range(120)]
    single = [[line_comment(f"S{i}", day(3 - i / 1000), "b.py", i + 1)] for i in range(54)]
    long_later = [line_comment(f"B{i}", day(2.5 - i / 1000), "c.py", i + 1) for i in range(120)]
    tail = [[line_comment(f"U{i}", day(2.3 - i / 1000), "d.py", i + 1)] for i in range(3)]
    talk = [said(f"T{i}", day(2.4 - i / 1000)) for i in range(130)]
    github = forge(
        [closed_pull(9, day(1)), closed_pull(8, day(1.5), merged=True)],
        reviews={9: reviews},
        threads={9: [long_first, *single, long_later, *tail]},  # long_later is thread 55, on the second page
        talk={9: talk},
    )
    args = rt.parse(["findings", REPO, "--bot", APP, "--json"])
    assert rt.findings(args, github.read, END, github.graphql) == 0
    items = listed_items(json.loads(capsys.readouterr().out))[9]
    expected = [f"{kind}{i}" for kind, count in (("R", 120), ("A", 120), ("S", 54), ("B", 120)) for i in range(count)]
    assert [i["text"] for i in items] == [*expected, "U0", "U1", "U2", "T129"]
    assert [(i["path"], i["line"]) for i in items if i["text"] in ("A119", "B0")] == [("a.py", 120), ("c.py", 1)]
    names = {
        rt.MORE_THREAD_COMMENTS: "thread comments",
        rt.MORE_THREADS: "threads",
        rt.MORE_TALK: "talk",
        rt.MORE_REVIEWS: "reviews",
    }
    paged = [(names[q], v["number"], v.get("thread"), v["cursor"]) for q, v in github.queries[1:]]
    assert paged == [
        ("thread comments", 9, None, "50"),
        ("threads", 9, None, "50"),
        ("thread comments", 9, "55", "100"),
        ("talk", 9, None, "50"),
        ("reviews", 9, None, "50"),
    ]


def test_findings_pages_shrink_while_github_rejects_them_for_their_resource_limits(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    github = forge([closed_pull(1, day(1), merged=True)], reviews={1: [review("Fix", day(2))]}, limit=25)
    args = rt.parse(["findings", REPO, "--bot", APP, "--json"])
    assert rt.findings(args, github.read, END, github.graphql) == 0
    assert [p["number"] for p in json.loads(capsys.readouterr().out)["findings"]] == [1]
    assert [v["size"] for _, v in github.queries] == [50, 25]


def test_findings_graphql_sends_typed_variables_and_hands_back_a_resource_limit(rt: ModuleType) -> None:
    sent: list[list[str]] = []
    limited = {"errors": [{"type": "RESOURCE_LIMITS_EXCEEDED"}]}

    def run(cmd: list[str]) -> Any:
        sent.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, json.dumps(limited), "gh: too costly")

    assert rt.findings_graphql("query", {"owner": "o", "name": "123", "p0": 7}, run) == limited
    assert sent == [["gh", "api", "graphql", "-f", "query=query", "-f", "owner=o", "-f", "name=123", "-F", "p0=7"]]


def test_findings_reads_every_page_as_json_lines(rt: ModuleType) -> None:
    def pages(cmd: list[str]) -> Any:
        return subprocess.CompletedProcess(cmd, 0, '{"n": 1}\n{"n": 2}\n', "")

    cmd = ["api", "--paginate", "repos/o/r/pulls/1/reviews?per_page=100", "--jq", ".[]"]
    assert rt.gh_read(cmd, pages) == [{"n": 1}, {"n": 2}]


# -- the review records (spec 075) ------------------------------------------------------------


def findings_line(confirmed: int, rejected: int, minor: int) -> str:
    return reviews.findings(confirmed, rejected, minor)


def record_review(
    verdict: str, when: str, second: str = "", login: str = BOT, kind: str = "Bot", state: str = "COMMENTED"
) -> dict[str, Any]:
    """A review as GraphQL reads it, its body `shipmill review record`'s: its review pair, optional
    findings lines right after it, then the report"""
    head = reviews.pairs(verdict, writer=None) + (f"\n{second}" if second else "")
    body = marked(f"{head}\n\nThe report.")
    return {"state": state, "body": body, "submittedAt": when, "author": {"__typename": kind, "login": login}}


def reviewed(number: int, *reviews: dict[str, Any], updated: str | None = None, cursor: str | None = None) -> Any:
    """A pull request node of REVIEW_PULLS: its newest reviews, older ones left at cursor"""
    moments = [r["submittedAt"] for r in reviews]
    page = {"hasPreviousPage": cursor is not None, "startCursor": cursor}
    return {
        "number": number,
        "updatedAt": updated or max(moments, default=iso(END)),
        "reviews": {"pageInfo": page, "nodes": list(reviews)},
    }


def review_graphql(
    rt: ModuleType, pulls: list[dict[str, Any]], older: dict[int, list[dict[str, Any]]] | None = None
) -> tuple[list[str], Callable[..., dict[str, Any]]]:
    asked: list[str] = []

    def run(query: str, variables: dict[str, Any]) -> dict[str, Any]:
        asked.append(query)
        if query == rt.REVIEW_PULLS:
            return {"data": {"repository": {"pullRequests": connection(pulls)}}}
        assert query == rt.PULL_REVIEWS, query
        nodes = (older or {})[variables["number"]]
        page = {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": nodes}
        return {"data": {"repository": {"pullRequest": {"reviews": page}}}}

    return asked, run


def test_s075_8_gather_reviews_counts_the_bots_records_of_the_window(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    unmarked = {**record_review("refuse", day(1)), "body": f"Looks wrong\n{reviews.pairs('refuse', writer=None)}"}
    legacy = {**record_review("refuse", day(1)), "body": marked("<!-- shipmill:review refuse -->\n\nThe report.")}
    pulls = [
        reviewed(81, record_review("refuse", day(1), findings_line(2, 1, 0))),  # verified
        reviewed(82, record_review("refuse", day(2))),  # unverified: no findings line
        reviewed(
            83, record_review("refuse", day(2), "Findings: 2.\n<!-- shipmill:findings confirmed=2 -->")
        ),  # unreadable
        reviewed(84, record_review("merge", day(3), findings_line(0, 2, 1))),  # overturned
        reviewed(85, record_review("merge", day(3))),  # a merge without a second look counts for nothing
        reviewed(86, record_review("refuse", day(4), findings_line(1, 0, 0))),  # verified
        reviewed(
            87,
            record_review("refuse", day(1), login="mallory", kind="User"),  # anyone else's
            record_review("refuse", day(1), findings_line(9, 9, 9), login="amy", kind="User"),
            record_review("refuse", day(9)),  # before the window
            record_review("refuse", day(1), state="PENDING"),
            unmarked,  # no pair opens it
            legacy,  # spec 160 part 3d: a record in the legacy spelling counts for nothing (D-199)
        ),
        reviewed(88, record_review("refuse", day(8)), updated=day(8)),  # updated before the window: paging stops
    ]
    asked, run_graphql = review_graphql(rt, pulls)
    _, run = commands()
    assert rt.gather(arguments(tmp_path, goals=False, reviews=True), sources(rt, run, graphql=run_graphql)) == 0
    assert json.loads(capsys.readouterr().out)["reviews"] == {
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
    assert asked == [rt.REVIEW_PULLS]  # one query, one page
    _, run_graphql = review_graphql(rt, pulls)
    args = arguments(tmp_path, goals=False, reviews=True, json=False)
    assert rt.gather(args, sources(rt, run, graphql=run_graphql)) == 0
    assert capsys.readouterr().out.splitlines()[-2:] == [
        "Review records: 4 refusals, 2 verified, 2 unverified (#82, #83); 1 overturned",
        "  findings: 3 confirmed, 3 rejected, 1 minor; first reviewer wrong: 42%",
    ]


def test_s075_8_no_findings_line_is_no_data_and_without_reviews_nothing_is_read(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    asked, run_graphql = review_graphql(rt, [reviewed(82, record_review("refuse", day(2)))])
    _, run = commands()
    assert rt.gather(arguments(tmp_path, goals=False, reviews=True), sources(rt, run, graphql=run_graphql)) == 0
    found = json.loads(capsys.readouterr().out)["reviews"]
    assert (found["unverified_pulls"], found["first_reviewer_wrong"]) == ([82], "no data")
    assert rt.reviews_text(found)[1] == "  findings: 0 confirmed, 0 rejected, 0 minor; first reviewer wrong: no data"
    asked.clear()
    assert rt.gather(arguments(tmp_path, goals=False), sources(rt, run, graphql=run_graphql)) == 0
    assert "reviews" not in json.loads(capsys.readouterr().out) and asked == []


def test_s075_8_a_pull_with_more_reviews_than_its_page_reads_the_older_ones_alone(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pulls = [reviewed(81, record_review("refuse", day(1), findings_line(1, 1, 0)), cursor="c1")]
    older = {81: [record_review("refuse", day(9)), record_review("refuse", day(3))]}
    asked, run_graphql = review_graphql(rt, pulls, older)
    _, run = commands()
    assert rt.gather(arguments(tmp_path, goals=False, reviews=True), sources(rt, run, graphql=run_graphql)) == 0
    found = json.loads(capsys.readouterr().out)["reviews"]
    assert (found["verified"], found["unverified"], found["first_reviewer_wrong"]) == (1, 1, 50)
    assert asked == [rt.REVIEW_PULLS, rt.PULL_REVIEWS]


def test_s075_8_reviews_needs_a_bot_login(rt: ModuleType) -> None:
    assert rt.parse(["gather", "o/r", "--reviews", "--bot", "shipmill-app[bot]"]).reviews is True
    assert rt.parse(["gather", "o/r"]).reviews is False
    with pytest.raises(SystemExit) as stopped:
        rt.parse(["gather", "o/r", "--reviews"])
    assert stopped.value.code == 2


# -- the retro's weeks on the UTC day, and the closed weeks' cache (spec 112) ------------------

NOW = dt.datetime(2026, 10, 4, 15, 30, tzinfo=dt.timezone.utc)  # noqa: UP017
MIDNIGHT = dt.datetime(2026, 10, 4, tzinfo=dt.timezone.utc)  # noqa: UP017


class FakeMetrics:
    """metrics.py as the reader runs it: its JSON for the --since and --until it is given, each
    command recorded"""

    def __init__(self) -> None:
        self.ran: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> dict[str, Any]:
        self.ran.append(cmd)
        since, until = cmd[cmd.index("--since") + 1], cmd[cmd.index("--until") + 1]
        assert "--days" not in cmd and "--json" in cmd
        return {"start": since, "end": until, "measures": [ratio_measure("Human touch", 0.1)]}

    def windows(self) -> list[tuple[str, str]]:
        return [(c[c.index("--since") + 1], c[c.index("--until") + 1]) for c in self.ran]


def reader(rt: ModuleType, folder: Path | None, run: FakeMetrics, **kw: Any) -> Any:
    values: dict[str, Any] = {"repo": "o/r", "extra": ("--bot=b", "--incident-label=incident"), "now": NOW}
    values.update(kw)
    return rt.MetricsReader(values.pop("repo"), values.pop("extra"), folder, values.pop("now"), run=run, **values)


def git_checkout(path: Path) -> Path:
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path


def test_s112_1_this_week_runs_from_a_utc_midnight_and_each_earlier_week_ends_where_the_later_starts(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = FakeMetrics()
    src = rt.Sources(lambda cmd: [], reader(rt, None, run), now=lambda: NOW)
    assert rt.gather(arguments(tmp_path, goals=False), src) == 0
    window = json.loads(capsys.readouterr().out)["window"]
    assert run.windows() == [
        ("2026-09-27T00:00:00Z", "2026-10-04T15:30:00Z"),  # 7 days and the hours since today's midnight
        ("2026-09-20T00:00:00Z", "2026-09-27T00:00:00Z"),
    ]
    assert window == {
        "start": "2026-09-27T00:00:00Z",
        "end": "2026-10-04T15:30:00Z",
        "previous_start": "2026-09-20T00:00:00Z",
    }
    # the met streak's earlier weeks, and the weeks the work is counted in, are aligned too
    since: list[str] = []

    def graphql(query: str, variables: dict[str, Any]) -> dict[str, Any]:
        if query == rt.ISSUES:
            since.append(variables["since"])
            return {"data": {"repository": {"issues": connection([])}}}
        return {"data": {"repository": {"pullRequests": connection([])}}}

    touch = measure("human_touch", "<=", 0.2, "ratio", "human_touch <= 20%")
    direction = {"goals": [{"id": "G-1", "text": "a", "measure": touch}]}
    _, commands_run = commands(entered=iso(END - dt.timedelta(days=100)))
    src = rt.Sources(lambda cmd: [], reader(rt, None, run), graphql=graphql, command=commands_run, now=lambda: NOW)
    open_week = rt.open_window(NOW, 7)
    reports = [src.metrics(open_week), src.metrics(rt.week_before(open_week, 7))]
    found = rt.goals_report(arguments(tmp_path, met_weeks=4), at(rt, tmp_path), src, direction, reports)
    assert found["goals"][0]["met_weeks"] == 4
    assert run.windows()[-2:] == [
        ("2026-09-13T00:00:00Z", "2026-09-20T00:00:00Z"),
        ("2026-09-06T00:00:00Z", "2026-09-13T00:00:00Z"),
    ]
    assert since == ["2026-09-13T00:00:00Z"]  # the third week back, --stalled-weeks 3, starts at a midnight


def test_s112_3_a_closed_week_runs_metrics_once_and_the_next_gather_reads_its_file(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    checkout = git_checkout(tmp_path / "repo")
    folder = rt.cache_folder(checkout)
    assert folder == (checkout / ".git" / "shipmill" / "metrics").resolve()
    run = FakeMetrics()
    for _ in range(2):
        src = rt.Sources(lambda cmd: [], reader(rt, folder, run), now=lambda: NOW)
        assert rt.gather(arguments(checkout, goals=False), src) == 0
    outputs = capsys.readouterr().out.split("\n}\n")
    assert json.loads(outputs[0] + "}") == json.loads(outputs[1] + "}")
    previous = ("2026-09-20T00:00:00Z", "2026-09-27T00:00:00Z")
    assert run.windows().count(previous) == 1  # the second gather read the closed week from its file
    files = sorted(folder.iterdir())
    assert len(files) == 1 and files[0].suffix == ".json"
    kept = json.loads(files[0].read_text(encoding="utf-8"))
    assert kept["key"] == {
        "repo": "o/r",
        "start": previous[0],
        "end": previous[1],
        "arguments": ["--bot=b", "--incident-label=incident"],
        "metrics": hashlib.sha256(rt.METRICS.read_bytes()).hexdigest(),
    }
    assert (
        files[0].stem
        == hashlib.sha256(json.dumps(kept["key"], sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    )
    assert kept["report"]["start"] == previous[0]


def test_s112_4_the_key_changes_with_the_repo_bounds_arguments_and_metrics_content(
    rt: ModuleType, tmp_path: Path
) -> None:
    script = tmp_path / "metrics.py"
    script.write_text("# one\n", encoding="utf-8")
    folder = tmp_path / "cache"
    week = rt.Window(MIDNIGHT - dt.timedelta(days=14), MIDNIGHT - dt.timedelta(days=7))
    run = FakeMetrics()
    reader(rt, folder, run, script=script)(week)
    assert len(run.ran) == 1
    reader(rt, folder, run, script=script)(week)
    assert len(run.ran) == 1  # the same key: read from its file
    changed: list[dict[str, Any]] = [
        {"repo": "o/other"},
        {"extra": ("--bot=b", "--incident-label=outage")},
        {"extra": ("--bot=b", "--incident-label=incident", "--environment=prod")},
    ]
    for k, change in enumerate(changed, start=2):
        reader(rt, folder, run, script=script, **change)(week)
        assert len(run.ran) == k, change
    reader(rt, folder, run, script=script)(rt.Window(week.start - dt.timedelta(days=1), week.end))
    assert len(run.ran) == 5  # other bounds
    reader(rt, folder, run, script=script, repo="O/R")(week)
    assert len(run.ran) == 5  # the repo is lowercased
    script.write_text("# two\n", encoding="utf-8")
    reader(rt, folder, run, script=script)(week)
    assert len(run.ran) == 6  # metrics.py changed
    # --json, --since, and --until are not in the key: the window's bounds stand for the last two
    names = [json.loads(p.read_text(encoding="utf-8"))["key"]["arguments"] for p in folder.glob("*.json")]
    assert not any(a.startswith(("--json", "--since", "--until")) for arguments in names for a in arguments)


def test_s112_5_the_open_week_and_one_ended_under_an_hour_ago_always_run_and_are_never_written(
    rt: ModuleType, tmp_path: Path
) -> None:
    folder = tmp_path / "cache"
    run = FakeMetrics()
    recent = rt.Window(NOW - dt.timedelta(days=7, minutes=59), NOW - dt.timedelta(minutes=59))
    closed = rt.Window(NOW - dt.timedelta(days=7, hours=1), NOW - dt.timedelta(hours=1))
    for window in (rt.open_window(NOW, 7), recent):
        reader(rt, folder, run)(window)
        reader(rt, folder, run)(window)
    assert len(run.ran) == 4
    assert not folder.exists() or list(folder.iterdir()) == []
    reader(rt, folder, run)(closed)  # ended exactly an hour ago: closed
    reader(rt, folder, run)(closed)
    assert len(run.ran) == 5 and len(list(folder.glob("*.json"))) == 1


@pytest.mark.parametrize(
    "content",
    [
        pytest.param("not json", id="not JSON"),
        pytest.param("[]", id="not an object"),
        pytest.param('{"report": {}}', id="no key"),
        pytest.param('{"key": {"repo": "o/r"}, "report": {"start": "", "end": "", "measures": []}}', id="a short key"),
        pytest.param("hash", id="a key that doesn't hash to its name"),
        pytest.param("bounds", id="a report whose bounds aren't times"),
        pytest.param("other-week", id="a report of another week"),
        pytest.param("measures", id="a report whose measures aren't a list"),
    ],
)
def test_s112_6_a_malformed_cache_file_exits_2_naming_it(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str
) -> None:
    folder = tmp_path / "cache"
    week = rt.Window(MIDNIGHT - dt.timedelta(days=14), MIDNIGHT - dt.timedelta(days=7))
    run = FakeMetrics()
    read = reader(rt, folder, run)
    path = folder / f"{rt.key_name(read.key(week))}.json"
    folder.mkdir()
    if content == "hash":
        other = {**read.key(week), "repo": "o/other"}
        content = json.dumps({"key": other, "report": {"start": "", "end": "", "measures": []}})
    # a key that hashes to its name, with a report gather never writes for it
    since, until = rt.iso_z(week.start), rt.iso_z(week.end)
    bad_reports: dict[str, dict[str, Any]] = {
        "bounds": {"start": 5, "end": 6, "measures": []},
        "other-week": {"start": rt.iso_z(week.start - dt.timedelta(days=7)), "end": since, "measures": []},
        "measures": {"start": since, "end": until, "measures": "none"},
    }
    if content in bad_reports:
        content = json.dumps({"key": read.key(week), "report": bad_reports[content]})
    path.write_text(content, encoding="utf-8")
    for step in (read, read.prune):
        with pytest.raises(SystemExit) as stopped:
            step(week) if step is read else step()
        assert stopped.value.code == 2
        assert str(path) in capsys.readouterr().err
    assert run.ran == [] and path.read_text(encoding="utf-8") == content  # never silently read again


def test_s112_7_a_gather_prunes_weeks_ended_over_60_days_ago_and_keeps_nothing_outside_git(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "cache"
    run = FakeMetrics()
    old = rt.Window(NOW - dt.timedelta(days=68), NOW - dt.timedelta(days=61))
    young = rt.Window(NOW - dt.timedelta(days=66), NOW - dt.timedelta(days=59))
    for window in (old, young):
        reader(rt, folder, run)(window)
    assert len(list(folder.glob("*.json"))) == 2
    reader(rt, folder, run).prune()
    (kept,) = folder.glob("*.json")
    assert json.loads(kept.read_text(encoding="utf-8"))["key"]["end"] == rt.iso_z(young.end)
    # outside a git checkout: no cache folder, so every week runs metrics.py and nothing is written
    plain = tmp_path / "plain"
    plain.mkdir()
    assert rt.cache_folder(plain) is None
    assert rt.cache_folder(tmp_path / "missing") is None
    run = FakeMetrics()
    for _ in range(2):
        src = rt.Sources(lambda cmd: [], reader(rt, rt.cache_folder(plain), run), now=lambda: NOW)
        assert rt.gather(arguments(plain, goals=False), src) == 0
    assert len(run.ran) == 4
    assert list(plain.iterdir()) == []
    capsys.readouterr()


# -- one report at a time on a host, and GitHub's secondary limit waited out (spec 112) --------

# Holds the report lock as retro.py's gather does: writes "held" once it has it, keeps it until
# the release file exists, then writes "done"
HOLD_REPORT = (
    "import pathlib, sys, time; sys.path.insert(0, sys.argv[1]); import retro\n"
    "with retro.report_lock(sys.argv[2], pathlib.Path(sys.argv[3])):\n"
    "    marker, release = pathlib.Path(sys.argv[4]), pathlib.Path(sys.argv[5])\n"
    "    marker.write_text('held'); deadline = time.monotonic() + 60\n"
    "    while not release.exists() and time.monotonic() < deadline: time.sleep(0.02)\n"
    "    marker.write_text('done')\n"
)
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals and flock")


def wait_until(done: Callable[[], object], what: str) -> None:
    deadline = time.monotonic() + 20
    while not done():
        assert time.monotonic() < deadline, what
        time.sleep(0.02)


def hold_report(lock: Path, repo: str, marker: Path, release: Path, **popen: Any) -> subprocess.Popen[str]:
    holder = subprocess.Popen(
        [sys.executable, "-c", HOLD_REPORT, str(SCRIPTS), repo, str(lock), str(marker), str(release)],
        text=True,
        **popen,
    )
    wait_until(lambda: marker.exists() and marker.read_text() == "held", "the holder never took the lock")
    return holder


def test_s112_8_a_second_gather_waits_for_the_host_lock_and_runs_once_the_first_exits(tmp_path: Path) -> None:
    xdg = tmp_path / "xdg"
    lock = xdg / "shipmill" / "locks" / "report.lock"
    first_marker, second_marker, release, err = (tmp_path / n for n in ("first", "second", "release", "err"))
    first = hold_report(lock, "o/first", first_marker, release)
    try:
        with err.open("w") as stderr:
            # the default path under $XDG_CACHE_HOME, as retro.py gather takes it
            env = {**os.environ, "XDG_CACHE_HOME": str(xdg)}
            code = "import sys; sys.path.insert(0, sys.argv[1]); import retro; print(retro.report_lock_path())"
            out = subprocess.run([sys.executable, "-c", code, str(SCRIPTS)], capture_output=True, text=True, env=env)
            assert Path(out.stdout.strip()) == lock
            second = subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    HOLD_REPORT,
                    str(SCRIPTS),
                    "o/second",
                    str(lock),
                    str(second_marker),
                    str(release),
                ],
                stderr=stderr,
                text=True,
            )
        wait_until(lambda: "waiting for this host's report lock" in err.read_text(), "the second never waited")
        assert "o/first (pid " in err.read_text()
        assert not second_marker.exists(), "the second gather ran while the first held the lock"
    finally:
        release.touch()
    assert first.wait(timeout=20) == 0
    assert second.wait(timeout=20) == 0
    assert (first_marker.read_text(), second_marker.read_text()) == ("done", "done")


def test_s112_8_retro_gather_takes_the_host_lock_before_any_read(tmp_path: Path) -> None:
    xdg = tmp_path / "xdg"
    marker, release, err = tmp_path / "marker", tmp_path / "release", tmp_path / "err"
    holder = hold_report(xdg / "shipmill" / "locks" / "report.lock", "o/holder", marker, release)
    gather = None
    try:
        with err.open("w") as stderr:
            env = {**os.environ, "XDG_CACHE_HOME": str(xdg), "PATH": ""}  # no gh: a read would fail at once
            gather = subprocess.Popen(
                [sys.executable, str(SCRIPT), "gather", "o/r", "--checkout", str(tmp_path)], stderr=stderr, env=env
            )
        wait_until(lambda: "waiting for this host's report lock" in err.read_text(), "gather never waited")
        assert gather.poll() is None
    finally:
        release.touch()
        if gather is not None:
            gather.kill()
            gather.wait()
    assert holder.wait(timeout=20) == 0


def test_s112_8_after_10_minutes_waiting_a_gather_exits_2_naming_the_holder(
    rt: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lock, marker, release = tmp_path / "report.lock", tmp_path / "marker", tmp_path / "release"
    holder = hold_report(lock, "o/holder", marker, release)
    ticks = iter(range(0, 10_000, 100))  # each read of the clock is 100 s later
    slept: list[float] = []
    try:
        assert rt.REPORT_WAIT == 600
        with (
            pytest.raises(SystemExit) as raised,
            rt.report_lock("o/r", lock, clock=lambda: next(ticks), sleep=slept.append),
        ):
            pytest.fail("the lock was taken while another process held it")
        assert raised.value.code == 2
        err = capsys.readouterr().err
        assert f"error: another report holds this host's lock: o/holder (pid {holder.pid}) for 0 min\n" in err
        assert len(slept) == 5  # waited at 100 to 500 s, gave up at 600
    finally:
        release.touch()
    assert holder.wait(timeout=20) == 0


@posix_only
def test_s112_9_a_killed_holder_frees_the_lock_at_once(rt: ModuleType, tmp_path: Path) -> None:
    lock, marker, release = tmp_path / "report.lock", tmp_path / "marker", tmp_path / "release"
    holder = hold_report(lock, "o/holder", marker, release)
    holder.send_signal(signal.SIGKILL)
    holder.wait()
    slept: list[float] = []
    with rt.report_lock("o/next", lock, wait=0, sleep=slept.append):
        assert json.loads(lock.read_text())["repo"] == "o/next"
    assert slept == []


Read = Callable[[Callable[[list[str]], Any], Callable[[float], None]], Any]


def retro_reads(rt: ModuleType) -> list[Read]:
    """retro.py's two gh readers, each run with a fake gh and a fake sleep"""

    def output(run: Callable[[list[str]], Any], sleep: Callable[[float], None]) -> Any:
        return rt.gh_output(["api", "x"], run=run, sleep=sleep)

    def graphql(run: Callable[[list[str]], Any], sleep: Callable[[float], None]) -> Any:
        return rt.findings_graphql("query { x }", {}, run=run, sleep=sleep)

    return [output, graphql]


SECONDARY = "gh: You have exceeded a secondary rate limit. Please wait a few minutes (HTTP 403)\n"


def refused(stderrs: list[str], answer: str) -> tuple[Callable[[list[str]], Any], list[list[str]]]:
    ran: list[list[str]] = []

    def run(cmd: list[str]) -> Any:
        ran.append(cmd)
        if len(ran) <= len(stderrs):
            return subprocess.CompletedProcess(cmd, 1, "", stderrs[len(ran) - 1])
        return subprocess.CompletedProcess(cmd, 0, answer, "")

    return run, ran


def test_s112_10_retro_reads_wait_out_the_secondary_limit(rt: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    run, ran = refused([SECONDARY, SECONDARY], "[1]")
    waits: list[float] = []
    assert rt.gh_output(["api", "x"], run=run, sleep=waits.append) == "[1]"
    assert (waits, len(ran)) == ([60, 120], 3)
    run, ran = refused([SECONDARY] * 3, '{"data": {}}')
    assert rt.findings_graphql("query { x }", {}, run=run, sleep=waits.append) == {"data": {}}
    assert waits == [60, 120, 60, 120, 240]
    assert capsys.readouterr().err.count("GitHub's secondary rate limit: waiting") == 5


def test_s112_10_a_fourth_secondary_refusal_of_a_retro_read_fails(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    for read in retro_reads(rt):
        run, ran = refused([SECONDARY] * 4, "[]")
        waits: list[float] = []
        with pytest.raises(SystemExit) as raised:
            read(run, waits.append)
        assert (raised.value.code, waits, len(ran)) == (2, [60, 120, 240], 4)
    assert "secondary rate limit" in capsys.readouterr().err


@pytest.mark.parametrize(
    "stderr",
    ["gh: API rate limit exceeded for user ID 1. (HTTP 403)\n", "gh: API rate limit already exceeded for user ID 1.\n"],
)
def test_s112_11_a_retro_read_refused_by_the_primary_limit_is_not_retried(rt: ModuleType, stderr: str) -> None:
    for read in retro_reads(rt):
        run, ran = refused([stderr], "[]")
        waits: list[float] = []
        with pytest.raises(SystemExit):
            read(run, waits.append)
        assert (len(ran), waits) == (1, [])


def test_retro_and_metrics_parse_as_python_3_10() -> None:
    """The skill scripts run on Python 3.10 (CLAUDE.md), though the package and CI run 3.14"""
    for script in (SCRIPT, SCRIPTS / "metrics.py"):
        ast.parse(script.read_text(encoding="utf-8"), filename=str(script), feature_version=(3, 10))


def test_s112_8_a_holder_that_hasnt_named_itself_is_said_so(rt: ModuleType, tmp_path: Path) -> None:
    now = dt.datetime(2026, 12, 2, 12, 30, tzinfo=dt.timezone.utc)  # noqa: UP017 (runs under 3.10 too)
    lock = tmp_path / "report.lock"
    for text in ("", '{"repo": "o/r"', "[]", '{"repo": "o/r", "pid": 7}'):
        lock.write_text(text)
        with lock.open("a+") as handle:
            assert rt.lock_holder(handle, now) == "a holder that hasn't named itself yet"
    lock.write_text('{"repo": "o/r", "pid": 7, "since": "2026-12-02T12:00:00+00:00"}\n')
    with lock.open("a+") as handle:
        assert rt.lock_holder(handle, now) == "o/r (pid 7) for 30 min"
