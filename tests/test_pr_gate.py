"""github-pr-triage's merge gate reads the PR's plan, the direction, and REVIEW.md's
Protected areas from the default branch (spec 024), end to end with a stand-in gh on PATH"""

import datetime as dt
import inspect
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, NoReturn

import pytest

from shipmill.commands import zone_classify
from shipmill.commands.script_pr__gate import once
from shipmill.commands.zone_classify import Reads
from shipmill.domain.gate.check_entries import newest_checks
from shipmill.domain.gate.merge_verdict import RANK, Check, Gate, GateError
from shipmill.domain.gate.protected import matches, protected_areas
from shipmill.domain.gate.pull_change import FileChange, RepoPath, SpecIssue
from shipmill.domain.gate.review_facts import PullCommit
from shipmill.domain.items.pull_plan import plan_problems
from shipmill.domain.items.window import Hold, QueuedLine, queued
from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import MARKER, marked
from shipmill.domain.marks.codec import CommentRef
from shipmill.domain.measures import thread_answers
from shipmill.domain.reference import ItemRef
from shipmill.forge.check_reads import rollup_entries
from shipmill.forge.gate_base import GAINED
from shipmill.forge.gate_shipmill import parse_window, parse_zones
from shipmill.forge.gate_threads import thread_read
from shipmill.host.merge_base import direction_ids, release_workflows
from shipmill.ops import gate_specs
from shipmill.ops.change_zones import Classification
from shipmill.ops.classify import classify_change, classify_paths
from shipmill.ops.gate_lines import polls
from shipmill.policy import read_settings
from shipmill.policy.change_base import ChangeBase
from shipmill.policy.table import loads
from shipmill.store.cache import Cache, NoReads
from shipmill.store.files import NAME

from . import gate_command as gate
from . import items, questions, releases, reviews
from . import test_decide_cli as decide_cli
from . import threads as thread_texts
from .conftest import POLICY, copy_tree, no_auto_maintenance
from .gh_fakes import ARGS, without_include
from .moved_commands import answer, command
from .test_area_record import FakeReads

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "github-pr-triage" / "scripts" / "pr_gate.py"
BOT = "shipmill-demo[bot]"
BASE_SHA = "ba5e0123456789"
HEAD_SHA = "abcdef0123456789abcdef0123456789abcdef01"  # the PR's head, a full SHA as GitHub's headRefOid

DIRECTION = """\
# demo

## Mission

Ships demos.

## Users

- U-1: A maintainer

## Goals

- G-1: Ship
- G-3: Ship faster

## Non-goals

## Quality bar

- Q-1: Fail fast
"""

REVIEW = """\
# Review

## Passes

Bugs first.

## Protected areas

- `src/land.py`: it pushes tags
"""

PLAN = """\
Fixes #7

## Plan

- Serves: G-3
- Files: src/app.py, tests/test_app.py
- Order:
  1. the failing test
  2. the fix
- Proof: tests/test_app.py

## Tests

pytest
"""


def answer_gh(fake: dict[str, Any], args: list[str], sys: Any, print: Any) -> None:
    """The stand-in gh's answer to args over fake, run_gate's data: it prints what gh prints and
    ends a failure with sys.exit(message), as a gh that exits 1. The gate in-process passes its own
    sys and print (#2513); FAKE_GH, the script on PATH, runs this same text with the real ones"""
    files = re.compile(r"repos/(.+)/pulls/([0-9]+)/files[?]per_page=100")
    reviews = re.compile(r"repos/[^/]+/[^/]+/pulls/([0-9]+)/reviews[?]per_page=100")
    pulled = re.compile(r"repos/[^/]+/[^/]+/pulls/([0-9]+)/commits[?]per_page=100")
    compare = re.compile(r"repos/[^/]+/[^/]+/compare/([^/]+)")  # <base tip>...<head> (#1944)
    base = fake["base"]
    if args[:2] == ["pr", "view"]:
        print(json.dumps(fake[args[2]]))
    elif args[0] == "api" and any(a.endswith("/permission") for a in args):  # a relay's login (spec 055)
        login = [a for a in args if a.endswith("/permission")][0].split("/")[-2]
        if login not in fake["permissions"]:
            sys.exit("gh: Not Found (HTTP 404)")
        print(json.dumps({"permission": fake["permissions"][login], "user": {"login": login}}))
    elif args[0] == "api" and any(a.endswith("/status?per_page=100") for a in args):  # the base's statuses (D-75)
        statuses = base["statuses"]
        print(json.dumps({"sha": base["sha"], "total_count": len(statuses), "statuses": statuses}))
    elif args[0] == "api" and any(a.endswith("/check-runs?per_page=100&filter=all") for a in args):  # every attempt
        for run in base["check_runs"]:  # one object a line, as gh --jq .check_runs[] prints them
            print(json.dumps(run))
    elif args[0] == "api" and any(re.fullmatch(r"repos/.+/actions/runs/[0-9]+", a) for a in args):  # #1485
        run = [a for a in args if re.fullmatch(r"repos/.+/actions/runs/[0-9]+", a)][0].rsplit("/", 1)[1]
        print(json.dumps(base["runs"][run]))
    elif args[:2] == ["issue", "list"] and args[args.index("--label") + 1] == "shipmill-hold":  # spec 079
        print(json.dumps([{"number": n} for n in fake["holds"]]))
    elif args[:2] == ["issue", "list"]:  # the open incidents, by the label read from the config (#1481)
        print(json.dumps(fake["incidents"].get(args[args.index("--label") + 1], [])))
    elif args[0] == "api" and any(re.fullmatch(r"repos/.+/deployments", a) for a in args):  # newest first (#1481)
        environment = [a for a in args if a.startswith("environment=")][0].partition("=")[2]
        print(json.dumps(fake["deployments"].get(environment, [])[:1]))
    elif args[0] == "api" and any(compare.fullmatch(a) for a in args) and ".behind_by" in args:  # #1944
        basehead = [m for m in map(compare.fullmatch, args) if m][0].group(1)
        print(json.dumps(fake.get("behind", {}).get(basehead, 0)))  # as gh --jq .behind_by prints it
    elif args[0] == "api" and any(compare.fullmatch(a) for a in args):  # the files the base changed since (D-151)
        basehead = [m for m in map(compare.fullmatch, args) if m][0].group(1)
        print(json.dumps(fake.get("gained", {}).get(basehead, [])))  # as the gate's --jq prints them
    elif args[:2] == ["pr", "list"]:  # the open PRs into a base, a fork's among them (D-218, #3166)
        opened = fake.get("open", [])  # a fake without the key: no open PR
        if isinstance(opened, str) and opened.startswith("raw:"):  # what gh prints, as it prints it
            print(opened.removeprefix("raw:"))
            return
        print(json.dumps(opened.get(args[args.index("--base") + 1], []) if isinstance(opened, dict) else opened))
    elif args[0] == "api" and any("/actions/runs?head_sha=" in a for a in args):  # a fork's head's runs (D-218)
        sha = [a for a in args if "/actions/runs?head_sha=" in a][0].split("head_sha=")[1].split("&")[0]
        runs = fake.get("head_runs", {}).get(sha, ["success"])
        if "[.workflow_runs[].conclusion]" in args:  # one page's conclusions as one list (#3166)
            print(json.dumps(runs))
            return
        for run in runs if isinstance(runs, list) else [runs]:  # every page, one {conclusion} a line (#3258)
            print(json.dumps(run if isinstance(run, dict) else {"conclusion": run}))  # or a whole run (#3958)
    elif args[:2] == ["issue", "view"]:  # an issue a fork's PR closes, by its URL (D-218)
        print(json.dumps({"labels": fake.get("issue_labels", {}).get(args[2], [])}))
    elif args[:2] == ["pr", "diff"]:
        sys.exit("HTTP 406: Sorry, the diff exceeded the maximum number of files (300)")
    elif args[0] == "api" and any(pulled.fullmatch(a) for a in args):  # the commits of a PR (spec 118)
        number = [m for m in map(pulled.fullmatch, args) if m][0].group(1)
        for commit in fake[number]["commits"]:  # every page, one object a line, as gh --jq prints them
            message = commit["messageHeadline"] + ("\n\n" + commit["messageBody"] if commit["messageBody"] else "")
            print(json.dumps({"sha": commit["oid"], "message": message, "parents": commit.get("parents", 1)}))
    elif args[0] == "api" and any(reviews.fullmatch(a) for a in args):  # the review records (spec 055)
        number = [m for m in map(reviews.fullmatch, args) if m][0].group(1)
        for review in fake["reviews"][number]:  # every page, one object a line, as gh --jq .[] prints them
            print(json.dumps(review))
    elif args[0] == "api" and "--paginate" in args and args[args.index("--jq") + 1] == ".[]":
        listed = [m for m in map(files.fullmatch, args) if m]
        pr = fake[listed[0].group(2)]
        for path in pr["all_files"][: pr["listed"]]:  # every page, one object a line, as gh --jq prints them
            old = pr["renamed"].get(path)
            status = "renamed" if old else "added" if path in pr["added"] else "modified"
            # its patch (#1486): GitHub omits one past its size limit (None), and for a pure rename ("")
            patch = pr.get("patches", {}).get(path, "@@ -1 +1 @@\n-old\n+new")
            shown = {"changes": 0} if patch == "" else {"changes": 1} if patch is None else {"patch": patch}
            moved = {"previous_filename": old} if old else {}
            print(json.dumps({"filename": path, "status": status, **moved, **shown}))
    elif args[0] == "api" and "graphql" in args:  # a PR's thread and the issues named, as GitHub answers them
        query = [a for a in args if a.startswith("query=")][0]
        found: dict[str, Any] = {"nameWithOwner": fake["repo"]}
        errors: list[dict[str, Any]] = []
        states = re.findall(  # the states of the items a fork waits on, each in its own repo (#3385)
            r'(r[0-9]+): repository[(]owner: "([^"]+)", name: "([^"]+)"[)] [{] issueOrPullRequest[(]number: ([0-9]+)',
            query,
        )
        if states:
            given = fake.get("states", {})
            if "refused" in given:
                print(json.dumps({"data": None, "errors": [{"type": "INTERNAL"}]}))
                sys.exit("gh: Something went wrong")
            nodes = {alias: given.get(f"{owner}/{name}#{n}") for alias, owner, name, n in states}
            print(json.dumps({"data": {alias: {"issueOrPullRequest": node} for alias, node in nodes.items()}}))
            if None in nodes.values():  # the rest is answered beside the error, as GitHub does
                sys.exit("gh: Could not resolve to an issue or pull request")
            return
        named = re.search(r"pullRequest[(]number: ([0-9]+)[)]", query)
        if named:
            pull = fake["threads"][named.group(1)]
            if "closingIssuesReferences" not in pull:  # GitHub links its body's closing keywords outside code
                text = re.sub(r"(?ms)^[ \t]*(```|~~~).*?^[ \t]*\1", "", fake[named.group(1)].get("body") or "")
                said = re.findall(
                    r"(?i)\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?\s+#([0-9]+)\b", re.sub(r"`+[^`]*`+", "", text)
                )
                linked = [
                    {"number": int(n), "repository": {"nameWithOwner": fake["repo"]}} for n in dict.fromkeys(said)
                ]
                pull = {**pull, "closingIssuesReferences": {"nodes": linked}}
            found["pullRequest"] = pull
        for alias, issue in re.findall(r"(i[0-9]+): issueOrPullRequest[(]number: ([0-9]+)[)]", query):
            found[alias] = fake["issues"].get(issue)
            if found[alias] is None:
                errors.append({"type": "NOT_FOUND", "path": ["repository", alias], "message": "Could not resolve"})
        print(json.dumps({"data": {"repository": found}, **({"errors": errors} if errors else {})}))
        if errors:
            sys.exit("gh: Could not resolve to an issue or pull request")
    else:
        sys.exit("unexpected gh call: " + " ".join(args))


# the stand-in gh as a script on PATH, a format string of {python}: answer_gh's text run on the data
# and the calls file the environment names, recording each call as the in-process gh does
FAKE_GH = (
    """#!{python}
import json, os, re, sys
from typing import Any
fake = json.loads(open(os.environ["FAKE_GH_DATA"]).read())
args = """
    + ARGS
    + """
with open(os.environ["FAKE_GH_CALLS"], "a") as calls:
    calls.write(json.dumps({{"args": args, "GH_REPO": os.environ.get("GH_REPO")}}) + "\\n")
"""
    + inspect.getsource(answer_gh).replace("{", "{{").replace("}", "}}")
    + "answer_gh(fake, args, sys, print)\n"
)


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


# checkout()'s origin and clone by their files, built once per session (per xdist worker) and copied
# per test, as conftest's repo_template is (#2513)
CHECKOUTS: dict[tuple[tuple[str, str], ...], Path] = {}


def checkout(tmp_path: Path, files: dict[str, str]) -> Path:
    """A clone whose origin's default branch holds files; the clone's own tree may differ"""
    if (tmp_path / "origin").exists():
        raise FileExistsError(tmp_path / "origin")
    key = tuple(sorted(files.items()))
    if key not in CHECKOUTS:
        # the session's base folder, each test's tmp_path's parent
        template = tmp_path.parent / "pr-gate-checkouts" / str(len(CHECKOUTS))
        template.mkdir(parents=True)
        build_checkout(template, files)
        CHECKOUTS[key] = template
    copy_tree(CHECKOUTS[key], tmp_path)
    return tmp_path / "work"


def build_checkout(where: Path, files: dict[str, str]) -> None:
    """origin, whose main holds README.md and files, and work, its clone, under where"""
    origin = where / "origin"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    git(origin, "config", "user.email", "t@example.com")
    git(origin, "config", "user.name", "t")
    no_auto_maintenance(origin)
    (origin / "README.md").write_text("demo\n")
    for name, text in files.items():
        (origin / name).parent.mkdir(parents=True, exist_ok=True)
        (origin / name).write_text(text)
    git(origin, "add", "-A")
    git(origin, "commit", "-q", "-m", "base")
    git(where, "clone", "-q", str(origin), "work")
    no_auto_maintenance(where / "work")


# spec 118: the session that pushed a test PR's commits, and the one that recorded its review
AUTHOR = "author-1"
AUTHORED = f"Shipmill-Session: {AUTHOR}"
WRITER = "reviewer-2"


def pr(
    body: str = PLAN,
    login: str = "app/shipmill-demo",
    files: tuple[str, ...] = ("src/app.py",),
    changed: int | None = None,
    listed: int | None = None,
    renamed: dict[str, str] | None = None,
    draft: bool = False,
    added: tuple[str, ...] = (),
    commits: tuple[str, ...] | None = None,
    title: str = "Change the app",
    labels: tuple[str, ...] = (),
    patches: dict[str, str | None] | None = None,
) -> dict[str, Any]:
    """listed caps the files the files API returns (GitHub's stops at 3000); renamed maps a
    file's new path to its old one; the files API reads added's files `added`, the others
    `modified` (or `renamed`); commits are the PR's commit messages, each on its own commit
    (default: one session AUTHOR pushed for the App's, one naming no session for anyone else's,
    since a session's commit makes anyone's owe the review, #3956); patches, a file's patch as
    the files API lists it (None: omitted, "": a pure rename's none)"""
    if commits is None:
        commits = (f"Change the app\n\n{AUTHORED}",) if login == "app/shipmill-demo" else ("Change the app",)
    return {
        "title": title,
        "labels": [{"name": label} for label in labels],
        "commits": [
            {"oid": f"abc{i}234fff", "messageHeadline": m.split("\n", 1)[0], "messageBody": m.partition("\n")[2]}
            for i, m in enumerate(commits, start=1)
        ],
        "state": "OPEN",
        "isDraft": draft,
        "mergeable": "MERGEABLE",
        "baseRefName": "main",
        "headRefOid": HEAD_SHA,
        "statusCheckRollup": [{"name": "test", "status": "COMPLETED", "conclusion": "SUCCESS"}],
        "author": {"login": login, "is_bot": login.startswith("app/")},
        "body": body,
        "files": [{"path": f} for f in files[:100]],
        "changedFiles": len(files) if changed is None else changed,
        "all_files": list(files),
        "listed": len(files) if listed is None else listed,
        "renamed": renamed or {},
        "added": list(added),
        "patches": patches or {},
    }


def review(
    body: str = "",
    commit: str = HEAD_SHA,
    login: str = "romamo",
    state: str = "APPROVED",
    association: str = "OWNER",
    kind: str = "User",
) -> dict[str, Any]:
    """A pull request review as `GET repos/<o>/<r>/pulls/<n>/reviews` lists it"""
    return {
        "user": {"login": login, "type": kind},
        "author_association": association,
        "state": state,
        "body": body,
        "commit_id": commit,
    }


APPROVED = review()  # a trusted person's approval of the head: every test's PR is reviewed unless it says


def recorded(verdict: str, commit: str = HEAD_SHA, writer: str | None = WRITER) -> dict[str, Any]:
    """The App's review record, as `shipmill review record` posts it (spec 055), by session writer
    (spec 118; None: a record written before it, naming none)"""
    return review(reviews.body(verdict, writer=writer), commit, BOT, "COMMENTED", "NONE", "Bot")


OPENED = "2026-11-01T10:00:00Z"  # when a test's PR opened


APP_AUTHOR = {"login": "shipmill-demo", "__typename": "Bot"}  # the App, as GraphQL spells it


def thread(
    *comments: dict[str, Any],
    pushes: tuple[dict[str, Any], ...] = (),
    created: str = OPENED,
    whole: bool = True,
    author: dict[str, Any] | None = APP_AUTHOR,
    association: str = "NONE",
) -> dict[str, Any]:
    """A pull request's or an issue's thread as GraphQL answers it: who opened it, its comments,
    oldest first, and a pull request's force-pushes; whole False says older comments went unread"""
    return {
        "__typename": "Issue",
        "state": "OPEN",
        "body": "",
        "author": author,
        "authorAssociation": association,
        "createdAt": created,
        "comments": {"pageInfo": {"hasPreviousPage": not whole}, "nodes": list(comments)},
        "timelineItems": {"pageInfo": {"hasPreviousPage": False}, "nodes": list(pushes)},
        "repository": {"nameWithOwner": "demo/app"},  # PULL_FACT_FIELDS: the repo its markers name
    }


def body_read(created: str = OPENED, **keys: Any) -> dict[str, Any]:
    """S-160-22: the App's readings comment that reads the pull request's body, created at
    created, as holding keys (none: nothing), so a trusted person's body owes no reading"""
    body = thread_texts.reading(None, created, repo="demo/app", **keys)
    return {**comment(body, created, "shipmill-demo", "NONE", True), "databaseId": 9001}


def read_by_hand(created: str = OPENED, **keys: Any) -> dict[str, Any]:
    """body_read written by the maintainer's own account, as shipmill writes where no App is set
    (D-16), so a gate run without --bot-login reads it"""
    body = thread_texts.reading(None, created, repo="demo/app", **keys)
    by = {"author": {"login": "romamo", "__typename": "User"}, "authorAssociation": "OWNER"}
    return {**by, "body": body, "createdAt": created, "databaseId": 9002}


def typed_read(node: dict[str, Any], by: str) -> dict[str, Any]:
    """node with each person's typed comment read as `threads.typed` reads it, by by
    (threads.read_typed); node as it is with no comments"""
    if not (node.get("comments") or {}).get("nodes"):
        return node
    return thread_texts.read_typed(node, by, repo="demo/app")


def run_gate(
    tmp_path: Path,
    work: Path | None,
    prs: dict[int, dict[str, Any]],
    *args: str,
    issues: dict[int, dict[str, Any]] | None = None,
    base: dict[str, Any] | None = None,
    threads: dict[int, dict[str, Any]] | None = None,
    permissions: dict[str, str] | None = None,
    reviews: dict[int, list[dict[str, Any]]] | None = None,
    holds: tuple[int, ...] = (),
    deployments: dict[str, list[dict[str, Any]]] | None = None,
    incidents: dict[str, list[dict[str, Any]]] | None = None,
    behind: dict[str, Any] | None = None,
    gained: dict[str, Any] | None = None,
    open_prs: Any = None,
    others: dict[int, dict[str, Any]] | None = None,
    head_runs: dict[str, Any] | None = None,
    issue_labels: dict[str, list[dict[str, str]]] | None = None,
    states: dict[str, dict[str, Any]] | None = None,
    process: bool = False,
) -> subprocess.CompletedProcess[str]:
    """The gate with --checkout work, or, for None, run in a folder outside any checkout; issues
    are what GitHub's GraphQL answers for the repo demo/app's numbers; base, the base branch head's
    sha, statuses, and check_runs (default: a head with no checks); threads, each PR's comments
    and force-pushes as GraphQL answers them (default: none of either); permissions, each login's
    permission on the repo (any other login's read is a 404); reviews, each PR's reviews as the
    REST API lists them (default: a trusted person's approval of HEAD_SHA, spec 055); holds, the
    open shipmill-hold issues' numbers (spec 079); deployments, each environment's deployments,
    newest first; incidents, the open issues each label lists (#1481). The gate runs in-process
    with answer_gh as its gh (#2513); process runs pr_gate.py as a process with FAKE_GH on PATH"""
    fakes = tmp_path / "fakes"
    fakes.mkdir(exist_ok=True)
    if process:
        gh = fakes / "gh"
        gh.write_text(FAKE_GH.format(python=sys.executable), encoding="utf-8")
        gh.chmod(0o700)
    data = tmp_path / "gh.json"
    reader = args[args.index("--bot-login") + 1] if "--bot-login" in args else "romamo"
    fake: dict[str, Any] = {
        **{str(n): p for n, p in (others or {}).items()},  # PRs gh pr view answers, not judged (#3166)
        **{str(n): p for n, p in prs.items()},
        "repo": "demo/app",
        # each person's comment read as a session reads it (spec 160 section 3): by the App where
        # the gate runs with --bot-login, else by the maintainer (D-16)
        "issues": {str(n): typed_read(i, reader) for n, i in (issues or {}).items()},
        "base": {"sha": BASE_SHA, "statuses": [], "check_runs": [], **(base or {})},
        # a fork's PR in others is judged too, to read whether it could land itself (D-218)
        "threads": {str(n): typed_read((threads or {}).get(n, thread()), reader) for n in {**(others or {}), **prs}},
        "permissions": permissions or {},
        "reviews": {str(n): (reviews or {}).get(n, [APPROVED]) for n in {**(others or {}), **prs}},
        "holds": list(holds),
        "deployments": deployments or {},
        "incidents": incidents or {},
        # GitHub's compare of the base's tip with a head, by `<tip>...<head>`: the tip's commits the
        # head lacks (default 0: every head contains the tip, #1944)
        "behind": behind or {},
        # GitHub's compare of a head with the base's tip, by `<head>...<tip>`: each file the base
        # changed since their merge base, [path, old path or None, a spec's patch or None] (default
        # none, D-151, #2406)
        "gained": gained or {},
        # gh pr list's open PRs into the base, each {number, isCrossRepository, isDraft} (default
        # none, D-218, #3166)
        "open": [] if open_prs is None else open_prs,
        # each fork head's pull_request runs' conclusions (default one success: approved, D-218),
        # and each closing issue's labels by its URL (default none)
        "head_runs": head_runs or {},
        "issue_labels": issue_labels or {},
        # the state of each item a fork waits on, by owner/repo#N (default: GitHub gives no node, #3385)
        "states": states or {},
    }
    text = json.dumps(fake)
    data.write_text(text, encoding="utf-8")
    env = {
        **os.environ,
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "XDG_STATE_HOME": str(tmp_path / "host-state"),  # the test's own host state (spec 155)
        "FAKE_GH_DATA": str(data),
        "FAKE_GH_CALLS": str(tmp_path / "gh-calls"),
        "GIT_CEILING_DIRECTORIES": str(tmp_path),  # so no checkout above tmp_path counts
    }
    where = ["--checkout", str(work)] if work is not None else []
    cwd = work if work is not None else tmp_path / "outside"
    cwd.mkdir(exist_ok=True)
    argv = [*map(str, prs), *where, *args]
    if process:
        cmd = [sys.executable, str(SCRIPT), *argv]
        return subprocess.run(cmd, capture_output=True, text=True, check=False, env=env, cwd=cwd)
    return gate_in_process(argv, in_process(json.loads(text), tmp_path / "gh-calls", env, cwd), env, cwd)


def gate_in_process(
    argv: list[str], execute: Execute, env: dict[str, str], cwd: Path, pause: Callable[[float], None] = time.sleep
) -> subprocess.CompletedProcess[str]:
    """pr_gate.main on argv with execute as its gh, in cwd and with env as os.environ, read as the
    process's exit code, stdout and stderr; pause, its wait before a transient read's rerun
    (default: the real sleep, #3141)"""
    out, err = io.StringIO(), io.StringIO()
    try:
        with environ(env):  # the gate's own subprocesses (git) get env, as the process does
            code = gate.main(argv, execute=execute, cwd=str(cwd), out=out, err=err, pause=pause)
    except SystemExit as exited:  # a failed gh read exits 1 with its message, argparse 2 (#2513)
        code = exited.code if isinstance(exited.code, int) else 1 if exited.code is not None else 0
        if isinstance(exited.code, str):
            err.write(exited.code + "\n")
    return subprocess.CompletedProcess([str(SCRIPT), *argv], code, out.getvalue(), err.getvalue())


@contextmanager
def environ(env: dict[str, str]) -> Iterator[None]:
    """os.environ as env for the block, restored exactly however the block ends (SystemExit too):
    within one xdist worker the tests run serially, and each worker is its own process (#2513)"""
    saved = dict(os.environ)
    os.environ.clear()
    os.environ.update(env)
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


class GhExit(Exception):
    """The in-process gh's exit with a message: gh failed, exit 1"""


class GhSys:
    """The sys answer_gh's in-process run calls: its exit ends the call"""

    @staticmethod
    def exit(message: str) -> NoReturn:
        raise GhExit(message)


Execute = Callable[[list[str], dict[str, str] | None], subprocess.CompletedProcess[str]]


def in_process(
    fake: dict[str, Any],
    calls: Path,
    env: dict[str, str],
    cwd: Path,
    answer: Callable[[dict[str, Any], list[str], Any, Any], None] = answer_gh,
) -> Execute:
    """pr_gate.main's execute: gh answered by answer (default answer_gh) over fake, each call
    recorded in calls as FAKE_GH records it; any other command (a stand-in uvx under fakes) run as a
    process found on env's PATH, with env and in cwd, as the gate run as a process runs it"""

    def execute(cmd: list[str], given: dict[str, str] | None) -> subprocess.CompletedProcess[str]:
        if os.path.basename(cmd[0]) == "gh":
            args = without_include(cmd[1:])
            with calls.open("a", encoding="utf-8") as recorded:
                recorded.write(json.dumps({"args": args, "GH_REPO": (given or env).get("GH_REPO")}) + "\n")
            printed: list[str] = []
            try:
                answer(fake, args, GhSys, lambda line: printed.append(f"{line}\n"))
            except GhExit as failed:
                return subprocess.CompletedProcess(cmd, 1, "".join(printed), f"{failed}\n")
            return subprocess.CompletedProcess(cmd, 0, "".join(printed), "")
        found = shutil.which(cmd[0], path=env["PATH"])
        if found is None:
            raise FileNotFoundError(f"{cmd[0]} is not on {env['PATH']}")
        return subprocess.run([found, *cmd[1:]], capture_output=True, text=True, check=False, env=given or env, cwd=cwd)

    return execute


MAIN_READY = f"#7 READY state=OPEN mergeable=MERGEABLE base=main head={HEAD_SHA} checks=1 green=1 pending=0 failed=0\n"


# #1017: the verdict line's head= is the full head the gate judged, for `--match-head-commit`


@pytest.mark.parametrize("draft", [False, True])
def test_1017_the_verdict_line_prints_the_full_head_it_judged(tmp_path: Path, draft: bool) -> None:
    """`shipmill gh pr merge` refuses a short --match-head-commit (S-030-24), so the lander passes
    the verdict's head= as it is: all 40 characters of the headRefOid the gate read"""
    head = "0123456789abcdef0123456789abcdef01234567"
    proc = run_gate(tmp_path, None, {7: {**pr(body="Fixes #7", login="amy", draft=draft), "headRefOid": head}})
    fields = dict(f.split("=", 1) for f in proc.stdout.splitlines()[0].split()[2:])
    assert len(fields["head"]) == 40 and fields["head"] == head, proc.stdout + proc.stderr


@pytest.fixture
def directed(tmp_path: Path) -> Path:
    return checkout(tmp_path, {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW})


# #2513: these tests run the gate in-process; a few cases run pr_gate.py as a process too, with
# FAKE_GH on PATH, and must read the same: its exit code, what it prints, and the gh calls it makes

WAITING = {**pr(), "statusCheckRollup": [{"name": "test", "status": "IN_PROGRESS", "conclusion": None}]}
END_TO_END: dict[str, tuple[bool, dict[int, dict[str, Any]], tuple[str, ...], int]] = {
    "ready": (True, {7: pr()}, ("--bot-login", BOT), gate.READY),
    "refused": (True, {7: pr(body="none")}, ("--bot-login", BOT), gate.REFUSED),
    "wait": (False, {7: WAITING}, ("--bot-login", BOT, "--wait", "--interval", "1", "--timeout", "1"), gate.PENDING),
    "outside a checkout": (False, {7: pr(body="Fixes #7", login="amy")}, (), gate.READY),
}


@pytest.mark.parametrize("case", list(END_TO_END))
def test_2513_the_gate_in_process_reads_as_the_script_run_as_a_process(tmp_path: Path, case: str) -> None:
    inside, prs, args, code = END_TO_END[case]
    runs = []
    for process in (True, False):
        here = tmp_path / ("process" if process else "in-process")
        here.mkdir()
        work = checkout(here, {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW}) if inside else None
        proc = run_gate(here, work, prs, *args, "--json", process=process)
        calls = gh_calls(here)
        if "--wait" in args:  # how many passes fit in its timeout is the clock's: each pass reads the same
            calls = [call for at, call in enumerate(calls) if call not in calls[:at]]
        runs.append((proc.returncode, proc.stdout, proc.stderr, calls))
    assert runs[0][0] == code, runs[0]
    assert runs[1] == runs[0]


# S-024-7: the plan of an agent's pull request


def test_s024_7_an_agents_pr_with_a_valid_plan_is_ready(tmp_path: Path, directed: Path) -> None:
    proc = run_gate(tmp_path, directed, {7: pr()}, "--bot-login", BOT)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.startswith("#7 READY state=OPEN")


def test_s024_7_a_fix_serving_the_quality_bar_is_ready(tmp_path: Path, directed: Path) -> None:
    """github-issue-resolve's template writes `- Serves: quality bar` for a fix, without backticks"""
    proc = run_gate(tmp_path, directed, {7: pr(body=PLAN.replace("G-3", "quality bar"))}, "--bot-login", BOT)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_a_fix_serving_a_listed_quality_bar_id_is_ready(tmp_path: Path, directed: Path) -> None:
    """#1016: `Serves:` names the Quality bar's ids too, alone or in `quality bar (...)`"""
    for serves in ("Q-1", "quality bar (Q-1)"):
        proc = run_gate(tmp_path, directed, {7: pr(body=PLAN.replace("G-3", serves))}, "--bot-login", BOT)
        assert proc.returncode == 0, proc.stdout + proc.stderr


def test_s171_12_changed_a_direction_product_check_refuses_stops_the_gate(tmp_path: Path) -> None:
    """a missing section, here the quality bar's, listed no id of it until the gate read through
    `policy.direction`; now each break stops the gate, as `product check` refuses it"""
    barless = DIRECTION.replace("## Quality bar\n\n- Q-1: Fail fast\n", "")
    work = checkout(tmp_path, {"docs/product.md": barless})
    proc = run_gate(tmp_path, work, {7: pr()}, "--bot-login", BOT)
    assert (proc.returncode, proc.stdout) == (2, ""), proc.stderr
    assert proc.stderr.startswith("pr_gate: docs/product.md:17: missing `## Quality bar`"), proc.stderr
    assert proc.stderr.endswith(
        "; the maintainer merges the fix by hand, since the gate passes no pull request until the default "
        "branch holds it\n"
    ), proc.stderr


def test_s024_7_an_agents_pr_without_a_plan_is_refused(tmp_path: Path, directed: Path) -> None:
    proc = run_gate(tmp_path, directed, {7: pr(body="Fixes #7\n\nPlan: tests first\n")}, "--bot-login", BOT)
    assert proc.returncode == gate.REFUSED == 6
    assert proc.stdout.splitlines()[0].startswith("#7 REFUSED state=OPEN")
    assert "  refused: no `## Plan` section" in proc.stdout


def test_s024_7_a_serves_naming_an_unknown_id_is_refused(tmp_path: Path, directed: Path) -> None:
    proc = run_gate(tmp_path, directed, {7: pr(body=PLAN.replace("G-3", "G-2"))}, "--bot-login", BOT)
    assert proc.returncode == 6
    assert "  refused: `Serves:` names G-2, which docs/product.md doesn't list" in proc.stdout


# S-076-14: the plan's optional `Kind:` and `Tests changed:` lines are not read
KIND_LINES = (
    "- Kind: fix\n- Tests changed: `tests/test_app.py`: the helper it imported was renamed;"
    " `tests/test_b.py`: its fixture moved\n"
)


@pytest.mark.parametrize("kind", ["fix", "refactor"])
@pytest.mark.parametrize("serves", ["G-3", "quality bar", "G-2", ""])
def test_s076_14_kind_and_tests_changed_lines_leave_the_plans_problems_as_they_are(kind: str, serves: str) -> None:
    body = PLAN.replace("- Serves: G-3", f"- Serves: {serves}")
    extended = body.replace("- Proof: tests/test_app.py\n", "- Proof: tests/test_app.py\n" + KIND_LINES)
    extended = extended.replace("Kind: fix", f"Kind: {kind}")
    assert extended != body
    ids = frozenset({"G-1", "G-3"})
    assert plan_problems(extended, ids) == plan_problems(body, ids)
    assert (plan_problems(extended, ids) == []) == (serves in ("G-3", "quality bar"))


@pytest.mark.parametrize("serves", ["G-3", "G-2"])
def test_s076_14_the_gates_verdict_is_the_same_with_and_without_the_lines(
    tmp_path: Path, directed: Path, serves: str
) -> None:
    body = PLAN.replace("G-3", serves)
    extended = body.replace("- Proof: tests/test_app.py\n", "- Proof: tests/test_app.py\n" + KIND_LINES)
    plain = run_gate(tmp_path, directed, {7: pr(body=body)}, "--bot-login", BOT)
    kinded = run_gate(tmp_path, directed, {7: pr(body=extended)}, "--bot-login", BOT)
    assert (kinded.returncode, kinded.stdout) == (plain.returncode, plain.stdout)
    assert plain.returncode == (0 if serves == "G-3" else gate.REFUSED)


def test_s024_7_a_moved_goals_section_lists_its_ids(tmp_path: Path) -> None:
    moved = DIRECTION.replace("- G-1: Ship\n- G-3: Ship faster\n", "See [Goals](product/goals.md).\n")
    goals = "## Goals\n\n- G-1: Ship\n- G-3: Ship faster\n"
    work = checkout(tmp_path, {"docs/product.md": moved, "docs/product/goals.md": goals})
    assert run_gate(tmp_path, work, {7: pr()}, "--bot-login", BOT).returncode == 0
    refused = run_gate(tmp_path, work, {7: pr(body=PLAN.replace("G-3", "G-4"))}, "--bot-login", BOT)
    assert refused.returncode == 6, refused.stdout


MEASURED = DIRECTION.replace(
    "- G-1: Ship\n- G-3: Ship faster\n",
    "- G-1: Ship\n  measure: deploy_frequency >= 5/week\n- G-3: Ship faster\n  measure: lead_time_median < 2.5d\n",
)


def ids_of(files: dict[str, str]) -> frozenset[str]:
    ids: frozenset[str] = direction_ids(files.get)
    return ids


def test_s027_6_the_gate_reads_the_goal_ids_of_a_direction_whose_goals_carry_measures(tmp_path: Path) -> None:
    expected = {"U-1", "G-1", "G-3", "Q-1"}
    assert ids_of({"docs/product.md": MEASURED}) == expected
    moved = DIRECTION.replace("- G-1: Ship\n- G-3: Ship faster\n", "See [Goals](product/goals.md).\n")
    goals = "## Goals\n\n- G-1: Ship\n  measure: human_touch <= 20%\n- G-3: Ship faster\n"
    assert ids_of({"docs/product.md": moved, "docs/product/goals.md": goals}) == expected
    work = checkout(tmp_path, {"docs/product.md": MEASURED})
    proc = run_gate(tmp_path, work, {7: pr()}, "--bot-login", BOT)
    assert proc.returncode == 0, proc.stdout + proc.stderr


SERVED = MEASURED.replace(">= 5/week\n", ">= 5/week\n  serves: G-3\n").replace(
    "- G-3: Ship faster\n  measure: lead_time_median < 2.5d\n", "- G-3: Ship faster\n"
)


def test_s071_11_the_gate_reads_the_ids_of_a_direction_whose_goals_carry_serves_lines() -> None:
    assert "  serves: G-3\n" in SERVED
    assert ids_of({"docs/product.md": SERVED}) == ids_of({"docs/product.md": MEASURED}) == {"U-1", "G-1", "G-3", "Q-1"}
    moved = DIRECTION.replace("- G-1: Ship\n- G-3: Ship faster\n", "See [Goals](product/goals.md).\n")
    goals = "## Goals\n\n- G-1: Ship\n  measure: human_touch <= 20%\n  serves: G-3\n- G-3: Ship faster\n"
    assert ids_of({"docs/product.md": moved, "docs/product/goals.md": goals}) == {"U-1", "G-1", "G-3", "Q-1"}
    misplaced = SERVED.replace("  serves: G-3\n", "  serves: G-3\n  serves: G-3\n")
    with pytest.raises(GateError, match=r"^docs/product.md:16: "):  # a second one still stops it
        ids_of({"docs/product.md": misplaced})


@pytest.mark.parametrize(
    ("text", "line"),
    [
        pytest.param(
            MEASURED.replace("- U-1: A maintainer\n", "- U-1: A maintainer\n  measure: human_touch < 5%\n"),
            10,
            id="under a user",
        ),
        pytest.param(
            MEASURED.replace("- Q-1: Fail fast\n", "- Q-1: Fail fast\n  measure: human_touch < 5%\n"),
            23,
            id="under the quality bar",
        ),
        pytest.param(MEASURED.replace("- G-1: Ship\n", "- G-1: Ship\n\n"), 15, id="after a blank line"),
        pytest.param(
            MEASURED.replace("  measure: deploy_frequency >= 5/week\n", "  measure: a\n  measure: b\n"),
            15,
            id="a second measure",
        ),
        pytest.param(
            MEASURED.replace("- G-3: Ship faster\n", "- G-3: Ship faster\n  wrapped text\n"),
            16,
            id="another indented line",
        ),
        pytest.param(MEASURED.replace("  measure: deploy", "   measure: deploy"), 14, id="indented by three"),
    ],
)
def test_s027_6_the_gate_still_stops_on_any_other_non_item_line(text: str, line: int) -> None:
    with pytest.raises(GateError, match=rf"^(?:.*; )?docs/product.md:{line}: .*; `.* product check` lists each; .*$"):
        ids_of({"docs/product.md": text})


def test_s024_7_a_person_s_pr_is_never_refused_for_its_plan(tmp_path: Path, directed: Path) -> None:
    proc = run_gate(tmp_path, directed, {7: pr(body="Fixes #7", login="amy")}, "--bot-login", BOT)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert run_gate(tmp_path, directed, {7: pr(body="Fixes #7", login="amy")}).returncode == 0


def test_s024_7_agent_marks_every_named_pr_as_an_agents(tmp_path: Path, directed: Path) -> None:
    proc = run_gate(tmp_path, directed, {7: pr(body="Fixes #7", login="amy")}, "--agent")
    assert proc.returncode == 6


def test_s024_7_without_a_direction_the_plan_is_not_checked(tmp_path: Path) -> None:
    work = checkout(tmp_path, {})
    proc = run_gate(tmp_path, work, {7: pr(body="Fixes #7")}, "--bot-login", BOT)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout == MAIN_READY


def test_a_base_with_neither_file_gates_as_before_spec_024(tmp_path: Path) -> None:
    """No direction and no REVIEW.md: a PR editing docs/product.md isn't asked about either"""
    work = checkout(tmp_path, {})
    proc = run_gate(tmp_path, work, {7: pr(body="Fixes #7", files=("docs/product.md",))}, "--agent")
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


def test_outside_a_checkout_the_gate_is_as_before_spec_024(tmp_path: Path) -> None:
    proc = run_gate(tmp_path, None, {7: pr(body="Fixes #7", files=("src/land.py",))}, "--agent")
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


# S-032-14: a downstream check is read like any check


def downstream(status: str, conclusion: str | None, name: str = "downstream: acme/app") -> dict[str, Any]:
    return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": conclusion}


def with_checks(*extra: dict[str, Any]) -> dict[str, Any]:
    data = pr(body="Fixes #7", login="amy")
    data["statusCheckRollup"] = [*data["statusCheckRollup"], *extra]
    return data


@pytest.mark.parametrize("conclusion", ["FAILURE", "TIMED_OUT", "ACTION_REQUIRED"])
def test_s032_14_a_failing_downstream_check_fails_the_gate(tmp_path: Path, conclusion: str) -> None:
    proc = run_gate(tmp_path, None, {7: with_checks(downstream("COMPLETED", conclusion))})
    assert proc.returncode == gate.FAILED == 1, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[0].startswith("#7 FAILED ")
    assert proc.stdout.splitlines()[0].endswith(" checks=2 green=1 pending=0 failed=1")
    assert f"  failed: downstream: acme/app ({conclusion})" in proc.stdout.splitlines()


def test_s032_14_a_running_downstream_check_keeps_the_gate_pending(tmp_path: Path) -> None:
    proc = run_gate(tmp_path, None, {7: with_checks(downstream("IN_PROGRESS", None))})
    assert proc.returncode == gate.PENDING == 3, proc.stdout + proc.stderr
    assert proc.stdout.splitlines() == [
        f"#7 PENDING state=OPEN mergeable=MERGEABLE base=main head={HEAD_SHA} checks=2 green=1 pending=1 failed=0",
        "  pending: downstream: acme/app (running)",
    ]


# #1014: a pending check's line says whether it waits for a runner or runs


def test_a_pending_checks_line_says_queued_or_running_since_its_start(tmp_path: Path) -> None:
    rollup = with_rollup(
        run_of(None, "2026-11-08T09:07:41Z", name="test"),
        {**downstream("QUEUED", None, "lint"), "startedAt": "0001-01-01T00:00:00Z"},
        {"__typename": "StatusContext", "context": "ci/legacy", "state": "PENDING"},
    )
    proc = run_gate(tmp_path, None, {7: rollup})
    assert proc.returncode == gate.PENDING, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [
        "  pending: test (running since 09:07 UTC)",
        "  pending: lint (queued)",
        "  pending: ci/legacy (pending)",
    ]


# #1776: a PR whose head ran no checks says so, so PENDING doesn't read as CI still running


def test_1776_a_pr_with_no_checks_says_none_ran_on_its_head(tmp_path: Path) -> None:
    proc = run_gate(tmp_path, None, {7: with_rollup()})
    assert proc.returncode == gate.PENDING == 3, proc.stdout + proc.stderr
    assert proc.stdout.splitlines() == [
        f"#7 PENDING state=OPEN mergeable=MERGEABLE base=main head={HEAD_SHA} checks=0 green=0 pending=0 failed=0",
        f"  no checks: none ran on {HEAD_SHA[:7]}; a repository that runs no CI on pull requests stays PENDING",
    ]


def test_1776_a_pending_check_prints_no_no_checks_line(tmp_path: Path) -> None:
    proc = run_gate(tmp_path, None, {7: with_rollup(downstream("IN_PROGRESS", None, "test"))})
    assert proc.returncode == gate.PENDING, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == ["  pending: test (running)"]


def test_s032_14_neutral_and_success_downstream_checks_are_green(tmp_path: Path) -> None:
    checks = (downstream("COMPLETED", "NEUTRAL"), downstream("COMPLETED", "SUCCESS", "downstream: acme/cli"))
    proc = run_gate(tmp_path, None, {7: with_checks(*checks)})
    assert (proc.returncode, proc.stderr) == (0, "")
    assert proc.stdout == MAIN_READY.replace("checks=1 green=1", "checks=3 green=3")


# #962: a check run twice on one head (a PR closed and reopened) counts once, its newest run


def run_of(conclusion: str | None, started: str | None, workflow: str = "CI", name: str = "test") -> dict[str, Any]:
    status = "IN_PROGRESS" if conclusion is None else "COMPLETED"
    run = {"__typename": "CheckRun", "workflowName": workflow, "name": name, "status": status, "conclusion": conclusion}
    return {**run, "startedAt": started} if started is not None else run


def with_rollup(*entries: dict[str, Any]) -> dict[str, Any]:
    data = pr(body="Fixes #7", login="amy")
    data["statusCheckRollup"] = list(entries)
    return data


def test_an_older_failure_and_a_newer_success_of_one_check_read_ready(tmp_path: Path) -> None:
    rollup = with_rollup(run_of("FAILURE", "2026-11-08T08:00:00Z"), run_of("SUCCESS", "2026-11-08T09:00:00Z"))
    proc = run_gate(tmp_path, None, {7: rollup})
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


def test_an_older_success_and_a_newer_failure_of_one_check_read_failed(tmp_path: Path) -> None:
    """The newest run wins by its start, not by where the rollup lists it"""
    rollup = with_rollup(run_of("FAILURE", "2026-11-08T09:00:00Z"), run_of("SUCCESS", "2026-11-08T08:00:00Z"))
    proc = run_gate(tmp_path, None, {7: rollup})
    assert proc.returncode == gate.FAILED, proc.stdout + proc.stderr
    assert proc.stdout.splitlines() == [
        f"#7 FAILED state=OPEN mergeable=MERGEABLE base=main head={HEAD_SHA} checks=1 green=0 pending=0 failed=1",
        "  failed: test (FAILURE)",
    ]


def test_a_newer_run_in_flight_keeps_the_check_pending(tmp_path: Path) -> None:
    """A re-run not started yet has no start (gh's zero time), so the later entry wins"""
    for started in ("0001-01-01T00:00:00Z", None):
        rollup = with_rollup(run_of("SUCCESS", "2026-11-08T08:00:00Z"), run_of(None, started))
        proc = run_gate(tmp_path, None, {7: rollup})
        assert proc.returncode == gate.PENDING, proc.stdout + proc.stderr
        assert proc.stdout.splitlines()[0].endswith(" checks=1 green=0 pending=1 failed=0")


def test_a_run_in_flight_listed_before_an_older_pass_keeps_the_check_pending() -> None:
    """The rollup's order is not the runs' order: a run not started yet still wins"""
    for started in ("0001-01-01T00:00:00Z", None):
        checks = newest_checks(rollup_entries([run_of(None, started), run_of("SUCCESS", "2026-11-08T08:00:00Z")]))
        assert checks == (Check("test", False, "", "running"),)


def test_a_start_with_a_fraction_of_any_length_is_read() -> None:
    """Python 3.10's fromisoformat takes neither Z nor a fraction other than 3 or 6 digits"""
    for older, newer in (
        ("2026-11-08T07:37:15.12Z", "2026-11-08T07:37:15.123Z"),
        ("2026-11-08T07:37:15.1234567Z", "2026-11-08T07:37:16Z"),
        ("2026-11-08T08:37:15+01:00", "2026-11-08T07:37:15.5Z"),
    ):
        checks = newest_checks(rollup_entries([run_of("SUCCESS", newer), run_of("FAILURE", older)]))
        assert checks == (Check("test", True, "SUCCESS"),), (older, newer)


def test_two_workflows_with_one_job_name_stay_two_checks(tmp_path: Path) -> None:
    rollup = with_rollup(
        run_of("SUCCESS", "2026-11-08T09:00:00Z", workflow="CI"),
        run_of("FAILURE", "2026-11-08T08:00:00Z", workflow="Downstream"),
    )
    proc = run_gate(tmp_path, None, {7: rollup})
    assert proc.returncode == gate.FAILED, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[0].endswith(" checks=2 green=1 pending=0 failed=1")


def test_a_status_context_counts_its_newest_state() -> None:
    started = "2026-11-08T08:00:00Z"
    older = {"__typename": "StatusContext", "context": "ci/lint", "state": "FAILURE", "startedAt": started}
    newer = {**older, "state": "SUCCESS", "startedAt": "2026-11-08T09:00:00Z"}
    assert newest_checks(rollup_entries([newer, older])) == (Check("ci/lint", True, "SUCCESS"),)


def test_a_malformed_start_stops_the_gate() -> None:
    with pytest.raises(GateError, match="startedAt"):
        newest_checks(rollup_entries([run_of("SUCCESS", "yesterday")]))


# D-75 (#963): no pull request lands on a red default branch, save the one that repairs it

RUN_URL = "https://github.com/demo/app/actions/runs/900"


def base_run(
    conclusion: str | None,
    status: str = "completed",
    name: str = "test",
    run: int = 900,
    job: int = 901,
    started: str | None = "2026-11-08T08:00:00Z",
) -> dict[str, Any]:
    """A check run on the base head as the check-runs API lists it; an Actions job's check run id is its job id"""
    url = f"https://github.com/demo/app/actions/runs/{run}/job/{job}"
    return {
        "id": job,
        "name": name,
        "status": status,
        "conclusion": conclusion,
        "started_at": started,
        "html_url": url,
        "details_url": url,
        "check_suite": {"id": run + 7},
    }


RED = "  base: red: test failed on main@ba5e012"
REPAIRS = "  base: repairs: test failed on main@ba5e012"


def test_963_a_green_pr_on_a_red_base_fails(tmp_path: Path) -> None:
    proc = run_gate(tmp_path, None, {7: pr(body="Fixes #7", login="amy")}, base={"check_runs": [base_run("failure")]})
    assert proc.returncode == gate.FAILED == 1, proc.stdout + proc.stderr
    assert proc.stdout.splitlines() == [MAIN_READY.replace("READY", "FAILED").rstrip("\n"), RED]
    assert calls_of(tmp_path) == [
        "pr view",
        *THREAD_READ,
        *CLOSERS_READ,
        *BASE_READS,
    ]  # Fixes #7 names an issue


@pytest.mark.parametrize(
    "runs",
    [
        pytest.param([base_run("success")], id="a green base"),
        pytest.param([base_run(None, "in_progress")], id="a base check still running"),
        pytest.param([base_run(None, "queued", started=None)], id="a base check queued"),
        pytest.param([base_run("cancelled"), base_run("skipped", name="lint", job=902)], id="cancelled and skipped"),
        pytest.param([base_run("neutral")], id="neutral"),
        pytest.param(
            [base_run("failure"), base_run("success", job=905, started="2026-11-08T09:00:00Z")], id="a green rerun"
        ),
    ],
)
def test_963_a_base_that_is_not_red_keeps_the_verdict(tmp_path: Path, runs: list[dict[str, Any]]) -> None:
    proc = run_gate(tmp_path, None, {7: pr(body="Fixes #7", login="amy")}, base={"check_runs": runs})
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


@pytest.mark.parametrize("conclusion", ["failure", "timed_out", "action_required"])
def test_963_each_failed_conclusion_on_the_base_is_red(tmp_path: Path, conclusion: str) -> None:
    proc = run_gate(tmp_path, None, {7: pr(body="Fixes #7", login="amy")}, base={"check_runs": [base_run(conclusion)]})
    assert proc.returncode == 1 and RED in proc.stdout.splitlines(), proc.stdout + proc.stderr


def repairing(url: str) -> dict[int, dict[str, Any]]:
    """#7's thread, its body read as repairing url (`read repairs=`, spec 160)"""
    return {7: thread(read_by_hand(repairs=url))}


@pytest.mark.parametrize(
    "url",
    [
        pytest.param(RUN_URL, id="the run"),
        pytest.param(f"{RUN_URL}/attempts/1", id="an attempt of the run"),
        pytest.param(f"{RUN_URL}/job/901", id="the job"),
        pytest.param("https://github.com/demo/app/runs/901", id="the check run"),
    ],
)
def test_963_the_pr_whose_reading_names_the_failed_run_passes(tmp_path: Path, url: str) -> None:
    data = pr(body=f"Repairs: {url}\n\nFixes #7", login="amy")
    proc = run_gate(tmp_path, None, {7: data}, base={"check_runs": [base_run("failure")]}, threads=repairing(url))
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY + REPAIRS + "\n", "")


@pytest.mark.parametrize(
    ("line", "url"),
    [
        pytest.param("", "https://github.com/demo/app/actions/runs/800", id="another run"),
        pytest.param("", f"{RUN_URL}/job/999", id="another job of the run"),
        pytest.param(f"Repairs: {RUN_URL}", None, id="a person's line, unread"),
        pytest.param(f"Repairs: {RUN_URL}", "https://github.com/demo/app/actions/runs/800", id="a line read otherwise"),
    ],
)
def test_963_a_pr_repairing_another_run_or_none_fails(tmp_path: Path, line: str, url: str | None) -> None:
    data = pr(body=f"{line}\n\nFixes #7", login="amy")
    threads = None if url is None else repairing(url)
    proc = run_gate(tmp_path, None, {7: data}, base={"check_runs": [base_run("failure")]}, threads=threads)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [RED]


def test_963_a_repairs_reading_covers_only_the_run_it_names(tmp_path: Path) -> None:
    runs = [base_run("failure"), base_run("failure", name="lint", run=910, job=911)]
    data = {7: pr(body=f"Repairs: {RUN_URL}", login="amy")}
    proc = run_gate(tmp_path, None, data, base={"check_runs": runs}, threads=repairing(RUN_URL))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == ["  base: red: lint failed on main@ba5e012", REPAIRS]


def test_963_a_failed_commit_status_on_the_base_is_red_until_named(tmp_path: Path) -> None:
    url = "https://ci.example.com/build/12"
    status = {"context": "ci/ext", "state": "error", "target_url": url, "created_at": "2026-11-08T08:00:00Z"}
    base = {"statuses": [status, {**status, "context": "ci/pending", "state": "pending"}]}
    proc = run_gate(tmp_path, None, {7: pr(body="Fixes #7", login="amy")}, base=base)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == ["  base: red: ci/ext failed on main@ba5e012"]
    named = run_gate(tmp_path, None, {7: pr(body=f"Repairs: {url}", login="amy")}, base=base, threads=repairing(url))
    assert named.returncode == 0, named.stdout + named.stderr
    assert named.stdout.splitlines()[1:] == ["  base: repairs: ci/ext failed on main@ba5e012"]


RERUN = "  base: pending: test rerunning on main@ba5e012"
MAIN_PENDING = MAIN_READY.replace("READY", "PENDING")
LATER = "2026-11-08T09:00:00Z"  # a rerun's start, after the first attempt's


@pytest.mark.parametrize(
    "rerun",
    [
        pytest.param(base_run(None, "in_progress", job=905, started=LATER), id="running"),
        pytest.param(base_run(None, "queued", job=905, started=None), id="queued"),
    ],
)
@pytest.mark.parametrize("order", ["failure first", "rerun first"])
def test_1310_a_base_check_rerunning_a_failure_is_pending(tmp_path: Path, rerun: dict[str, Any], order: str) -> None:
    """D-75: landing resumes once the rerun is green, so the rerun's start doesn't let a PR through"""
    runs = [base_run("failure"), rerun] if order == "failure first" else [rerun, base_run("failure")]
    proc = run_gate(tmp_path, None, {7: pr(body="Fixes #7", login="amy")}, base={"check_runs": runs})
    assert (proc.returncode, proc.stdout) == (gate.PENDING, MAIN_PENDING + RERUN + "\n"), proc.stderr


@pytest.mark.parametrize(
    ("runs", "code", "lines"),
    [
        pytest.param(
            [
                base_run("failure", job=903, started="2026-11-08T07:00:00Z"),
                base_run("success"),
                base_run(None, "in_progress", job=905, started=LATER),
            ],
            0,
            [],
            id="the attempt before it passed",
        ),
        pytest.param(
            [base_run("cancelled"), base_run(None, "in_progress", job=905, started=LATER)], 0, [], id="after a cancel"
        ),
        pytest.param(
            [base_run("failure", run=910), base_run(None, "in_progress", run=900, job=905, started=LATER)],
            1,
            [RED],
            id="a failure in another workflow is its own check",
        ),
    ],
)
def test_1310_a_rerun_of_no_failure_keeps_the_verdict(
    tmp_path: Path, runs: list[dict[str, Any]], code: int, lines: list[str]
) -> None:
    workflows = base_workflows((900, "ci.yml"), (910, "nightly.yml"))
    proc = run_gate(
        tmp_path, None, {7: pr(body="Fixes #7", login="amy")}, base={"check_runs": runs}, head_runs=workflows
    )
    assert proc.returncode == code, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == lines


def base_workflows(*runs: tuple[int, str]) -> dict[str, Any]:
    """The base head's workflow runs, (run, its workflow's file), each in a check suite of its own, as
    `actions/runs?head_sha=` lists them"""
    listed = [{"id": run, "check_suite_id": run + 7, "path": f".github/workflows/{name}"} for run, name in runs]
    return {BASE_SHA: listed}


def test_3958_a_newer_run_of_the_same_workflow_after_a_failure_is_pending(tmp_path: Path) -> None:
    runs = [base_run("failure", run=910), base_run(None, "in_progress", run=900, job=905, started=LATER)]
    workflows = base_workflows((900, "ci.yml"), (910, "ci.yml"))
    proc = run_gate(
        tmp_path, None, {7: pr(body="Fixes #7", login="amy")}, base={"check_runs": runs}, head_runs=workflows
    )
    assert (proc.returncode, proc.stdout) == (gate.PENDING, MAIN_PENDING + RERUN + "\n"), proc.stderr


def test_3958_a_newer_passing_run_of_the_same_workflow_clears_the_base(tmp_path: Path) -> None:
    runs = [base_run("failure", run=910), base_run("success", run=900, job=905, started=LATER)]
    workflows = base_workflows((900, "ci.yml"), (910, "ci.yml"))
    proc = run_gate(
        tmp_path, None, {7: pr(body="Fixes #7", login="amy")}, base={"check_runs": runs}, head_runs=workflows
    )
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


def test_1310_a_red_pr_on_a_rerunning_base_stays_failed(tmp_path: Path) -> None:
    data = pr(body="Fixes #7", login="amy")
    data["statusCheckRollup"] = [{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}]
    runs = [base_run("failure"), base_run(None, "in_progress", job=905, started=LATER)]
    proc = run_gate(tmp_path, None, {7: data}, base={"check_runs": runs})
    assert proc.returncode == gate.FAILED, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == ["  failed: test (FAILURE)", RERUN]


def test_1310_the_base_check_runs_are_read_with_every_attempt_in_one_read(tmp_path: Path) -> None:
    runs = [base_run("failure"), base_run(None, "in_progress", job=905, started=LATER)]
    run_gate(tmp_path, None, {7: pr(body="Fixes #7", login="amy")}, base={"check_runs": runs})
    reads = [a for c in gh_calls(tmp_path) for a in c["args"] if "/check-runs" in a]
    assert reads == ["repos/{owner}/{repo}/commits/ba5e0123456789/check-runs?per_page=100&filter=all"]


# #1485: a lane's release workflow is dispatched on the base branch for a tag, so GitHub records
# its run on the base's head though it tests the tag: its failure is not the head's

RELEASE_CONFIG = '[lanes.stable]\ndispatch = ["publish.yml"]\nafter_publish = ["move-major-tag.yml"]\n'


def workflow_run(run: int, event: str = "workflow_dispatch", workflow: str = "publish.yml") -> dict[str, Any]:
    """A workflow run as `GET repos/<o>/<r>/actions/runs/<id>` answers it"""
    return {"id": run, "event": event, "path": f".github/workflows/{workflow}", "run_attempt": 1}


def gate_on_release_base(
    tmp_path: Path, runs: list[dict[str, Any]], *workflows: dict[str, Any]
) -> subprocess.CompletedProcess[str]:
    """The gate on a PR into main, whose config names the lanes' release workflows"""
    work = checkout(tmp_path, {".github/shipmill.toml": RELEASE_CONFIG})
    base = {"check_runs": runs, "runs": {str(w["id"]): w for w in workflows}}
    return run_gate(tmp_path, work, {7: pr(body="Fixes #7", login="amy")}, base=base)


@pytest.mark.parametrize("workflow", ["publish.yml", "move-major-tag.yml"])
def test_1485_a_failed_dispatched_release_run_on_the_base_is_not_red(tmp_path: Path, workflow: str) -> None:
    proc = gate_on_release_base(tmp_path, [base_run("failure")], workflow_run(900, workflow=workflow))
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


@pytest.mark.parametrize(
    ("event", "workflow"),
    [
        pytest.param("push", "publish.yml", id="a release workflow on push"),
        pytest.param("pull_request", "publish.yml", id="a release workflow on a pull request"),
        pytest.param("workflow_dispatch", "nightly.yml", id="a dispatched workflow no lane names"),
    ],
)
def test_1485_any_other_failed_run_on_the_base_stays_red(tmp_path: Path, event: str, workflow: str) -> None:
    proc = gate_on_release_base(tmp_path, [base_run("failure")], workflow_run(900, event, workflow))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [RED]


def test_1485_a_release_run_failing_beside_a_ci_job_leaves_the_ci_job_red(tmp_path: Path) -> None:
    runs = [base_run("failure"), base_run("failure", name="publish", run=910, job=911)]
    proc = gate_on_release_base(tmp_path, runs, workflow_run(900, "push", "ci.yml"), workflow_run(910))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [RED]


def test_1485_a_config_naming_no_release_workflow_reads_no_run(tmp_path: Path) -> None:
    work = checkout(tmp_path, {".github/shipmill.toml": "[lanes.stable]\nquiet_minutes = 30\n"})
    proc = run_gate(tmp_path, work, {7: pr(body="Fixes #7", login="amy")}, base={"check_runs": [base_run("failure")]})
    assert proc.returncode == 1 and proc.stdout.splitlines()[1:] == [RED], proc.stdout + proc.stderr
    assert not [a for c in gh_calls(tmp_path) for a in c["args"] if "/actions/runs/" in a]


def test_1485_the_lanes_release_workflows_are_read_from_every_lane() -> None:
    config = (
        RELEASE_CONFIG + '[lanes.hotfix]\ndispatch = ["publish.yml", "pages.yml"]\n[lanes.dev]\nquiet_minutes = 5\n'
    )
    assert release_workflows(config, "cfg") == {"publish.yml", "move-major-tag.yml", "pages.yml"}
    assert release_workflows("", "cfg") == frozenset()
    with pytest.raises(GateError, match="dispatch"):
        release_workflows('[lanes.stable]\ndispatch = "publish.yml"\n', "cfg")


# #3600: a job of shipmill's own prepare or land workflow in a run of the release workflow is a
# release failure, whatever started the run; that run's ci job tests the head's code and stays red


@pytest.mark.parametrize("event", ["schedule", "push", "workflow_dispatch"])
@pytest.mark.parametrize("name", ["land / land", "prepare / prepare"])
def test_3600_a_failed_release_job_on_the_base_is_not_red(tmp_path: Path, event: str, name: str) -> None:
    run = workflow_run(900, event, "release.yml")
    proc = gate_on_release_base(tmp_path, [base_run("failure", name=name)], run)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


def test_3600_a_failed_release_job_is_left_out_without_a_config(tmp_path: Path) -> None:
    base = {
        "check_runs": [base_run("failure", name="land / land")],
        "runs": {"900": workflow_run(900, "schedule", "release.yml")},
    }
    proc = run_gate(tmp_path, None, {7: pr(body="Fixes #7", login="amy")}, base=base)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


def test_3600_a_failed_ci_job_of_the_same_release_run_stays_red(tmp_path: Path) -> None:
    runs = [base_run("failure", name="ci / test"), base_run("failure", name="land / land", job=902)]
    proc = gate_on_release_base(tmp_path, runs, workflow_run(900, "schedule", "release.yml"))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == ["  base: red: ci / test failed on main@ba5e012"]


# #3957: a dispatched run of the release workflow may test another line's tree (a hotfix), though
# GitHub records it on the base's head, whose own push CI tests its code: every job of it is the release's


@pytest.mark.parametrize("name", ["ci / test", "ci / checks / lint", "test"])
def test_3957_a_failed_ci_job_of_a_dispatched_release_run_is_not_red(tmp_path: Path, name: str) -> None:
    runs = [base_run("failure", name=name)]
    proc = gate_on_release_base(tmp_path, runs, workflow_run(900, "workflow_dispatch", "release.yml"))
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


def test_3957_a_failed_ci_job_of_a_push_started_release_run_stays_red(tmp_path: Path) -> None:
    runs = [base_run("failure", name="ci / test")]
    proc = gate_on_release_base(tmp_path, runs, workflow_run(900, "push", "release.yml"))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == ["  base: red: ci / test failed on main@ba5e012"]


def test_3600_a_job_named_land_in_another_workflow_stays_red(tmp_path: Path) -> None:
    runs = [base_run("failure", name="land / land")]
    proc = gate_on_release_base(tmp_path, runs, workflow_run(900, "schedule", "nightly.yml"))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == ["  base: red: land / land failed on main@ba5e012"]


# #2198: land dispatches each [environments.<name>] deploy workflow on the release tag, so GitHub
# records its run on the base's head though it deploys the tag: its failure is not the head's

DEPLOY_CONFIG = (
    '[lanes.stable]\ndispatch = ["publish.yml"]\n'
    '[environments.github-pages]\nlane = "stable"\nworkflow = "deploy.yml"\nhealth = "https://example.com/h"\n'
)


def gate_on_deploy_base(tmp_path: Path, run: dict[str, Any]) -> subprocess.CompletedProcess[str]:
    """The gate on a PR into main, whose config names an environment's deploy workflow"""
    work = checkout(tmp_path, {".github/shipmill.toml": DEPLOY_CONFIG})
    base = {"check_runs": [base_run("failure")], "runs": {str(run["id"]): run}}
    return run_gate(tmp_path, work, {7: pr(body="Fixes #7", login="amy")}, base=base)


def test_2198_a_failed_dispatched_deploy_run_on_the_base_is_not_red(tmp_path: Path) -> None:
    proc = gate_on_deploy_base(tmp_path, workflow_run(900, workflow="deploy.yml"))
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


@pytest.mark.parametrize("event", ["push", "pull_request", "schedule"])
def test_2198_the_deploy_workflow_on_another_event_stays_red(tmp_path: Path, event: str) -> None:
    proc = gate_on_deploy_base(tmp_path, workflow_run(900, event, "deploy.yml"))
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [RED]


def test_2198_the_environments_deploy_workflows_join_the_lanes_release_workflows() -> None:
    config = DEPLOY_CONFIG + '[environments.prod]\nfrom = "github-pages"\nworkflow = "promote.yml"\n'
    assert release_workflows(config, "cfg") == {"publish.yml", "deploy.yml", "promote.yml"}
    assert release_workflows('[environments.docs]\nworkflow = "deploy.yml"\n', "cfg") == {"deploy.yml"}


@pytest.mark.parametrize(
    "config",
    [
        pytest.param('environments = "deploy.yml"\n', id="environments not a table"),
        pytest.param('[environments]\ndocs = "deploy.yml"\n', id="an environment not a table"),
        pytest.param("[environments.docs]\nworkflow = 5\n", id="a workflow not a string"),
        pytest.param('[environments.docs]\nworkflow = ["deploy.yml"]\n', id="a workflow array"),
    ],
)
def test_2198_a_malformed_environments_table_stops_the_gate(config: str) -> None:
    with pytest.raises(GateError, match="environments"):
        release_workflows(config, "cfg")


# spec 079: the App's revert of the merge that turned the base red waits for a person below act

REVERT_BODY = items.repair(RUN_URL, "Reverts #5\n")  # as `shipmill revert open` writes it
RED_BASE = {"check_runs": [base_run("failure")], "runs": {"900": workflow_run(900, "push", "ci.yml")}}
MAIN_BLOCKED = MAIN_READY.replace("READY", "BLOCKED")


def revert_base(tmp_path: Path, level: str | None, config: str = "") -> Path:
    """A checkout whose default branch's config sets [autonomy] revert to level (None: no key)"""
    autonomy = "" if level is None else f'\n[autonomy]\nrevert = "{level}"\n'
    return checkout(tmp_path, {".github/shipmill.toml": config + autonomy})


@pytest.mark.parametrize("level", ["propose", "observe", None])
def test_s079_12_the_apps_revert_below_act_reads_blocked_naming_the_level(tmp_path: Path, level: str | None) -> None:
    work = revert_base(tmp_path, level)
    proc = run_gate(tmp_path, work, {7: pr(body=REVERT_BODY)}, "--bot-login", BOT, base=RED_BASE)
    assert proc.returncode == gate.BLOCKED == 4, proc.stdout + proc.stderr
    named = level or "observe"  # no key reads observe (S-079-1)
    assert proc.stdout == MAIN_BLOCKED + REPAIRS + f"\n  revert: [autonomy] revert is {named}; a person merges it\n"
    assert "issue list" not in calls_of(tmp_path)  # the hold is read only at act


def test_s079_12_the_apps_revert_at_act_reads_ready(tmp_path: Path) -> None:
    work = revert_base(tmp_path, "act")
    proc = run_gate(tmp_path, work, {7: pr(body=REVERT_BODY)}, "--bot-login", BOT, base=RED_BASE)
    assert (proc.returncode, proc.stdout, proc.stderr) == (gate.READY, MAIN_READY + REPAIRS + "\n", "")
    assert calls_of(tmp_path)[-1] == "issue list"  # one read of the open holds


def test_s079_12_an_open_hold_reads_act_as_propose(tmp_path: Path) -> None:
    work = revert_base(tmp_path, "act")
    proc = run_gate(tmp_path, work, {7: pr(body=REVERT_BODY)}, "--bot-login", BOT, base=RED_BASE, holds=(88, 89))
    assert proc.returncode == gate.BLOCKED, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[-1] == (
        "  revert: [autonomy] revert is act, propose under shipmill-hold #88, #89; a person merges it"
    )


def test_s079_12_at_act_a_revert_with_no_review_record_of_its_head_reads_unreviewed(tmp_path: Path) -> None:
    work = revert_base(tmp_path, "act")
    proc = run_gate(tmp_path, work, {7: pr(body=REVERT_BODY)}, "--bot-login", BOT, base=RED_BASE, reviews={7: []})
    assert proc.returncode == gate.UNREVIEWED == 9, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[0].startswith("#7 UNREVIEWED ")
    assert not any(line.startswith("  revert:") for line in proc.stdout.splitlines())


def test_s079_12_at_act_a_revert_in_an_ask_zone_reads_its_needs_decision(tmp_path: Path) -> None:
    work = revert_base(tmp_path, "act", AGENTS)
    classify_as(tmp_path, {7: [PROTECTED_ZONE]})
    data = pr(body=REVERT_BODY, files=("src/land.py",))
    proc = run_gate(tmp_path, work, {7: data}, "--bot-login", BOT, base=RED_BASE)
    assert proc.returncode == gate.NEEDS_DECISION == 5, proc.stdout + proc.stderr
    assert f"  needs-decision: protected: {PROTECTED_ZONE['reason']}" in proc.stdout.splitlines()
    assert not any(line.startswith("  revert:") for line in proc.stdout.splitlines())


@pytest.mark.parametrize(
    ("body", "login"),
    [
        pytest.param(f"Reverts #5\nRepairs: {RUN_URL}\n", "amy", id="a person's revert"),
        pytest.param(f"Reverts #5\nRepairs: {RUN_URL}\n", "app/shipmill-demo", id="no repairs pair"),
        pytest.param(items.repair(RUN_URL), "app/shipmill-demo", id="no Reverts line"),
        pytest.param(items.repair(RUN_URL, "```\nReverts #5\n```\n"), "app/shipmill-demo", id="Reverts in a fence"),
    ],
)
def test_s079_12_only_the_apps_pr_with_both_lines_is_a_revert(tmp_path: Path, body: str, login: str) -> None:
    work = revert_base(tmp_path, "propose")
    proc = run_gate(tmp_path, work, {7: pr(body=body, login=login)}, "--bot-login", BOT)
    assert (proc.returncode, proc.stdout, proc.stderr) == (gate.READY, MAIN_READY, "")


def test_s079_12_a_revert_level_outside_the_three_stops_the_gate(tmp_path: Path) -> None:
    work = revert_base(tmp_path, "auto")
    proc = run_gate(tmp_path, work, {7: pr(body=REVERT_BODY)}, "--bot-login", BOT, base=RED_BASE)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "[autonomy] revert must be one of ['observe', 'propose', 'act'], got 'auto'" in proc.stderr


# #1481: an open incident on the latest deploy holds every merge but a revert's or a hotfix's

ENVIRONMENTS = '[environments.production]\nworkflow = "deploy.yml"\n'
DEPLOYED = "2026-11-01T09:00:00Z"  # when the latest deploy started, an hour before OPENED
LATEST = {"id": 12, "ref": "v1.2.0", "sha": "c0ffee1234567890", "created_at": DEPLOYED}
DEPLOYS = {"production": [LATEST]}


def incident(number: int, tag: str, created: str, to: str = "-") -> dict[str, Any]:
    """An incident issue as `shipmill operate` opens it: its title and incident pair name the bad tag"""
    body = releases.incident("production", tag=tag, to=None if to == "-" else to, text="**production** failed.")
    title = f"Incident: production fails its health checks on {tag}"
    return {"number": number, "title": title, "body": body, "createdAt": created}


ON_LATEST = incident(42, "v1.2.0", "2026-11-01T09:20:00Z")
INCIDENT_HELD = "  incident: #42 is open on production's latest deploy, v1.2.0: only a revert or a hotfix lands"


def incident_base(tmp_path: Path, config: str = "") -> Path:
    return checkout(tmp_path, {".github/shipmill.toml": ENVIRONMENTS + config})


def test_1481_an_open_incident_naming_the_latest_deploys_tag_holds_the_pr(tmp_path: Path) -> None:
    work = incident_base(tmp_path)
    proc = run_gate(
        tmp_path, work, {7: pr()}, "--bot-login", BOT, deployments=DEPLOYS, incidents={"incident": [ON_LATEST]}
    )
    assert proc.returncode == gate.BLOCKED == 4, proc.stdout + proc.stderr
    assert proc.stdout == MAIN_BLOCKED + INCIDENT_HELD + "\n"


def test_1481_an_incident_opened_after_the_latest_deploy_started_holds_it_though_it_names_no_tag(
    tmp_path: Path,
) -> None:
    work = incident_base(tmp_path)
    by_hand = {"number": 43, "title": "Checkout is down", "body": "500s since 09:30", "createdAt": OPENED}
    proc = run_gate(
        tmp_path, work, {7: pr(body="Fixes #7", login="amy")}, deployments=DEPLOYS, incidents={"incident": [by_hand]}
    )
    assert proc.returncode == gate.BLOCKED, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[-1] == INCIDENT_HELD.replace("#42", "#43")


def test_1481_an_incident_a_rollback_left_open_still_names_the_rolled_back_to_tag(tmp_path: Path) -> None:
    """The rollback deployed v1.2.0 again after the v1.3.0 incident opened: its hidden line's
    to= names the latest deploy's tag, so the fault it records is still open there"""
    work = incident_base(tmp_path)
    rolled = incident(44, "v1.3.0", "2026-11-01T08:00:00Z", to="v1.2.0")
    proc = run_gate(
        tmp_path, work, {7: pr(body="Fixes #7", login="amy")}, deployments=DEPLOYS, incidents={"incident": [rolled]}
    )
    assert proc.returncode == gate.BLOCKED, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[-1] == INCIDENT_HELD.replace("#42", "#44")


def test_1481_an_open_incident_from_an_earlier_deploy_does_not_hold(tmp_path: Path) -> None:
    work = incident_base(tmp_path)
    earlier = [incident(40, "v1.1.0", "2026-10-30T12:00:00Z"), incident(41, "v1.2.01", "2026-10-31T12:00:00Z")]
    proc = run_gate(tmp_path, work, {7: pr()}, "--bot-login", BOT, deployments=DEPLOYS, incidents={"incident": earlier})
    assert (proc.returncode, proc.stdout, proc.stderr) == (gate.READY, MAIN_READY, "")


@pytest.mark.parametrize(
    ("data", "config"),
    [
        pytest.param(pr(body="Fixes #7", login="amy", title='Revert "Change the app"'), "", id="a Revert title"),
        pytest.param({**pr(), "baseRefName": "hotfix/checkout"}, "", id="a hotfix/* base"),
        pytest.param({**pr(), "baseRefName": "release/1.2"}, "[lanes.hotfix]\n", id="the hotfix lane's branch"),
    ],
)
def test_1481_a_revert_or_a_hotfix_lands_through_an_open_incident(
    tmp_path: Path, data: dict[str, Any], config: str
) -> None:
    work = incident_base(tmp_path, config)
    proc = run_gate(
        tmp_path, work, {7: data}, "--bot-login", BOT, deployments=DEPLOYS, incidents={"incident": [ON_LATEST]}
    )
    assert (proc.returncode, proc.stderr) == (gate.READY, ""), proc.stdout
    assert proc.stdout.splitlines()[0].startswith("#7 READY "), proc.stdout
    assert "deployments" not in calls_of(tmp_path)  # it isn't read for a PR that lands through it


def test_1481_the_apps_revert_lands_through_an_open_incident(tmp_path: Path) -> None:
    work = incident_base(tmp_path, '\n[autonomy]\nrevert = "act"\n')
    proc = run_gate(
        tmp_path,
        work,
        {7: pr(body=REVERT_BODY)},
        "--bot-login",
        BOT,
        base=RED_BASE,
        deployments=DEPLOYS,
        incidents={"incident": [ON_LATEST]},
    )
    assert (proc.returncode, proc.stdout, proc.stderr) == (gate.READY, MAIN_READY + REPAIRS + "\n", "")


def test_1481_a_release_branch_without_the_hotfix_lane_is_held(tmp_path: Path) -> None:
    work = incident_base(tmp_path)
    data = {**pr(), "baseRefName": "release/1.2"}
    proc = run_gate(
        tmp_path, work, {7: data}, "--bot-login", BOT, deployments=DEPLOYS, incidents={"incident": [ON_LATEST]}
    )
    assert proc.returncode == gate.BLOCKED, proc.stdout + proc.stderr


def test_1481_the_incidents_carry_the_configs_incident_label(tmp_path: Path) -> None:
    work = incident_base(tmp_path, '\n[operate]\nincident_label = "sev"\n')
    found = {"incident": [], "sev": [ON_LATEST]}
    proc = run_gate(tmp_path, work, {7: pr()}, "--bot-login", BOT, deployments=DEPLOYS, incidents=found)
    assert proc.returncode == gate.BLOCKED, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[-1] == INCIDENT_HELD


def test_1481_no_deploy_yet_holds_nothing(tmp_path: Path) -> None:
    work = incident_base(tmp_path)
    proc = run_gate(tmp_path, work, {7: pr()}, "--bot-login", BOT, incidents={"incident": [ON_LATEST]})
    assert (proc.returncode, proc.stdout, proc.stderr) == (gate.READY, MAIN_READY, "")


def test_1481_a_repo_without_environments_reads_no_deploys_nor_incidents(tmp_path: Path) -> None:
    work = checkout(tmp_path, {".github/shipmill.toml": "[lanes.stable]\n"})
    proc = run_gate(
        tmp_path, work, {7: pr()}, "--bot-login", BOT, deployments=DEPLOYS, incidents={"incident": [ON_LATEST]}
    )
    assert (proc.returncode, proc.stdout, proc.stderr) == (gate.READY, MAIN_READY, "")
    assert not {"deployments", "issue list"} & set(calls_of(tmp_path))


def test_1481_the_deploys_and_incidents_are_read_once_for_every_pr(tmp_path: Path) -> None:
    work = incident_base(tmp_path)
    prs = {7: pr(), 8: pr(body=PLAN.replace("Fixes #7", "Fixes #8"))}
    proc = run_gate(tmp_path, work, prs, "--bot-login", BOT, deployments=DEPLOYS, incidents={"incident": [ON_LATEST]})
    assert proc.returncode == gate.BLOCKED, proc.stdout + proc.stderr
    kinds = calls_of(tmp_path)
    assert (kinds.count("deployments"), kinds.count("issue list")) == (1, 1), kinds


def test_963_the_base_is_read_once_for_prs_that_share_it(tmp_path: Path) -> None:
    proc = run_gate(
        tmp_path, None, {7: pr(login="amy"), 8: pr(login="amy")}, base={"check_runs": [base_run("failure")]}
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert calls_of(tmp_path) == [
        "pr view",
        *THREAD_READ,
        *CLOSERS_READ,
        *BASE_READS,
        "pr view",
        *THREAD_READ,
        *ISSUES_READ,  # #8's PLAN closes #7, another pull request here
        *CLOSERS_READ,
    ]


def test_without_origin_head_the_prs_base_branch_is_read(tmp_path: Path, directed: Path) -> None:
    git(directed, "remote", "set-head", "origin", "--delete")
    proc = run_gate(tmp_path, directed, {7: pr(body="Fixes #7")}, "--bot-login", BOT)
    assert proc.returncode == 6, proc.stdout + proc.stderr
    assert "  refused: no `## Plan` section" in proc.stdout


def test_without_origin_head_or_the_base_branch_the_gate_stops(tmp_path: Path, directed: Path) -> None:
    git(directed, "remote", "set-head", "origin", "--delete")
    proc = run_gate(tmp_path, directed, {7: {**pr(), "baseRefName": "release"}}, "--bot-login", BOT)
    assert proc.returncode == 2
    assert "neither origin/HEAD nor origin/release is in" in proc.stderr


def test_a_named_checkout_that_is_not_one_stops_the_gate(tmp_path: Path) -> None:
    folder = tmp_path / "plain"
    folder.mkdir()
    proc = run_gate(tmp_path, folder, {7: pr()})
    assert proc.returncode == 2
    assert "is not a git checkout" in proc.stderr


@pytest.mark.parametrize("process", [False, True])
def test_2513_in_process_gate_does_not_read_a_repo_above_tmp_path(tmp_path: Path, process: bool) -> None:
    """The in-process gate's own git calls get the env the gate run as a process gets, with
    GIT_CEILING_DIRECTORIES, so a checkout enclosing the test's folders is not read as one"""
    enclosing = tmp_path / "enclosing"
    enclosing.mkdir()
    git(enclosing, "init", "-q")
    inner = enclosing / "inner"
    inner.mkdir()
    folder = inner / "plain"
    folder.mkdir()
    proc = run_gate(inner, folder, {7: pr()}, process=process)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "is not a git checkout" in proc.stdout + proc.stderr  # a process prints the refusal on stdout


def test_s024_7_the_direction_is_read_from_the_default_branch_not_the_checkout(tmp_path: Path, directed: Path) -> None:
    (directed / "docs" / "product.md").write_text(DIRECTION.replace("- G-1: Ship\n", "- G-1: Ship\n- G-2: Local\n"))
    proc = run_gate(tmp_path, directed, {7: pr(body=PLAN.replace("G-3", "G-2"))}, "--bot-login", BOT)
    assert proc.returncode == 6


# S-024-7: Protected areas ask the maintainer


def test_s024_7_a_diff_matching_a_protected_glob_needs_a_decision(tmp_path: Path, directed: Path) -> None:
    proc = run_gate(tmp_path, directed, {7: pr(files=("src/app.py", "src/land.py"))}, "--bot-login", BOT)
    assert proc.returncode == gate.NEEDS_DECISION == 5
    assert proc.stdout.splitlines()[0].startswith("#7 NEEDS_DECISION ")
    assert "  needs-decision: src/land.py matches `src/land.py` (REVIEW.md): it pushes tags" in proc.stdout
    person = run_gate(tmp_path, directed, {7: pr(login="amy", files=("src/land.py",))})
    assert person.returncode == 5  # whoever wrote it


def test_s024_7_the_maintainers_acceptance_lets_the_protected_change_through(tmp_path: Path, directed: Path) -> None:
    """the acceptance is the maintainer's answer on GitHub (spec 055)"""
    proc = protected(tmp_path, directed, pr(files=("src/land.py",)), accepting())
    assert proc.returncode == 0, proc.stdout


def test_s024_7_a_subdirectory_review_md_guards_changes_under_it(tmp_path: Path) -> None:
    sub = "## Protected areas\n\n- `skills/**`: skills ship in the wheel\n"
    work = checkout(tmp_path, {"skills/REVIEW.md": sub})
    proc = run_gate(tmp_path, work, {7: pr(files=("skills/a/SKILL.md",))})
    assert proc.returncode == 5
    assert "`skills/**` (skills/REVIEW.md)" in proc.stdout


def test_s024_7_files_past_the_first_hundred_are_matched_too(tmp_path: Path, directed: Path) -> None:
    files = tuple(f"src/m{i}.py" for i in range(100)) + ("src/land.py",)
    assert run_gate(tmp_path, directed, {7: pr(files=files)}, "--bot-login", BOT).returncode == 5


def gh_calls(tmp_path: Path) -> list[dict[str, Any]]:
    """Each gh call the gate made: its args and the GH_REPO it ran with"""
    return [json.loads(line) for line in (tmp_path / "gh-calls").read_text(encoding="utf-8").splitlines()]


FILES_API = "repos/{owner}/{repo}/pulls/7/files?per_page=100"
BASE_READS = ["status", "check-runs"]  # the base head's checks, one read per endpoint (D-75)
THREAD_READ = ["thread"]  # an open PR's thread, its closing references with it (#1309, spec 160 E5)
ISSUES_READ = ["graphql"]  # the threads of the issues the PR's thread names, for the veto and the answer
CLOSERS_READ = ["graphql"]  # the issues PLAN's Fixes #7 names, read for a ## Check (D-76)
REVIEWS_READ = ["reviews"]  # an agent's code PR's review records, read once it reads READY otherwise (spec 055)
# an otherwise READY head: the open PRs a fork may hold its base for (D-218, #3166), then the head
# against its base's tip, read last (#1944)
COMPARE_READ = ["pr list", "compare"]


def test_630_a_pr_of_more_than_300_files_is_read_through_the_files_api(tmp_path: Path, directed: Path) -> None:
    """gh pr diff refuses a diff over 300 files with HTTP 406 (the fake gh does too), so the gate never asks it"""
    files = tuple(f"src/m{i}.py" for i in range(349)) + ("src/land.py",)
    proc = run_gate(tmp_path, directed, {7: pr(files=files)}, "--bot-login", BOT)
    assert proc.returncode == 5, proc.stdout + proc.stderr
    assert "  needs-decision: src/land.py matches `src/land.py`" in proc.stdout
    api = [c for c in gh_calls(tmp_path) if FILES_API in c["args"]]
    assert api == [{"args": ["api", "--paginate", FILES_API, "--jq", ".[]"], "GH_REPO": None}]


@pytest.mark.parametrize(
    ("repo", "host"), [("demo/app", []), ("Demo/App", []), ("github.com/demo/app", ["--hostname", "github.com"])]
)
def test_630_r_names_the_repo_the_files_api_reads(tmp_path: Path, directed: Path, repo: str, host: list[str]) -> None:
    git(directed, "remote", "set-url", "origin", "git@github.com:Demo/App.git")
    files = tuple(f"src/m{i}.py" for i in range(349)) + ("src/land.py",)
    proc = run_gate(tmp_path, directed, {7: pr(files=files)}, "--bot-login", BOT, "-R", repo)
    assert proc.returncode == 5, proc.stdout + proc.stderr
    api = [c for c in gh_calls(tmp_path) if FILES_API in c["args"]]
    assert api == [{"args": ["api", *host, "--paginate", FILES_API, "--jq", ".[]"], "GH_REPO": repo}]


def test_630_a_pr_gh_pr_view_lists_whole_reads_no_more(tmp_path: Path, directed: Path) -> None:
    proc = run_gate(tmp_path, directed, {7: pr(files=tuple(f"src/m{i}.py" for i in range(100)))}, "--bot-login", BOT)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert calls_of(tmp_path) == [
        "pr view",
        *THREAD_READ,
        *CLOSERS_READ,
        *BASE_READS,
        *REVIEWS_READ,
        *COMPARE_READ,
    ]


def test_630_a_list_short_of_changed_files_stops_the_gate(tmp_path: Path, directed: Path) -> None:
    """GitHub's files API lists at most 3000 files: the gate judges no partial list, a refusal (S-154-9)"""
    files = tuple(f"src/m{i}.py" for i in range(3001))
    proc = run_gate(tmp_path, directed, {7: pr(files=files, listed=3000)}, "--bot-login", BOT)
    assert proc.returncode == 2
    assert proc.stderr.startswith("pr_gate: #7 changes 3001 files but GitHub lists 3000"), proc.stderr
    assert proc.stdout == ""
    coded = run_gate(tmp_path, directed, {7: pr(files=files, listed=3000)}, "--bot-login", BOT, "--json")
    found = json.loads(coded.stdout)
    assert (coded.returncode, coded.stderr, found["ok"]) == (2, "", False)
    [refusal] = found["refusals"]
    assert refusal["code"] == "FAILED" and refusal["message"].startswith("#7 changes 3001 files but GitHub lists 3000")


def test_630_a_renamed_file_is_judged_by_its_new_path_as_gh_pr_view_names_it(tmp_path: Path, directed: Path) -> None:
    files = tuple(f"src/m{i}.py" for i in range(150))
    renamed = {"src/m120.py": "src/land.py"}
    proc = run_gate(tmp_path, directed, {7: pr(files=files, renamed=renamed)}, "--bot-login", BOT)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_s024_7_a_malformed_protected_item_stops_the_gate(tmp_path: Path) -> None:
    work = checkout(tmp_path, {"REVIEW.md": "## Protected areas\n\n- src/land.py: no backticks\n"})
    proc = run_gate(tmp_path, work, {7: pr()})
    assert proc.returncode == 2
    assert "REVIEW.md:3: a Protected areas item" in proc.stderr


# proves: S-024-11
def test_s024_7_a_pr_editing_the_direction_needs_the_maintainer(tmp_path: Path, directed: Path) -> None:
    for path in ("docs/product.md", "docs/product/goals.md"):
        proc = run_gate(tmp_path, directed, {7: pr(files=(path,))}, "--bot-login", BOT)
        assert proc.returncode == 5, proc.stdout
        assert f"  needs-decision: {path} edits the product's direction, which only the maintainer changes" in (
            proc.stdout
        )


def test_547_a_spec_pr_is_landable_like_any_other_once_green(tmp_path: Path, directed: Path) -> None:
    # D-49: a spec PR approved by an answer lands on the gate's READY; the gate holds no spec
    spec = ("docs/specs/030-decision-policy.md", "docs/decisions.md")
    proc = run_gate(tmp_path, directed, {7: spec_pr(files=spec)}, "--bot-login", BOT, issues={12: OPEN_ISSUE})
    assert proc.returncode == 0, proc.stdout
    assert proc.stdout.splitlines()[0].startswith("#7 READY ")


def test_547_a_spec_pr_editing_the_direction_still_waits_on_the_maintainer(tmp_path: Path, directed: Path) -> None:
    # D-34: the spec's approval is no acceptance of the direction's edit, so that edit holds it
    files = ("docs/specs/030-decision-policy.md", "docs/product.md")
    proc = run_gate(tmp_path, directed, {7: spec_pr(files=files)}, "--bot-login", BOT, issues={12: OPEN_ISSUE})
    assert proc.returncode == 5, proc.stdout
    assert "  needs-decision: docs/product.md edits the product's direction" in proc.stdout


# S-053-9, S-053-10: a spec pull request names its feature issue

SPEC = "docs/specs/054-release-digest.md"
SPEC_BODY = items.spec_pull("#12", PLAN.replace("Fixes #7\n\n", ""))  # as `shipmill spec open` writes it
OPEN_ISSUE = {"__typename": "Issue", "state": "OPEN"}
ISSUES = {
    12: OPEN_ISSUE,
    13: {"__typename": "Issue", "state": "CLOSED"},
    14: {"__typename": "PullRequest"},
}
NO_ISSUE = "  spec: " + gate_specs.NO_ISSUE
MAIN_REFUSED = MAIN_READY.replace("READY", "REFUSED") + NO_ISSUE + "\n"
NOT_OPEN_REFUSED = MAIN_REFUSED.replace(gate_specs.NO_ISSUE, gate_specs.NOT_OPEN)  # a pair of no open issue (#3441)


def spec_pr(body: str = SPEC_BODY, files: tuple[str, ...] = (SPEC,), **kw: Any) -> dict[str, Any]:
    """A PR adding its files under docs/specs/ (the files API reads them `added`)"""
    added = kw.pop("added", tuple(f for f in files if f.startswith("docs/specs/")))
    return pr(body=body, files=files, added=added, **kw)


def calls_of(tmp_path: Path) -> list[str]:
    """Each gh call the gate made, by its kind: `pr view`, `files` (the files API), `thread` (the PR's
    thread and its issues', #1309), any other `graphql`, the base head's `status` and `check-runs`
    (D-75), the review records' `reviews` (spec 055), the PR's `commits` (spec 118), or an
    environment's `deployments` (#1481)"""
    kinds = []
    for call in gh_calls(tmp_path):
        args = call["args"]
        if any(a.startswith("repos/") and "/compare/" in a for a in args):  # the base's tip and the head (#1944)
            kinds.append("compare")
            continue
        if any(a.startswith("repos/") and a.endswith("/deployments") for a in args):
            kinds.append("deployments")
            continue
        base = [
            a.rsplit("/", 1)[-1].split("?")[0]
            for a in args
            if a.startswith("repos/") and ("/commits/" in a or "/commits?" in a or "/reviews?" in a)
        ]
        if base:
            kinds.append(base[0])
        elif "graphql" in args:
            kinds.append("thread" if any("pullRequest(number:" in a for a in args) else "graphql")
        else:
            kinds.append("files" if args[0] == "api" else " ".join(args[:2]))
    return kinds


@pytest.mark.parametrize("login", ["app/shipmill-demo", "amy"])
def test_s053_9_a_spec_pr_naming_no_issue_is_refused_whoever_opened_it(
    tmp_path: Path, directed: Path, login: str
) -> None:
    """an agent's PR with a valid plan and a person's alike, and the maintainer's accepting answer
    lifts nothing"""
    for threads in (None, {7: accepting()}):
        data = {7: spec_pr(body=PLAN, login=login)}
        proc = run_gate(tmp_path, directed, data, "--bot-login", BOT, issues=ISSUES, threads=threads)
        assert proc.returncode == gate.REFUSED == 6, proc.stdout + proc.stderr
        assert proc.stdout == MAIN_REFUSED
    # outside a checkout nothing is read from the default branch, and the spec is still checked
    outside = run_gate(tmp_path, None, {7: spec_pr(body="Fixes #7", login=login)}, issues=ISSUES)
    assert (outside.returncode, outside.stdout) == (6, MAIN_REFUSED), outside.stderr


REST = PLAN.replace("Fixes #7\n\n", "")  # PLAN without its closer, under a spec's item pair


@pytest.mark.parametrize(
    ("body", "reads"),
    [
        pytest.param(items.spec_pull("#13", REST), True, id="a closed issue"),
        pytest.param(items.spec_pull("#14", REST), True, id="a pull request"),
        pytest.param(items.spec_pull("#99", REST), True, id="no such number"),
        pytest.param(items.spec_pull("other/repo#12", REST), True, id="another repo's issue"),
        pytest.param(items.spec_pull("#99999999999", REST), False, id="past any issue number"),
    ],
)
def test_s053_9_a_spec_pair_naming_no_open_issue_of_the_repo_is_refused(
    tmp_path: Path, directed: Path, body: str, reads: bool
) -> None:
    proc = run_gate(tmp_path, directed, {7: spec_pr(body=body)}, "--bot-login", BOT, issues=ISSUES)
    assert (proc.returncode, proc.stdout) == (6, NOT_OPEN_REFUSED), proc.stderr
    assert calls_of(tmp_path) == ["pr view", "files", *(["graphql"] if reads else []), *THREAD_READ, *BASE_READS]


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("Spec for #12", id="a line"),
        pytest.param("- Spec for #12", id="after a list bullet"),
        pytest.param("Adds the spec. Spec for #12", id="mid-line"),
    ],
)
def test_s160_a_persons_spec_for_line_names_no_issue_until_it_is_read(
    tmp_path: Path, directed: Path, line: str
) -> None:
    """a person's spec PR: its `Spec for` line alone names nothing, and its thread is read first
    for the body's reading; a reading of another of its texts names nothing either"""
    body = f"{line}\n\n{PLAN}"
    proc = run_gate(tmp_path, directed, {7: spec_pr(body=body, login="amy")}, "--bot-login", BOT, issues=ISSUES)
    assert (proc.returncode, proc.stdout) == (6, MAIN_REFUSED), proc.stderr
    assert calls_of(tmp_path) == ["pr view", "files", *THREAD_READ, *CLOSERS_READ, *BASE_READS]
    read = {7: thread(body_read(spec_for="#12"))}
    proc = run_gate(
        tmp_path, directed, {7: spec_pr(body=body, login="amy")}, "--bot-login", BOT, issues=ISSUES, threads=read
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_s053_9_an_ask_or_never_zone_doesnt_hide_the_refusal(tmp_path: Path, agents: Path) -> None:
    """a spec PR reads the scope zone until the maintainer's answer accepts it: the refusal holds
    with it, and REFUSED ranks above MAINTAINER_ONLY"""
    classify_as(tmp_path, {7: [PROTECTED_ZONE], 8: [DIRECTION_ZONE]})
    for threads in (None, {7: accepting()}):
        proc = run_gate(tmp_path, agents, {7: spec_pr(body=PLAN)}, "--bot-login", BOT, issues=ISSUES, threads=threads)
        assert proc.returncode == 6, proc.stdout + proc.stderr
        assert NO_ISSUE in proc.stdout.splitlines()
    never = run_gate(tmp_path, agents, {8: spec_pr(body=PLAN)}, "--bot-login", BOT, issues=ISSUES)
    assert never.returncode == 6, never.stdout + never.stderr
    assert never.stdout.startswith("#8 REFUSED ")


def test_s053_9_a_draft_or_conflicting_spec_pr_keeps_its_verdict(tmp_path: Path, directed: Path) -> None:
    draft = run_gate(tmp_path, directed, {7: spec_pr(body=PLAN, draft=True)}, issues=ISSUES)
    assert draft.returncode == gate.DRAFT == 8, draft.stdout + draft.stderr  # D-52
    assert calls_of(tmp_path) == ["pr view"]  # a draft's files aren't read
    conflicting = spec_pr(body=PLAN)
    conflicting["mergeable"] = "CONFLICTING"
    blocked = run_gate(tmp_path, directed, {7: conflicting}, issues=ISSUES)
    assert blocked.returncode == gate.BLOCKED == 4, blocked.stdout  # as a conflicting plan refusal reads


@pytest.mark.parametrize("work", ["directed", None])
def test_s053_9_a_spec_past_the_first_hundred_files_is_found(
    tmp_path: Path, request: pytest.FixtureRequest, work: str | None
) -> None:
    """with a direction, all_files already read the files API: it isn't read again"""
    files = (*(f"src/m{i}.py" for i in range(120)), SPEC)
    checkout_ = request.getfixturevalue(work) if work else None
    proc = run_gate(tmp_path, checkout_, {7: spec_pr(body=PLAN, files=files)}, "--agent", issues=ISSUES)
    assert proc.returncode == 6, proc.stdout + proc.stderr
    assert NO_ISSUE in proc.stdout.splitlines()
    # a person's body adding a spec: its thread is read first, for the body's reading (spec 160)
    assert calls_of(tmp_path) == ["pr view", "files", *THREAD_READ, *CLOSERS_READ, *BASE_READS]


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(SPEC_BODY, id="#N"),
        pytest.param(items.spec_pull("demo/app#12", REST), id="owner/repo#N of the repo"),
        pytest.param(items.spec_pull("Demo/App#12", REST), id="whatever its case"),
    ],
)
def test_s053_10_a_spec_pr_naming_an_open_issue_is_not_refused(tmp_path: Path, directed: Path, body: str) -> None:
    proc = run_gate(tmp_path, directed, {7: spec_pr(body=body)}, "--bot-login", BOT, issues=ISSUES)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert calls_of(tmp_path) == [
        "pr view",
        "files",
        "graphql",
        *THREAD_READ,
        *BASE_READS,
        *COMPARE_READ,
    ]  # one read for every line's issue


def test_s053_10_r_names_the_repo_the_issues_are_read_from(tmp_path: Path, directed: Path) -> None:
    git(directed, "remote", "set-url", "origin", "git@github.com:demo/app.git")
    proc = run_gate(tmp_path, directed, {7: spec_pr()}, "--bot-login", BOT, "-R", "github.com/demo/app", issues=ISSUES)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    [_, files, graphql, threads, status, runs, opened, compared] = gh_calls(tmp_path)
    for call in (files, graphql, threads, status, runs, compared):
        assert call["args"][:3] == ["api", "--hostname", "github.com"]
        assert call["GH_REPO"] == "github.com/demo/app"
    assert opened["args"][:2] == ["pr", "list"] and opened["args"][-2:] == ["-R", "github.com/demo/app"]  # D-218
    assert graphql["args"][3:8] == ["graphql", "-F", "owner={owner}", "-F", "repo={repo}"]


@pytest.mark.parametrize(
    "kw",
    [
        pytest.param({"added": ()}, id="an edit of an existing spec"),
        pytest.param({"added": (), "renamed": {SPEC: "docs/specs/054-digest.md"}}, id="a renamed spec"),
    ],
)
def test_s053_10_a_pr_that_only_edits_a_spec_is_not_checked(tmp_path: Path, directed: Path, kw: Any) -> None:
    proc = run_gate(tmp_path, directed, {7: spec_pr(body=PLAN, **kw)}, "--bot-login", BOT, issues=ISSUES)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    # no spec issue to read
    assert calls_of(tmp_path) == [
        "pr view",
        "files",
        *THREAD_READ,
        *CLOSERS_READ,
        *BASE_READS,
        *COMPARE_READ,
    ]


def test_s053_10_a_pr_adding_no_spec_path_reads_nothing_more(tmp_path: Path, directed: Path) -> None:
    files = ("docs/specs/TEMPLATE.md", "docs/specs/README.md", "docs/specs/54-short.md", "src/app.py")
    proc = run_gate(tmp_path, directed, {7: spec_pr(body=PLAN, files=files)}, "--bot-login", BOT, issues=ISSUES)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert calls_of(tmp_path) == [
        "pr view",
        *THREAD_READ,
        *CLOSERS_READ,
        *BASE_READS,
        *REVIEWS_READ,
        *COMPARE_READ,
    ]


def test_s053_9_a_failing_issue_read_exits_2(tmp_path: Path, directed: Path) -> None:
    """gh's failure is never read as a missing issue: only a NOT_FOUND for a number the gate asked.
    In process, its rerun's pause a no-op that counts it (#3141)"""

    def answer(fake: dict[str, Any], args: list[str], sys: Any, print: Any) -> None:
        if args[:2] == ["pr", "view"]:
            print(json.dumps(spec_pr()))
        elif "graphql" in args:
            sys.exit("gh: HTTP 502")
        else:
            print(json.dumps({"filename": SPEC, "status": "added"}))

    fakes = tmp_path / "fakes"
    fakes.mkdir()
    path = os.pathsep.join([str(fakes), "/usr/bin", "/bin"])
    env = {**os.environ, "PATH": path, "XDG_STATE_HOME": str(tmp_path / "host-state")}  # spec 155: its own
    paused: list[float] = []
    execute = in_process({}, tmp_path / "gh-calls", env, directed, answer)
    failed = gate_in_process(["7", "--checkout", str(directed)], execute, env, directed, paused.append)
    rerun = "; transient GitHub API error: rerun"  # the 502 read was run once more (#2117)
    assert (failed.returncode, failed.stdout, failed.stderr) == (
        2,
        "",
        f"pr_gate: gh failed for #7: gh: HTTP 502{rerun}\n",
    )
    assert len(paused) == 1


# D-76 (#965): a merge never closes an issue its PR is only part of, or one whose check has not run

# each with its thread too: the gate reads the threads of the issues a PR closes for a veto (#1309)
# a person's issue with a check: the reading of its body says so (spec 160), its `## Check` alone none
CHECKED = {**thread(read_by_hand(check="yes")), "body": "Serve it.\n\n## Check\n\n`curl` shows it\n"}
LEAF = {**thread(), "body": "Serve it.\n"}
CLOSING = {12: LEAF, 13: CHECKED, 14: {**CHECKED, "state": "CLOSED"}, 15: {"__typename": "PullRequest"}}
REFUSED_LINE = MAIN_READY.replace("READY", "REFUSED")


def part_of(commits: tuple[str, ...], body: str = "Part of #12") -> dict[str, Any]:
    """A person's PR: its `Part of #N` line alone names nothing, its body's reading does (spec 160 E1)"""
    return pr(body=body, login="amy", commits=commits)


def read_part(n: int) -> dict[int, dict[str, Any]]:
    """#7's thread with the App's reading of its person's body as building part of #n (spec 160 E1)"""
    return {7: thread(body_read(part_of=f"#{n}"))}


def own_part(n: int, rest: str = "") -> str:
    """shipmill's own body building part of #n: the `item part_of=` pair opening it, marked (E1)"""
    return items.body(rest, part_of=f"#{n}", repo="demo/app")


def test_965_a_commit_closing_a_part_of_issue_is_refused(tmp_path: Path) -> None:
    proc = run_gate(
        tmp_path,
        None,
        {7: part_of(("Serve it\n\nFixes #12",))},
        "--bot-login",
        BOT,
        issues=CLOSING,
        threads=read_part(12),
    )
    assert proc.returncode == gate.REFUSED == 6, proc.stdout + proc.stderr
    assert proc.stdout == REFUSED_LINE + "  refused: commit abc1234 closes #12, which the pull request builds part of\n"
    assert calls_of(tmp_path) == ["pr view", *THREAD_READ, *ISSUES_READ, *BASE_READS]  # no closing read


def test_965_a_commit_closing_an_issue_the_body_doesnt_list_as_part_of_is_ready(tmp_path: Path) -> None:
    for body in ("Fixes #12", "Part of #9"):
        proc = run_gate(tmp_path, None, {7: part_of(("Serve it\n\nFixes #12",), body=body)}, issues=CLOSING)
        assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


@pytest.mark.parametrize(
    ("commits", "body", "where"),
    [
        pytest.param(("Serve it\n\n- Closes #13",), "Serves it", "commit abc1234", id="in a commit"),
        pytest.param(("Fixes #13: serve it",), "Serves it", "commit abc1234", id="in a commit's headline"),
        pytest.param(("Serve it",), "Serves it\n\nResolves #13", "the body", id="in the body"),
    ],
)
def test_965_a_keyword_closing_an_open_issue_with_a_check_is_refused(
    tmp_path: Path, commits: tuple[str, ...], body: str, where: str
) -> None:
    proc = run_gate(tmp_path, None, {7: part_of(commits, body=body)}, issues=CLOSING)
    assert proc.returncode == 6, proc.stdout + proc.stderr
    line = f"  refused: {where} closes #13, an open issue with a ## Check: link it with --part-of 13 instead"
    assert proc.stdout == REFUSED_LINE + line + "\n"


def test_965_one_read_holds_every_issue_the_keywords_name(tmp_path: Path) -> None:
    commits = ("Serve it\n\nFixes #13", "Close it\n\nCloses #14\nFixes #15")
    data = {7: part_of(commits, body="Fixes #12\n\nPart of #14")}
    # #13 and #14 have a check by the App's reading, as the --bot-login reads it
    checked = {**thread(body_read(check="yes")), "body": CHECKED["body"]}
    read = {**CLOSING, 13: checked, 14: {**checked, "state": "CLOSED"}}
    proc = run_gate(tmp_path, None, data, "--bot-login", BOT, issues=read, threads=read_part(14))
    assert proc.returncode == 6, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [
        "  refused: commit abc2234 closes #14, which the pull request builds part of",
        "  refused: commit abc1234 closes #13, an open issue with a ## Check: link it with --part-of 13 instead",
    ]
    # the thread's read and its named issues' for a veto (#1309), then the closing keywords' one read
    *_, graphql = [c for c in gh_calls(tmp_path) if "graphql" in c["args"]]
    query = next(a for a in graphql["args"] if a.startswith("query="))
    assert [f"i{n}:" in query for n in (12, 13, 14, 15)] == [True, True, False, True]  # #14 is Part of


@pytest.mark.parametrize(
    ("commits", "body"),
    [
        pytest.param(("Serve it",), "Serves it\n\n```\nFixes #13\n```", id="in a code fence in the body"),
        pytest.param(("Serve it",), "Serves it\n\n`Fixes #13`", id="in backticks in the body"),
        pytest.param(("Serve it",), "Serves it\n\nPart of #13", id="part of"),
        pytest.param(("Serve it, which prefixes #13 and unfixed #13",), "Serves it", id="not a whole word"),
        pytest.param(("Serve it, which fixes#13",), "Serves it", id="no space before the number"),
        pytest.param(("Serve it, which fixes #13a or closes #13_1",), "Serves it", id="not a number"),
        pytest.param(("Serve it, which fixing #13",), "Serves it", id="not a keyword"),
    ],
)
def test_965_a_keyword_that_names_nothing_reads_nothing(tmp_path: Path, commits: tuple[str, ...], body: str) -> None:
    proc = run_gate(tmp_path, None, {7: part_of(commits, body=body)}, issues=CLOSING)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")
    assert calls_of(tmp_path) == ["pr view", *THREAD_READ, *BASE_READS, *COMPARE_READ]


def test_965_a_closed_issue_a_pull_request_or_no_issue_with_a_check_is_ready(tmp_path: Path) -> None:
    commits = ("Serve it\n\nFixes #14\nFixes #15\nFixes #99",)
    proc = run_gate(tmp_path, None, {7: part_of(commits, body="Serves it")}, issues=CLOSING)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


def test_965_an_agents_pr_is_refused_for_its_plan_and_its_closers_alike(tmp_path: Path, directed: Path) -> None:
    data = pr(body="Fixes #13", commits=("Fixes #13",))
    read = {**CLOSING, 13: {**thread(body_read(check="yes")), "body": CHECKED["body"]}}  # the App's reading
    proc = run_gate(tmp_path, directed, {7: data}, "--bot-login", BOT, issues=read)
    assert proc.returncode == 6, proc.stdout + proc.stderr
    refused = [line for line in proc.stdout.splitlines() if line.startswith("  refused: ")]
    assert refused[0].startswith("  refused: no `## Plan` section")
    assert refused[1:] == [
        "  refused: commit abc1234 closes #13, an open issue with a ## Check: link it with --part-of 13 instead",
        "  refused: the body closes #13, an open issue with a ## Check: link it with --part-of 13 instead",
    ]


# #987: under a squash merge the title is the landed commit's subject (D-33), so its keyword closes too


def titled(title: str, body: str) -> dict[str, Any]:
    return pr(body=body, login="amy", commits=("Serve it",), title=title)


def test_987_a_title_closing_a_part_of_issue_is_refused(tmp_path: Path) -> None:
    proc = run_gate(
        tmp_path,
        None,
        {7: titled("Fixes #12: serve it", "Part of #12")},
        "--bot-login",
        BOT,
        issues=CLOSING,
        threads=read_part(12),
    )
    assert proc.returncode == 6, proc.stdout + proc.stderr
    assert proc.stdout == REFUSED_LINE + "  refused: the title closes #12, which the pull request builds part of\n"
    assert calls_of(tmp_path) == ["pr view", *THREAD_READ, *ISSUES_READ, *BASE_READS]  # no closing read


@pytest.mark.parametrize("title", ["Fixes #13: serve it", "Serve it, which closes #13"])
def test_987_a_title_closing_an_open_issue_with_a_check_is_refused(tmp_path: Path, title: str) -> None:
    """a title's keyword counts anywhere outside code spans, title_closes' rule"""
    proc = run_gate(tmp_path, None, {7: titled(title, "Serves it")}, issues=CLOSING)
    assert proc.returncode == 6, proc.stdout + proc.stderr
    line = "  refused: the title closes #13, an open issue with a ## Check: link it with --part-of 13 instead"
    assert proc.stdout == REFUSED_LINE + line + "\n"


@pytest.mark.parametrize(
    ("title", "body", "reads"),
    [
        pytest.param("Fixes #12: serve it", "Serves it", ["graphql", "graphql"], id="an issue with neither"),
        pytest.param("Serve `Fixes #13`", "Serves it", [], id="in backticks"),
        pytest.param("Serve it (Part of #13)", "Serves it", [], id="part of"),
    ],
)
def test_987_a_title_naming_no_part_of_or_checked_issue_is_ready(
    tmp_path: Path, title: str, body: str, reads: list[str]
) -> None:
    proc = run_gate(tmp_path, None, {7: titled(title, body)}, issues=CLOSING)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")
    assert [c for c in calls_of(tmp_path) if c == "graphql"] == reads


# #988, D-79: GitHub closes an issue from a keyword anywhere in a landed commit's message, so a
# commit's keyword counts mid-line, in backticks, and in a fence too


@pytest.mark.parametrize(
    "commit",
    [
        pytest.param("Serve it, which fixes #12", id="mid-line"),
        pytest.param("Serve it\n\nThe `Fixes #12` line", id="in backticks"),
        pytest.param("Serve it\n\n```\nCLOSED: #12\n```", id="in a fence, upper case, with a colon"),
        pytest.param("Serve it\n\nand resolves Demo/App#12.", id="the repo's own owner/repo#N"),
    ],
)
def test_988_a_commit_closing_a_part_of_issue_anywhere_is_refused(tmp_path: Path, commit: str) -> None:
    proc = run_gate(tmp_path, None, {7: part_of((commit,))}, "--bot-login", BOT, issues=CLOSING, threads=read_part(12))
    assert proc.returncode == 6, proc.stdout + proc.stderr
    assert proc.stdout == REFUSED_LINE + "  refused: commit abc1234 closes #12, which the pull request builds part of\n"


@pytest.mark.parametrize(
    "commit",
    [
        pytest.param("Serve it and fixes #13", id="mid-line"),
        pytest.param("Serve it (`closes #13`)", id="in backticks"),
        pytest.param("Serve it\n\nSee #12; this resolved demo/app#13, too", id="the repo's own owner/repo#N"),
    ],
)
def test_988_a_commit_closing_an_open_issue_with_a_check_anywhere_is_refused(tmp_path: Path, commit: str) -> None:
    proc = run_gate(tmp_path, None, {7: part_of((commit,), body="Serves it")}, issues=CLOSING)
    assert proc.returncode == 6, proc.stdout + proc.stderr
    line = "  refused: commit abc1234 closes #13, an open issue with a ## Check: link it with --part-of 13 instead"
    assert proc.stdout == REFUSED_LINE + line + "\n"


@pytest.mark.parametrize(
    ("commit", "reads"),
    [
        pytest.param("Serve it, which fixes #12", ["graphql"], id="an issue with neither, mid-line"),
        pytest.param("Serve it, which fixes other/repo#12 and closes other/repo#13", [], id="another repo"),
    ],
)
def test_988_a_commit_naming_no_part_of_or_checked_issue_is_ready(
    tmp_path: Path, commit: str, reads: list[str]
) -> None:
    """another repo's owner/repo#N names nothing here: the PR's thread names its repo, so nothing is read"""
    proc = run_gate(tmp_path, None, {7: part_of((commit,), body="Serves it\n\nPart of #14")}, issues=CLOSING)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")
    assert [c for c in calls_of(tmp_path) if c == "graphql"] == reads


def test_988_another_repos_issue_is_not_its_part_of(tmp_path: Path) -> None:
    proc = run_gate(tmp_path, None, {7: part_of(("Serve it\n\nFixes other/repo#12",))}, issues=CLOSING)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


# #993: GitHub closes by an issue's URL after a keyword too, the PR's own repo's only


@pytest.mark.parametrize(
    "commit",
    [
        pytest.param("Serve it, which fixes https://github.com/demo/app/issues/12", id="mid-line"),
        pytest.param("Serve it\n\nCloses: https://github.com/Demo/App/issues/12.", id="a colon, the repo in any case"),
    ],
)
def test_993_a_commit_closing_a_part_of_issue_by_its_url_is_refused(tmp_path: Path, commit: str) -> None:
    proc = run_gate(tmp_path, None, {7: part_of((commit,))}, "--bot-login", BOT, issues=CLOSING, threads=read_part(12))
    assert proc.returncode == 6, proc.stdout + proc.stderr
    assert proc.stdout == REFUSED_LINE + "  refused: commit abc1234 closes #12, which the pull request builds part of\n"


def test_993_a_commit_closing_an_open_issue_with_a_check_by_its_url_is_refused(tmp_path: Path) -> None:
    commit = "Serve it\n\n`resolves https://github.com/demo/app/issues/13`"
    proc = run_gate(tmp_path, None, {7: part_of((commit,), body="Serves it")}, issues=CLOSING)
    assert proc.returncode == 6, proc.stdout + proc.stderr
    line = "  refused: commit abc1234 closes #13, an open issue with a ## Check: link it with --part-of 13 instead"
    assert proc.stdout == REFUSED_LINE + line + "\n"


@pytest.mark.parametrize(
    "commit",
    [
        pytest.param("Serve it, which fixes https://github.com/other/repo/issues/13", id="another repo's issue"),
        pytest.param("Serve it, which fixes https://github.com/demo/app/pull/13", id="a pull request's URL"),
        pytest.param("Serve it, which fixes https://github.com/demo/app/issues/13a", id="not a number"),
    ],
)
def test_993_a_commit_url_naming_no_issue_of_the_repo_is_ready(tmp_path: Path, commit: str) -> None:
    proc = run_gate(tmp_path, None, {7: part_of((commit,), body="Serves it\n\nPart of #13")}, issues=CLOSING)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


# #1321: a closing keyword naming an open pull request, or a Dependabot alert written as #N, closes
# the repo's pull request of that number on merge

PULLS = {**CLOSING, 22: {"__typename": "PullRequest", "state": "OPEN"}, 23: {"__typename": "PullRequest"}}
PULLS[24] = {"__typename": "PullRequest", "state": "MERGED"}


@pytest.mark.parametrize(
    ("title", "commits", "body", "where"),
    [
        pytest.param("Serve it", ("Serve it\n\nFixes #22",), "Serves it", "commit abc1234", id="in a commit"),
        pytest.param("Fixes #22: serve it", ("Serve it",), "Serves it", "the title", id="in the title"),
        pytest.param("Serve it", ("Serve it",), "Serves it\n\nCloses #22", "the body", id="in the body"),
    ],
)
def test_1321_a_keyword_closing_an_open_pull_request_is_refused(
    tmp_path: Path, title: str, commits: tuple[str, ...], body: str, where: str
) -> None:
    data = pr(body=body, login="amy", commits=commits, title=title)
    proc = run_gate(tmp_path, None, {7: data}, issues=PULLS)
    assert proc.returncode == gate.REFUSED == 6, proc.stdout + proc.stderr
    assert proc.stdout == REFUSED_LINE + f"  refused: {where} closes #22, an open pull request\n"
    # the thread's read, its named issues' when the title or body names #22, then the closing read
    *_, graphql = [c for c in gh_calls(tmp_path) if "graphql" in c["args"]]
    assert "... on PullRequest { state }" in next(a for a in graphql["args"] if a.startswith("query="))


def test_1321_a_keyword_naming_a_closed_or_merged_pull_request_or_this_one_is_ready(tmp_path: Path) -> None:
    pulls = {**PULLS, 7: {"__typename": "PullRequest", "state": "OPEN"}}
    data = part_of(("Serve it\n\nFixes #23\nFixes #24",), body="Fixes #7")
    proc = run_gate(tmp_path, None, {7: data}, issues=pulls)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        pytest.param("Pin urllib3 (Dependabot #22, #23)", [22, 23], id="Dependabot #N, #M"),
        pytest.param("(Dependabot alerts #22 and #23: decompression bombs)", [22, 23], id="alerts and"),
        pytest.param("Pin urllib3 for dependabot alert #22", [22], id="alert, lower case"),
        pytest.param("Pin it (DEPENDABOT ALERTS #22, #23, and #24)", [22, 23, 24], id="upper case, a list"),
        pytest.param("Pin it (Dependabot: #22 & #23)", [22, 23], id="a colon and an ampersand"),
    ],
)
@pytest.mark.parametrize("in_title", [True, False])
def test_1321_a_dependabot_alert_written_as_a_number_is_refused(
    tmp_path: Path, text: str, numbers: list[int], in_title: bool
) -> None:
    """no closing keyword needed: an alert's #N is read as the repo's own number either way"""
    title, commit, where = (
        (text, "Pin it", "the title") if in_title else ("Pin it", f"Pin it\n\n{text}", "commit abc1234")
    )
    proc = run_gate(tmp_path, None, {7: pr(body="Serves it", login="amy", commits=(commit,), title=title)})
    assert proc.returncode == 6, proc.stdout + proc.stderr
    lines = [f"  refused: {where} writes Dependabot alert #{n}: write alert {n} or its URL" for n in numbers]
    assert proc.stdout.splitlines()[1:] == lines


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("Pin urllib3 (Dependabot alerts 22 and 23)", id="alert N"),
        pytest.param("Pin urllib3 (https://github.com/demo/app/security/dependabot/22)", id="its URL"),
        pytest.param("Bump certifi, see #22 for Dependabot", id="a #N not after Dependabot"),
    ],
)
def test_1321_an_alert_named_as_alert_n_or_by_its_url_is_ready(tmp_path: Path, text: str) -> None:
    proc = run_gate(tmp_path, None, {7: pr(body="Serves it", login="amy", commits=(text,), title=text)})
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, MAIN_READY, "")


def test_the_worst_verdict_across_prs_is_the_exit_code(tmp_path: Path, directed: Path) -> None:
    proc = run_gate(tmp_path, directed, {7: pr(), 8: pr(body="none")}, "--bot-login", BOT)
    assert proc.returncode == 6
    assert [line.split()[1] for line in proc.stdout.splitlines() if line.startswith("#")] == ["READY", "REFUSED"]


# #1028: --wait polls until no check on a pull request's head is pending, a NEEDS_DECISION one's too,
# so the session asks the maintainer only once its CI finished


def judged(*checks: Any, **kw: Any) -> Any:
    return Gate(7, "OPEN", "MERGEABLE", "main", HEAD_SHA, tuple(checks), **kw)


RUNNING = Check("test", False, "", "running since 10:00 UTC")
PASSED = Check("test", True, "SUCCESS")
BROKE = Check("test", True, "FAILURE")
ASKS = ("protected: REVIEW.md: release workflows",)


def test_1028_wait_polls_while_a_needs_decision_prs_check_is_pending() -> None:
    asking = judged(RUNNING, PASSED, asks=ASKS)
    assert asking.verdict == gate.NEEDS_DECISION  # the ranking stays: the ask outranks the running check
    assert polls([asking])
    assert polls([judged(PASSED), asking])


@pytest.mark.parametrize(
    "gates",
    [
        [judged(PASSED, asks=ASKS)],  # its head finished green
        [judged(BROKE, asks=ASKS)],  # finished red: the CI failure comes first, polling won't fix it
        [judged(asks=ASKS)],  # no checks at all: none is pending
        [judged(PASSED, asks=ASKS, base_red=("test failed on main@ba5e012",))],  # a red base isn't pending
        [judged(RUNNING, never=("release: the release workflows",))],  # MAINTAINER_ONLY
        [judged(RUNNING, refused=("no plan",))],  # REFUSED
        [judged(RUNNING, draft=True)],  # DRAFT
        [Gate(7, "OPEN", "CONFLICTING", "main", HEAD_SHA, (RUNNING,))],  # BLOCKED
        [judged(RUNNING, asks=ASKS), judged(RUNNING, refused=("no plan",))],  # a worse verdict ends the wait
        [judged(PASSED)],  # READY
        [judged(BROKE)],  # FAILED
    ],
)
def test_1028_wait_stops_once_nothing_it_waits_on_is_pending(gates: list[Any]) -> None:
    assert not polls(gates)


@pytest.mark.parametrize("gates", [[judged(RUNNING)], [judged()], [judged(PASSED), judged(RUNNING)]])
def test_1028_wait_polls_a_pending_verdict_as_before(gates: list[Any]) -> None:
    assert polls(gates)


def test_1310_wait_polls_while_a_base_check_reruns_a_failure() -> None:
    rerunning = judged(PASSED, base_pending=("test rerunning on main@ba5e012",))
    assert rerunning.verdict == gate.PENDING
    assert polls([rerunning])


# D-52, then D-67: a person's draft pull request belongs to them; the App's own is resumed (#914)


def test_673_a_green_draft_is_left_to_its_author(tmp_path: Path, directed: Path) -> None:
    proc = run_gate(tmp_path, directed, {7: pr(login="amy", draft=True)}, "--bot-login", BOT)
    assert proc.returncode == gate.DRAFT == 8, proc.stdout + proc.stderr
    assert proc.stdout.splitlines() == [
        f"#7 DRAFT state=OPEN mergeable=MERGEABLE base=main head={HEAD_SHA} checks=1 green=1 pending=0 failed=0",
        "  draft: left to its author until marked ready (D-67)",
    ]


@pytest.mark.parametrize("flags", [(), ("--bot-login", "other-app[bot]")])
def test_914_a_draft_without_the_bot_login_stays_its_authors(
    tmp_path: Path, directed: Path, flags: tuple[str, ...]
) -> None:
    """#914: an App draft read without --bot-login, or by another bot's, is anyone's draft"""
    proc = run_gate(tmp_path, directed, {7: pr(draft=True)}, *flags)
    assert proc.returncode == 8 and proc.stdout.endswith("  draft: left to its author until marked ready (D-67)\n")


def test_914_the_apps_own_draft_says_to_mark_it_ready(tmp_path: Path, directed: Path) -> None:
    """#914 (D-67): a draft the --bot-login authored still exits 8, its line telling the gate's
    session to mark it ready once nothing it waits on is open; its plan is still not read"""
    proc = run_gate(tmp_path, directed, {7: pr(body="none", draft=True)}, "--bot-login", BOT)
    assert proc.returncode == gate.DRAFT == 8, proc.stdout + proc.stderr
    assert proc.stdout.splitlines() == [
        f"#7 DRAFT state=OPEN mergeable=MERGEABLE base=main head={HEAD_SHA} checks=1 green=1 pending=0 failed=0",
        "  draft: the App's own, no session owns it: once nothing it waits on is open, mark it ready"
        " (gh pr ready 7, through shipmill gh) and run the gate again (D-67)",
    ]


def test_673_a_draft_is_judged_for_nothing_else(tmp_path: Path, directed: Path) -> None:
    """no plan, a protected file, a conflict, a failed check: still its author's, and the
    maintainer's accepting answer changes nothing"""
    draft = pr(body="none", files=("src/land.py",), draft=True)
    draft["mergeable"] = "CONFLICTING"
    draft["statusCheckRollup"] = [{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}]
    for threads in (None, {7: accepting()}):
        proc = run_gate(tmp_path, directed, {7: draft}, "--bot-login", BOT, threads=threads)
        assert proc.returncode == 8, proc.stdout + proc.stderr
        assert proc.stdout.startswith("#7 DRAFT state=OPEN mergeable=CONFLICTING")
        assert "refused:" not in proc.stdout and "needs-decision:" not in proc.stdout


def test_673_a_closed_draft_reads_blocked(tmp_path: Path, directed: Path) -> None:
    closed = pr(draft=True)
    closed["state"] = "CLOSED"
    proc = run_gate(tmp_path, directed, {7: closed})
    assert proc.returncode == 4, proc.stdout + proc.stderr


def test_673_a_draft_reads_neither_its_files_nor_its_zones(tmp_path: Path, agents: Path) -> None:
    record = classify_as(tmp_path, {7: [DIRECTION_ZONE]})
    proc = run_gate(tmp_path, agents, {7: pr(files=tuple(f"src/{n}.py" for n in range(150)), draft=True)})
    assert proc.returncode == 8, proc.stdout + proc.stderr
    assert uvx_calls(record) == []
    calls = [json.loads(line)["args"] for line in (tmp_path / "gh-calls").read_text().splitlines()]
    assert [c[:2] for c in calls] == [["pr", "view"]]


def test_673_draft_ranks_above_blocked_and_below_needs_decision(tmp_path: Path, directed: Path) -> None:
    conflicting = pr()
    conflicting["mergeable"] = "CONFLICTING"
    proc = run_gate(tmp_path, directed, {7: conflicting, 8: pr(draft=True)})
    assert proc.returncode == 8, proc.stdout + proc.stderr
    held = run_gate(tmp_path, directed, {7: pr(draft=True), 8: pr(files=("src/land.py",))})
    assert held.returncode == 5, held.stdout + held.stderr


def test_a_gh_failure_is_a_refusal(tmp_path: Path, directed: Path) -> None:
    """In process, every gh read failing as a gh that exits 1 (#3141)"""

    def answer(fake: dict[str, Any], args: list[str], sys: Any, print: Any) -> None:
        sys.exit("no such PR")

    fakes = tmp_path / "fakes"
    fakes.mkdir()
    env = {**os.environ, "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"])}
    execute = in_process({}, tmp_path / "gh-calls", env, directed, answer)
    failed = gate_in_process(["9", "--checkout", str(directed)], execute, env, directed)
    assert failed.returncode == 2
    assert failed.stderr == "pr_gate: gh failed for #9: no such PR\n"


def test_a_checkout_of_another_repo_is_not_read(tmp_path: Path, directed: Path) -> None:
    proc = run_gate(tmp_path, directed, {7: pr(body="none", files=("src/land.py",))}, "--agent", "-R", "other/repo")
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY)
    assert "is not a checkout of other/repo; REVIEW.md and the direction unread" in proc.stderr


@pytest.mark.parametrize("repo", ["demo/app", "Demo/App", "github.com/demo/app"])
def test_a_checkout_of_the_repo_r_names_is_read_whatever_its_case(tmp_path: Path, directed: Path, repo: str) -> None:
    """GitHub names ignore case, and gh takes [HOST/]OWNER/NAME: neither skips the direction"""
    git(directed, "remote", "set-url", "origin", "git@github.com:Demo/App.git")
    proc = run_gate(tmp_path, directed, {7: pr(body="none")}, "--bot-login", BOT, "-R", repo)
    assert proc.returncode == 6, proc.stdout + proc.stderr
    assert proc.stderr == ""


def test_a_subdirectory_review_md_glob_also_matches_relative_to_its_folder(tmp_path: Path) -> None:
    """`shipmill review protect --dir skills github-pr-triage/**` writes a glob under skills/"""
    sub = "## Protected areas\n\n- `github-pr-triage/**`: it merges\n"
    work = checkout(tmp_path, {"skills/REVIEW.md": sub})
    proc = run_gate(tmp_path, work, {7: pr(files=("skills/github-pr-triage/scripts/pr_gate.py",))})
    assert proc.returncode == 5, proc.stdout
    assert "matches `github-pr-triage/**` (skills/REVIEW.md): it merges" in proc.stdout
    assert run_gate(tmp_path, work, {7: pr(files=("skills/other/x.py",))}).returncode == 0


# S-030-11, S-030-12: the decision policy's zones, from `shipmill zone classify`

AGENTS = '[agents]\nprompt = "/t"\n'
PLUGIN_VERSION = json.loads((SCRIPT.parents[3] / ".claude-plugin" / "plugin.json").read_text())["version"]
FAKE_UVX = """#!{python}
import json, os, sys
here = os.path.dirname(os.path.abspath(sys.argv[0]))
with open(os.path.join(here, "uvx-calls"), "a") as calls:
    calls.write(json.dumps(sys.argv[1:]) + "\\n")
args = sys.argv[1:]
zones = json.loads(open(os.path.join(here, "zones.json")).read())
number = args[args.index("--pr") + 1]
if number not in zones:
    sys.exit("classify failed for #" + number)
print(json.dumps({{"level": None, "zones": zones[number], "candidates": []}}))
"""
DIRECTION_ZONE = {
    "zone": "direction",
    "level": "never",
    "reason": "docs/product.md edits the product's direction, which only the maintainer changes (D-34)",
}
PROTECTED_ZONE = {
    "zone": "protected",
    "level": "ask",
    "reason": "src/land.py matches `src/land.py` (REVIEW.md): pushes",
}
SECURITY_ZONE = {"zone": "security", "level": "notify", "reason": ".github/workflows/ci.yml is under .github/"}


def classify_as(tmp_path: Path, zones: dict[int, list[dict[str, str]]]) -> Path:
    """A uvx on the gate's PATH whose `shipmill zone classify` prints zones; its calls are recorded"""
    fakes = tmp_path / "fakes"
    fakes.mkdir(exist_ok=True)
    uvx = fakes / "uvx"
    uvx.write_text(FAKE_UVX.format(python=sys.executable), encoding="utf-8")
    uvx.chmod(0o700)
    (fakes / "zones.json").write_text(json.dumps({str(n): z for n, z in zones.items()}), encoding="utf-8")
    return fakes / "uvx-calls"


def uvx_calls(record: Path) -> list[list[str]]:
    return [json.loads(line) for line in record.read_text().splitlines()] if record.exists() else []


@pytest.fixture(scope="module")
def agents_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("agents")
    checkout(base, {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW, ".github/shipmill.toml": AGENTS})
    return base


@pytest.fixture
def agents(tmp_path: Path, agents_template: Path) -> Path:
    """checkout() with the direction, a REVIEW.md, and [agents], copied from one built once"""
    copy_tree(agents_template, tmp_path)
    return tmp_path / "work"


def test_s030_11_a_never_zone_is_maintainer_only_with_or_without_acceptance(tmp_path: Path, agents: Path) -> None:
    """D-48: the maintainer's accepting answer on GitHub doesn't lift a never zone"""
    record = classify_as(tmp_path, {7: [DIRECTION_ZONE]})
    for threads in (None, {7: accepting()}):
        proc = run_gate(tmp_path, agents, {7: pr(files=("docs/product.md",))}, "--bot-login", BOT, threads=threads)
        assert proc.returncode == gate.MAINTAINER_ONLY == 7, proc.stdout + proc.stderr
        lines = proc.stdout.splitlines()
        assert lines[0].startswith("#7 MAINTAINER_ONLY state=OPEN")
        assert lines[1:] == [f"  maintainer-only: direction: {DIRECTION_ZONE['reason']}"]  # the D-34 ask is classify's
    [call, _] = uvx_calls(record)
    assert call == [
        f"shipmill=={PLUGIN_VERSION}", "--repo", str(agents), "zone", "classify", "--pr", "7",
        "--ref", "origin/main", "--json",
    ]  # fmt: skip


def test_s030_11_maintainer_only_ranks_above_needs_decision_and_below_refused(tmp_path: Path, agents: Path) -> None:
    classify_as(tmp_path, {7: [DIRECTION_ZONE], 8: [PROTECTED_ZONE], 9: []})
    held = run_gate(tmp_path, agents, {7: pr(), 8: pr()}, "--bot-login", BOT)
    assert held.returncode == 7, held.stdout + held.stderr
    refused = run_gate(tmp_path, agents, {7: pr(), 9: pr(body="none")}, "--bot-login", BOT)
    assert refused.returncode == 6, refused.stdout + refused.stderr
    assert [line.split()[1] for line in refused.stdout.splitlines() if line.startswith("#")] == [
        "MAINTAINER_ONLY",
        "REFUSED",
    ]


# #2341: --park labels a MAINTAINER_ONLY PR role:maintainer and assigns the maintainer, so
# watch_state.py parks it as WITH_PERSON and the gate stops handing it to sessions

FAKE_PARK_UVX = """#!{python}
import json, os, sys
here = os.path.dirname(os.path.abspath(sys.argv[0]))
with open(os.path.join(here, "uvx-calls"), "a") as calls:
    calls.write(json.dumps(sys.argv[1:]) + "\\n")
args = sys.argv[1:]
if "classify" in args:
    zones = json.loads(open(os.path.join(here, "zones.json")).read())
    print(json.dumps({{"level": None, "zones": zones[args[args.index("--pr") + 1]], "candidates": []}}))
elif "roles" in args:
    print(open(os.path.join(here, "roles.json")).read())
elif args[3:6] == ["gh", "pr", "edit"]:
    sys.exit(open(os.path.join(here, "edit-exit")).read().strip() or 0)
else:
    sys.exit("unexpected uvx call: " + " ".join(args))
"""


def park_as(tmp_path: Path, zones: dict[int, list[dict[str, str]]], users: list[str], edit: str = "") -> Path:
    """A uvx whose classify prints zones, whose `roles --json` names users as the maintainer's, and
    whose `gh pr edit` exits with edit's message (empty: 0); its calls are recorded"""
    record = classify_as(tmp_path, zones)
    fakes = record.parent
    (fakes / "uvx").write_text(FAKE_PARK_UVX.format(python=sys.executable), encoding="utf-8")
    roles = {"roles": {"maintainer": {"users": users, "teams": [], "fallback": False}}, "refused": []}
    (fakes / "roles.json").write_text(json.dumps(roles), encoding="utf-8")
    (fakes / "edit-exit").write_text(edit, encoding="utf-8")
    return record


def parked_pr(labels: tuple[str, ...] = (), assignees: tuple[str, ...] = ()) -> dict[str, Any]:
    found = pr(files=("docs/product.md",), labels=labels)
    found["assignees"] = [{"login": login} for login in assignees]
    return found


def test_2341_park_labels_and_assigns_a_maintainer_only_pr(tmp_path: Path, agents: Path) -> None:
    record = park_as(tmp_path, {7: [DIRECTION_ZONE]}, ["romamo"])
    git(agents, "remote", "set-url", "origin", "git@github.com:demo/app.git")  # so -R names this checkout's repo
    proc = run_gate(tmp_path, agents, {7: parked_pr()}, "--bot-login", BOT, "--park", "-R", "demo/app")
    assert proc.returncode == gate.MAINTAINER_ONLY == 7, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [
        f"  maintainer-only: direction: {DIRECTION_ZONE['reason']}",
        "  parked: labelled role:maintainer and assigned `@romamo`; it waits on their hand merge (#2341)",
    ]
    _, roles, edit = uvx_calls(record)
    assert roles == [f"shipmill=={PLUGIN_VERSION}", "--repo", str(agents), "roles", "--json"]
    assert edit == [
        f"shipmill=={PLUGIN_VERSION}", "--repo", str(agents), "gh", "pr", "edit", "7", "-R", "demo/app",
        "--add-label", "role:maintainer", "--add-assignee", "romamo",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("labels", "assignees", "edit"),
    [
        (("Role:Maintainer",), ("someone",), ["--add-assignee", "romamo"]),
        (("bug",), ("RomaMo",), ["--add-label", "role:maintainer"]),
    ],
)
def test_2341_park_adds_only_what_the_pr_lacks(
    tmp_path: Path, agents: Path, labels: tuple[str, ...], assignees: tuple[str, ...], edit: list[str]
) -> None:
    record = park_as(tmp_path, {7: [DIRECTION_ZONE]}, ["romamo"])
    pull = parked_pr(labels, assignees)
    proc = run_gate(tmp_path, agents, {7: pull}, "--bot-login", BOT, "--park")
    assert proc.returncode == 7, proc.stdout + proc.stderr
    assert uvx_calls(record)[-1][3:] == ["gh", "pr", "edit", "7", *edit]


@pytest.mark.parametrize("label", ["role:maintainer", "human"])
def test_2341_park_leaves_a_pr_carrying_both_as_it_is(tmp_path: Path, agents: Path, label: str) -> None:
    record = park_as(tmp_path, {7: [DIRECTION_ZONE]}, ["romamo"])
    proc = run_gate(tmp_path, agents, {7: parked_pr((label,), ("romamo",))}, "--bot-login", BOT, "--park")
    assert proc.returncode == 7, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[-1] == (
        "  parked: left as it is: labelled role:maintainer and assigned `@romamo`; it waits on their hand merge"
    )
    assert [c[3] for c in uvx_calls(record)] == ["zone", "roles"]  # no edit


def test_2341_park_writes_nothing_for_another_verdict_or_without_the_flag(tmp_path: Path, agents: Path) -> None:
    record = park_as(tmp_path, {7: [DIRECTION_ZONE], 8: [PROTECTED_ZONE]}, ["romamo"])
    asked = run_gate(tmp_path, agents, {8: parked_pr()}, "--bot-login", BOT, "--park")
    assert asked.returncode == 5, asked.stdout + asked.stderr
    plain = run_gate(tmp_path, agents, {7: parked_pr()}, "--bot-login", BOT)
    assert plain.returncode == 7 and "parked:" not in plain.stdout
    assert [c[3] for c in uvx_calls(record)] == ["zone", "zone"]


@pytest.mark.parametrize(
    ("users", "edit", "said"),
    [
        ([], "", "names no maintainer user to assign"),
        (["romamo"], "shipmill gh: the App isn't available here", "the App isn't available here"),
    ],
)
def test_2341_park_stops_when_it_cant_park(
    tmp_path: Path, agents: Path, users: list[str], edit: str, said: str
) -> None:
    park_as(tmp_path, {7: [DIRECTION_ZONE]}, users, edit)
    proc = run_gate(tmp_path, agents, {7: parked_pr()}, "--bot-login", BOT, "--park")
    assert (proc.returncode, proc.stdout) == (2, ""), proc.stderr
    assert said in proc.stderr


# #2712: --park also parks a reviewed PR held PENDING only by zero checks in a repository whose
# default branch has no workflow on pull_request, pull_request_target, or merge_group; the
# verdict and the exit code stay PENDING (#1776)

NO_CI_PARKED = (
    "  parked: labelled role:maintainer and assigned `@romamo`; no workflow under .github/workflows/ runs on"
    " pull_request, pull_request_target, or merge_group, so its head gets no checks: it waits on pull-request"
    " CI or their hand merge (#2712)"
)
NO_CHECKS = f"  no checks: none ran on {HEAD_SHA[:7]}; a repository that runs no CI on pull requests stays PENDING"


def unchecked_pr() -> dict[str, Any]:
    """An agent's PR whose head ran no checks, as no pull-request CI leaves it"""
    found = pr()
    found["statusCheckRollup"] = []
    found["assignees"] = []
    return found


def test_2712_park_parks_a_reviewed_pr_with_no_checks_in_a_repo_without_pr_ci(tmp_path: Path, agents: Path) -> None:
    record = park_as(tmp_path, {7: []}, ["romamo"])
    reviews = {7: [recorded("merge")]}
    proc = run_gate(tmp_path, agents, {7: unchecked_pr()}, "--bot-login", BOT, "--park", reviews=reviews)
    assert proc.returncode == gate.PENDING == 3, proc.stdout + proc.stderr
    lines = proc.stdout.splitlines()
    assert lines[0].startswith("#7 PENDING state=OPEN")
    assert lines[1:] == [NO_CHECKS, NO_CI_PARKED]
    assert uvx_calls(record)[-1][3:] == [
        "gh", "pr", "edit", "7", "--add-label", "role:maintainer", "--add-assignee", "romamo",
    ]  # fmt: skip


def test_2712_without_park_the_reviewed_pr_with_no_checks_is_left_as_it_is(tmp_path: Path, agents: Path) -> None:
    record = park_as(tmp_path, {7: []}, ["romamo"])
    proc = run_gate(tmp_path, agents, {7: unchecked_pr()}, "--bot-login", BOT, reviews={7: [recorded("merge")]})
    assert (proc.returncode, proc.stdout.splitlines()[1:]) == (gate.PENDING, [NO_CHECKS])
    assert [c[3] for c in uvx_calls(record)] == ["zone"]


@pytest.mark.parametrize(
    "reviews",
    [
        [],  # unreviewed
        [recorded("refuse")],
        [recorded("merge", writer=AUTHOR)],  # written by the session that pushed it (spec 118)
        [recorded("merge", commit="0" * 40)],  # of another head
    ],
)
def test_2712_park_leaves_a_pr_without_a_counting_review_record(
    tmp_path: Path, agents: Path, reviews: list[dict[str, Any]]
) -> None:
    record = park_as(tmp_path, {7: []}, ["romamo"])
    proc = run_gate(tmp_path, agents, {7: unchecked_pr()}, "--bot-login", BOT, "--park", reviews={7: reviews})
    assert (proc.returncode, proc.stdout.splitlines()[1:]) == (gate.PENDING, [NO_CHECKS]), proc.stderr
    assert [c[3] for c in uvx_calls(record)] == ["zone"]


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("ci.yml", "on: pull_request\njobs: {}\n"),
        ("ci.yaml", "name: CI\non: [push, pull_request_target]\n"),
        ("ci.yml", "on:\n  - push\n  - merge_group\n"),
        ("ci.yml", "'on':\n  push:\n    branches: [main]\n  pull_request:\n    types: [opened]\n"),
        # shapes the trigger reading doesn't parse: a mention of the event is read as running (Q-1)
        ("ci.yml", "on: {pull_request: {branches: [main]}, push: {}}\n"),
        ("ci.yml", 'on:\n  "pull_request":\n    branches: [main]\n'),
        ("ci.yml", "on: [\n  push,\n  merge_group\n]\n"),
        ("ci.yml", "﻿on: pull_request_target\n"),
    ],
)
def test_2712_park_leaves_a_pr_with_no_checks_in_a_repo_with_pr_ci(tmp_path: Path, name: str, text: str) -> None:
    files = {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW, ".github/shipmill.toml": AGENTS}
    work = checkout(tmp_path, {**files, f".github/workflows/{name}": text})
    record = park_as(tmp_path, {7: []}, ["romamo"])
    reviews = {7: [recorded("merge")]}
    proc = run_gate(tmp_path, work, {7: unchecked_pr()}, "--bot-login", BOT, "--park", reviews=reviews)
    assert (proc.returncode, proc.stdout.splitlines()[1:]) == (gate.PENDING, [NO_CHECKS]), proc.stderr
    assert [c[3] for c in uvx_calls(record)] == ["zone"]


def test_2712_park_leaves_a_pr_with_a_check_pending_or_failing(tmp_path: Path, agents: Path) -> None:
    for state, conclusion, code in (("IN_PROGRESS", None, gate.PENDING), ("COMPLETED", "FAILURE", gate.FAILED)):
        record = park_as(tmp_path, {7: []}, ["romamo"])
        pull = unchecked_pr()
        pull["statusCheckRollup"] = [{"name": "test", "status": state, "conclusion": conclusion}]
        proc = run_gate(tmp_path, agents, {7: pull}, "--bot-login", BOT, "--park", reviews={7: [recorded("merge")]})
        assert proc.returncode == code, proc.stdout + proc.stderr
        assert "parked:" not in proc.stdout
        assert [c[3] for c in uvx_calls(record)] == ["zone"]
        record.unlink()


def test_2712_a_workflow_called_only_by_others_is_no_pr_ci(tmp_path: Path) -> None:
    files = {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW, ".github/shipmill.toml": AGENTS}
    work = checkout(tmp_path, {**files, ".github/workflows/reuse.yml": "on:\n  workflow_call:\n"})
    park_as(tmp_path, {7: []}, ["romamo"])
    reviews = {7: [recorded("merge")]}
    proc = run_gate(tmp_path, work, {7: unchecked_pr()}, "--bot-login", BOT, "--park", reviews=reviews)
    assert (proc.returncode, proc.stdout.splitlines()[1:]) == (gate.PENDING, [NO_CHECKS, NO_CI_PARKED])


def test_s030_12_an_ask_zone_needs_a_decision_until_the_maintainer_accepts(tmp_path: Path, agents: Path) -> None:
    classify_as(tmp_path, {7: [PROTECTED_ZONE]})
    proc = run_gate(tmp_path, agents, {7: pr(files=("src/land.py",))}, "--bot-login", BOT)
    assert proc.returncode == 5, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [f"  needs-decision: protected: {PROTECTED_ZONE['reason']}"]
    # the maintainer's accepting answer on GitHub (spec 055)
    accepted = protected(tmp_path, agents, pr(files=("src/land.py",)), accepting())
    assert (accepted.returncode, accepted.stdout) == (0, MAIN_READY)
    failing = pr(files=("src/land.py",))
    failing["statusCheckRollup"] = [{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}]
    ci = protected(tmp_path, agents, failing, accepting())
    assert ci.returncode == 1, ci.stdout  # CI alone judges it
    assert ci.stdout.splitlines()[1:] == ["  failed: test (FAILURE)"]


DEPLOY_WORKFLOW = ".github/workflows/deploy.yml"


def printed_zones(found: Classification) -> list[dict[str, Any]]:
    """What the gate reads of each zone `zone classify --json` prints"""
    return [{"zone": z.zone.value, "level": z.level.value, "reason": z.reason} for z in found.zones]


def test_s063_8_a_deploy_step_zone_needs_a_decision_until_the_maintainer_accepts(tmp_path: Path, agents: Path) -> None:
    """The zone and its reason as shipmill's own classify gives them, at the default levels"""
    text = "on: workflow_dispatch\njobs:\n  deploy:\n    environment: production\n    runs-on: x\n"
    policy = read_settings(loads(POLICY, "base"), "base")
    found = classify_paths(ChangeBase(policy, {}, None, {DEPLOY_WORKFLOW: text}), [RepoPath(DEPLOY_WORKFLOW)])
    zones = printed_zones(found)
    [deploy] = [z for z in zones if z["zone"] == "deploy-step"]
    assert deploy["level"] == "ask"
    classify_as(tmp_path, {7: zones})
    proc = run_gate(tmp_path, agents, {7: pr(files=(DEPLOY_WORKFLOW,))}, "--bot-login", BOT)
    assert proc.returncode == gate.NEEDS_DECISION == 5, proc.stdout + proc.stderr
    assert f"  needs-decision: deploy-step: {deploy['reason']}" in proc.stdout.splitlines()
    accepted = protected(tmp_path, agents, pr(files=(DEPLOY_WORKFLOW,)), accepting())  # the answer (spec 055)
    assert accepted.returncode == 0, accepted.stdout + accepted.stderr
    assert accepted.stdout.startswith(MAIN_READY)


def test_s030_12_a_notify_zone_keeps_the_ci_verdict_and_prints_a_notify_line(tmp_path: Path, agents: Path) -> None:
    classify_as(tmp_path, {7: [SECURITY_ZONE, {"zone": "protected", "level": "act", "reason": "x"}]})
    proc = run_gate(tmp_path, agents, {7: pr(files=(".github/workflows/ci.yml",))}, "--bot-login", BOT)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout == MAIN_READY + f"  notify: security: {SECURITY_ZONE['reason']}\n"  # an act zone prints nothing
    failing = pr(files=(".github/workflows/ci.yml",))
    failing["statusCheckRollup"] = [{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}]
    ci = run_gate(tmp_path, agents, {7: failing}, "--bot-login", BOT)
    assert ci.returncode == 1
    assert ci.stdout.splitlines()[1:] == ["  failed: test (FAILURE)", f"  notify: security: {SECURITY_ZONE['reason']}"]


DIRECTION_ASK = (
    f"#7 NEEDS_DECISION state=OPEN mergeable=MERGEABLE base=main head={HEAD_SHA} checks=1 green=1 pending=0 failed=0\n"
    "  needs-decision: docs/product.md edits the product's direction, which only the maintainer changes (D-34)\n"
)


@pytest.mark.parametrize("config", [None, "[release]\n", "# [agents]\n"])
def test_s030_12_without_agents_on_the_base_a_direction_edit_gates_as_before(
    tmp_path: Path, config: str | None
) -> None:
    files = {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW}
    work = checkout(tmp_path, files if config is None else {**files, ".github/shipmill.toml": config})
    (work / ".github").mkdir(exist_ok=True)
    (work / ".github" / "shipmill.toml").write_text(AGENTS)  # the working tree's config is not the base's
    record = classify_as(tmp_path, {7: [DIRECTION_ZONE]})
    proc = run_gate(tmp_path, work, {7: pr(files=("docs/product.md",))}, "--bot-login", BOT)
    assert (proc.returncode, proc.stdout, proc.stderr) == (5, DIRECTION_ASK, "")
    assert uvx_calls(record) == []


def test_s171_9_a_stray_key_on_the_default_branch_leaves_the_gate_judging(tmp_path: Path, agents: Path) -> None:
    """Spec 171 section 5: `zone classify` itself, run on the base the gate names, whose config holds
    a key shipmill doesn't know, gives the zones the gate judges an agent's pull request by"""
    based(tmp_path, agents, "zzz = 1\n" + POLICY + "\n" + AGENTS + "state_labels = true\n")
    pulls = decide_cli.FakePulls((FileChange("src/x.py", "modified", "@@ -1 +1 @@\n+x"),))
    reads = Reads(pulls, FakeReads(), None)
    argv = ["--repo", str(agents), "--pr", "7", "--ref", "origin/main"]
    found = answer(command(zone_classify, *argv, reads=lambda root: reads))
    assert [r["key"] for r in found["refused"]] == ["top level zzz", "[agents] state_labels"]
    record = classify_as(tmp_path, {7: found["zones"]})
    proc = run_gate(tmp_path, agents, {7: pr()}, "--bot-login", BOT)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert uvx_calls(record)[0][-6:] == ["classify", "--pr", "7", "--ref", "origin/main", "--json"]


def test_s030_11_a_failing_classify_stops_the_gate(tmp_path: Path, agents: Path) -> None:
    classify_as(tmp_path, {})
    proc = run_gate(tmp_path, agents, {7: pr()}, "--bot-login", BOT)
    assert proc.returncode == 2
    assert "zone classify --pr 7 --ref origin/main --json` failed for #7: classify failed for #7" in proc.stderr
    assert (
        f"shipmill=={PLUGIN_VERSION} is the release the plugin pins: if PyPI doesn't serve it yet, wait for its "
        "publish, or pass --tool <path or URL> to run another shipmill" in proc.stderr
    )  # the fix is named (Q-1)
    tool = run_gate(tmp_path, agents, {7: pr()}, "--bot-login", BOT, "--tool", "./shipmill")
    assert tool.returncode == 2
    assert (
        "failed for #7: classify failed for #7; check that --tool ./shipmill is a shipmill uvx can run" in tool.stderr
    )


OLDER_UVX = """#!{python}
import json, sys
said = {{"code": "BAD_ARGUMENTS", "message": "shipmill has no command " + repr(sys.argv[-7]), "fix": "", "next": "you"}}
print(json.dumps({{"ok": False, "command": "shipmill", "refusals": [said]}}))
sys.exit(2)
"""


def test_3827_an_older_shipmill_stops_the_gate_naming_the_fix(tmp_path: Path, agents: Path) -> None:
    """The gate's code newer than the shipmill it runs: a checkout past its last release, or an old --tool"""
    classify_as(tmp_path, {7: []})
    (tmp_path / "fakes" / "uvx").write_text(OLDER_UVX.format(python=sys.executable), encoding="utf-8")
    for given, fix in (
        ((), f"shipmill=={PLUGIN_VERSION} is older than this gate, as in a checkout newer than its last release"),
        (("--tool", "./old"), "--tool ./old is a shipmill older than this gate: name one that has `zone classify`"),
    ):
        proc = run_gate(tmp_path, agents, {7: pr()}, "--bot-login", BOT, *given)
        assert (proc.returncode, proc.stdout) == (2, ""), proc.stderr
        assert "shipmill has no command 'zone'" in proc.stderr and fix in proc.stderr


@pytest.mark.skipif(shutil.which("uvx", path="/usr/bin:/bin") is not None, reason="uvx is on the gate's PATH")
def test_s030_11_without_uvx_the_gate_stops_naming_the_fix(tmp_path: Path, agents: Path) -> None:
    proc = run_gate(tmp_path, agents, {7: pr()}, "--bot-login", BOT)
    assert (proc.returncode, proc.stdout) == (2, "")
    assert "uvx is not on PATH" in proc.stderr
    assert "install uv, https://docs.astral.sh/uv/" in proc.stderr


def test_s030_11_a_zone_the_gate_doesnt_know_stops_it() -> None:
    with pytest.raises(GateError, match="zone 'nope' at 'never'"):
        parse_zones(json.dumps({"zones": [{"zone": "nope", "level": "never", "reason": "x"}]}), 7)
    with pytest.raises(GateError, match="no zones list"):
        parse_zones("{}", 7)


def part_zones(config: str, *paths: str) -> list[dict[str, Any]]:
    """The zones shipmill's own classify gives the paths, the base holding config and a REVIEW.md
    that protects src/land.py, as `zone classify --json` prints them"""
    areas = protected_areas("## Protected areas\n\n- `src/land.py`: pushes\n", "REVIEW.md")
    policy = read_settings(loads(POLICY + config, "base"), "base")
    found = classify_paths(ChangeBase(policy, {"REVIEW.md": tuple(areas)}, None), [RepoPath(p) for p in paths])
    return printed_zones(found)


def test_s057_9_a_protected_part_at_never_is_maintainer_only(tmp_path: Path, agents: Path) -> None:
    zones = part_zones('\n[decisions.paths.protected]\n"src/land.py" = "never"\n', "src/land.py")
    assert [(z["zone"], z["level"]) for z in zones] == [("protected", "never")]
    classify_as(tmp_path, {7: zones})
    proc = protected(tmp_path, agents, pr(files=("src/land.py",)), accepting())  # no answer lifts it (D-48)
    assert proc.returncode == gate.MAINTAINER_ONLY == 7, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [
        "  maintainer-only: protected: src/land.py matches `src/land.py` (REVIEW.md): pushes"
        ' (never by [decisions.paths.protected] "src/land.py")'
    ]


def test_s057_9_a_security_part_at_notify_keeps_the_ci_verdict_and_prints_a_notify_line(
    tmp_path: Path, agents: Path
) -> None:
    ci = ".github/workflows/ci.yml"
    zones = part_zones('\n[decisions.paths.security]\n".github/workflows/**" = "notify"\n', ci)
    assert [(z["zone"], z["level"]) for z in zones] == [("security", "notify")]
    classify_as(tmp_path, {7: zones})
    notify = f'  notify: security: {ci} is under .github/ (notify by [decisions.paths.security] ".github/workflows/**")'
    proc = run_gate(tmp_path, agents, {7: pr(files=(ci,))}, "--bot-login", BOT)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY + notify + "\n"), proc.stderr
    failing = pr(files=(ci,))
    failing["statusCheckRollup"] = [{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}]
    red = run_gate(tmp_path, agents, {7: failing}, "--bot-login", BOT)
    assert red.returncode == 1
    assert red.stdout.splitlines()[1:] == ["  failed: test (FAILURE)", notify]


def test_s030_11_tool_runs_classify_from_another_shipmill(tmp_path: Path, agents: Path) -> None:
    record = classify_as(tmp_path, {7: []})
    proc = run_gate(tmp_path, agents, {7: pr()}, "--bot-login", BOT, "--tool", "git+https://example.com/x")
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert uvx_calls(record)[0][:3] == ["--from", "git+https://example.com/x", "shipmill"]


# The parts, without gh


@pytest.mark.parametrize(
    ("glob", "path", "hit"),
    [
        ("src/land.py", "src/land.py", True),
        ("src/land.py", "src/land.pyc", False),
        ("skills/**", "skills/a/b.py", True),
        ("docs/product", "docs/product/goals.md", True),
        ("*.lock", "a/uv.lock", True),
        ("src/*.py", "tests/x.py", False),
    ],
)
def test_a_glob_matches_as_decisions_scopes_do(glob: str, path: str, hit: bool) -> None:
    assert matches(glob, path) is hit


@pytest.mark.parametrize(
    ("glob", "path", "hit"),
    [
        ("**/secrets.py", "a/secrets.py", True),
        ("**/secrets.py", "a/b/secrets.py", True),
        ("**/secrets.py", "secrets.py", True),
        ("**/*.tf", "main.tf", True),
        ("**/migrations/**", "migrations/1.py", True),
        ("**/migrations/**", "a/migrations/b/1.py", True),
        ("src/**/auth.py", "src/auth.py", True),
        ("src/**/auth.py", "src/a/auth.py", True),
        ("**/src/**/auth.py", "src/auth.py", True),
        ("**/src/**/auth.py", "a/src/auth.py", True),
        ("**/**/auth.py", "auth.py", True),
        ("**/secrets.py", "my_secrets.py", False),
        ("**/migrations/**", "migrations.py", False),
        ("src/**/auth.py", "auth.py", False),
        ("src/**/auth.py", "srcauth.py", False),
        ("src/a**/auth.py", "src/auth.py", False),  # `**` that is only part of a folder's name
        ("*/secrets.py", "secrets.py", False),  # one star keeps its slash
    ],
)
def test_3829_two_stars_and_a_slash_match_no_folder_too(glob: str, path: str, hit: bool) -> None:
    """As git reads them: at any depth, the root included"""
    assert matches(glob, path) is hit


@pytest.mark.parametrize(
    ("serves", "problem"),
    [
        ("G-1, G-3", None),
        ("quality bar", None),
        ("", "`Serves:` is empty"),
        ("Q-6", None),
        ("quality bar (Q-6)", None),
        ("G-2, Q-4", None),
        ("quality bar (Q-4, Q-6)", None),
        ("G-2, quality bar (Q-4, Q-6)", None),
        ("N-1", "`Serves:` names 'N-1'; it names goal ids (G-n), `quality bar`, or quality-bar ids (Q-n)"),
        ("G-1, G-7", "`Serves:` names G-7, which docs/product.md doesn't list"),
        ("Q-9", "`Serves:` names Q-9, which docs/product.md doesn't list"),
        ("quality bar (Q-9)", "`Serves:` names Q-9, which docs/product.md doesn't list"),
        ("quality bar (X)", "`Serves:` names 'X' in `quality bar (...)`; it holds quality-bar ids (Q-n)"),
        ("quality bar (G-2)", "`Serves:` names 'G-2' in `quality bar (...)`"),
        ("quality bar ()", "`Serves:` names '' in `quality bar (...)`"),
        ("quality bar (Q-4", "`Serves:` names 'quality bar (Q-4'"),
    ],
)
def test_s024_7_serves_names_listed_goals_or_the_quality_bar(serves: str, problem: str | None) -> None:
    """#1016: a listed quality-bar id serves too, alone or as `quality bar (Q-n[, Q-m])`"""
    body = PLAN.replace("- Serves: G-3", f"- Serves: {serves}")
    found = plan_problems(body, frozenset({"G-1", "G-2", "G-3", "N-1", "Q-1", "Q-4", "Q-6"}))
    if problem is None:
        assert found == []
    else:
        assert len(found) == 1 and found[0].startswith(problem), found


def test_s024_7_every_plan_field_is_required() -> None:
    body = PLAN.replace("- Proof: tests/test_app.py\n", "")
    assert plan_problems(body, frozenset({"G-3"})) == ["the plan has no `Proof:` line"]


def test_a_plan_inside_a_code_fence_is_not_a_plan() -> None:
    body = "```\n## Plan\n- Serves: G-3\n```\n"
    assert plan_problems(body, frozenset({"G-3"}))[0].startswith("no `## Plan` section")


# Spec 055: the maintainer's acceptance is read from the answer on GitHub


def question(head: str | None = HEAD_SHA) -> str:
    """A needs-decision question asked at head, as `shipmill decision ask` writes it: its `CI on
    <sha7>` line (#1028) and the full head in its needs-decision marker's head key; None names no
    head"""
    return questions.question(head=head)


def unmarked_question(head: str) -> str:
    """A pull request's question whose needs-decision marker names no head: its `CI on <sha7>`
    line alone"""
    with_head = question_family.pair("needs-decision", to=questions.MAINTAINER, head=head)
    return question(head).replace(with_head, question_family.pair("needs-decision", to=questions.MAINTAINER))


QUESTION = question()
PROTECTED_ASK = "  needs-decision: src/land.py matches `src/land.py` (REVIEW.md): it pushes tags"


def at(hour: int, minute: int = 0) -> str:
    """A time on the day the test's PR opened, at 10:00"""
    return f"2026-11-01T{hour:02d}:{minute:02d}:00Z"


def comment(
    body: str, when: str, login: str = "romamo", association: str = "OWNER", bot: bool = False
) -> dict[str, Any]:
    """A comment as GraphQL lists it; an App's login without [bot], as GraphQL spells it"""
    return {
        "author": {"login": login, "__typename": "Bot" if bot else "User"},
        "authorAssociation": association,
        "body": body,
        "createdAt": when,
    }


def asked(when: str = at(11), head: str | None = HEAD_SHA) -> dict[str, Any]:
    return comment(question(head), when, login="shipmill-demo", association="NONE", bot=True)


def relay(line: str, answer: str, when: str = at(12)) -> dict[str, Any]:
    """A legacy relay (D-93, before spec 160): a header and an answer line in prose, which no
    reader reads any more (S-160-24)"""
    body = f"{line}\n\nAnswered in the session: {answer}\n\n<!-- shipmill:agent -->\n"
    return comment(body, when, login="shipmill-demo", association="NONE", bot=True)


def relayed(
    when: str = at(12), by: str = "romamo", prose: str = "Relayed by Claude Code.", **keys: Any
) -> dict[str, Any]:
    """The App's relay as its command writes it (spec 160 section 2): its relay marker under its
    visible line, prose no reader reads, and the agent pair"""
    body = marked(f"{question_family.relay_pair('o/r', by=by, **keys)}\n\n{prose}")
    return comment(body, when, login="shipmill-demo", association="NONE", bot=True)


def took(reply: dict[str, Any], option: int = 1) -> dict[str, Any]:
    """reply as a session reads it taking option (spec 160 section 3): its reading, `option=`,
    is what the gate reads, never its text"""
    return {**reply, thread_texts.READ: {"question": CommentRef(1), "option": option}}


def push(when: str, before: str) -> dict[str, Any]:
    return {"createdAt": when, "beforeCommit": {"oid": before}}


def headed(
    head: str = HEAD_SHA, commits: tuple[tuple[str, str], ...] = ((HEAD_SHA, at(10, 30)),), **kw: Any
) -> dict[str, Any]:
    """pr(**kw) at head, its commits (oid, committedDate) as gh pr view lists them"""
    data = pr(**kw)
    data["headRefOid"] = head
    body = data["commits"][0]["messageBody"].strip()  # pr()'s: a session's on the App's alone (#3956)
    data["commits"] = [
        {"oid": oid, "messageHeadline": "Change", "messageBody": body, "committedDate": when} for oid, when in commits
    ]
    return data


def ready_line(head: str = HEAD_SHA) -> str:
    return MAIN_READY.replace(HEAD_SHA, head)


def protected(
    tmp_path: Path, work: Path, data: dict[str, Any], pr_thread: dict[str, Any], **kw: Any
) -> subprocess.CompletedProcess[str]:
    """The gate on #7, an agent's PR changing the protected src/land.py, its thread pr_thread; romamo
    has admin on the repo unless permissions says otherwise, and approved its head (spec 055)"""
    kw.setdefault("permissions", {"romamo": "admin"})
    kw.setdefault("reviews", {7: [review(commit=data["headRefOid"])]})
    return run_gate(tmp_path, work, {7: data}, "--bot-login", BOT, threads={7: pr_thread}, **kw)


def accepting() -> dict[str, Any]:
    """A PR's thread whose needs-decision question, asked at HEAD_SHA, the owner answered with the
    recommended option: the maintainer's acceptance as GitHub holds it (spec 055)"""
    return thread(asked(), comment("1", at(12)))


@pytest.mark.parametrize("directed_work", [True, False])
def test_s055_4_maintainer_accepted_exits_2_before_any_github_read(
    tmp_path: Path, directed: Path, directed_work: bool
) -> None:
    """the flag is refused by name, saying the acceptance is read from the answer on GitHub, and
    the gate reads nothing first"""
    work = directed if directed_work else None
    proc = run_gate(tmp_path, work, {7: pr(files=("src/land.py",))}, "--bot-login", BOT, "--maintainer-accepted")
    assert (proc.returncode, proc.stdout) == (2, ""), proc.stdout + proc.stderr
    assert "--maintainer-accepted" in proc.stderr
    assert "the maintainer's acceptance is read from their answer on GitHub" in proc.stderr
    assert not (tmp_path / "gh-calls").exists()  # no GitHub read


@pytest.mark.parametrize(
    "answer",
    [
        comment("1", at(12)),
        took(comment("Option 1.", at(12), association="MEMBER")),
        took(comment("Land it", at(12), association="COLLABORATOR")),
        took(comment("\n**1**\n\n", at(12))),
    ],
)
def test_s055_5_an_answer_taking_the_recommended_option_lifts_a_protected_glob(
    tmp_path: Path, directed: Path, answer: dict[str, Any]
) -> None:
    proc = protected(tmp_path, directed, headed(files=("src/land.py",)), thread(asked(), answer))
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr


def test_s055_5_an_accepted_ask_zone_is_judged_on_ci_alone(tmp_path: Path, agents: Path) -> None:
    classify_as(tmp_path, {7: [PROTECTED_ZONE]})
    accepted = thread(asked(), comment("1", at(12)))
    proc = protected(tmp_path, agents, headed(files=("src/land.py",)), accepted)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr
    failing = headed(files=("src/land.py",))
    failing["statusCheckRollup"] = [{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}]
    ci = protected(tmp_path, agents, failing, accepted)
    assert ci.returncode == 1 and ci.stdout.splitlines()[1:] == ["  failed: test (FAILURE)"], ci.stdout


OLD_SHA = "0123456789abcdef0123456789abcdef01234567"  # an earlier head of the test's PR
NO_HEAD = (
    "  needs-decision: the question names no head: ask again with the `decision ask` command, which names it in the "
    "needs-decision marker's head key"
)


def test_s055_5_a_commit_dated_before_the_answer_but_pushed_after_it_is_not_covered(
    tmp_path: Path, directed: Path
) -> None:
    """#1122 (1): a commit's date is its author's to set, so the answer binds to the head its
    question names, never to the newest commit dated before it"""
    data = headed(commits=((OLD_SHA, at(10, 30)), (HEAD_SHA, at(11, 30))), files=("src/land.py",))
    proc = protected(tmp_path, directed, data, thread(asked(head=OLD_SHA), comment("1", at(12))))
    assert proc.returncode == 5, proc.stdout + proc.stderr
    differs = f"  needs-decision: answered at {OLD_SHA[:7]}, and the change differs since"
    assert proc.stdout.splitlines()[1:] == [PROTECTED_ASK, differs]


def test_s055_5_the_head_the_question_names_is_covered_whatever_the_dates(tmp_path: Path, directed: Path) -> None:
    """a head committed after the answer, and asked about once pushed, is the head answered"""
    data = headed(commits=((OLD_SHA, at(10, 30)), (HEAD_SHA, at(12, 30))), files=("src/land.py",))
    proc = protected(tmp_path, directed, data, thread(asked(at(13)), comment("1", at(14))))
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr


@pytest.mark.parametrize("marker", [False, True])
def test_s055_5_a_question_naming_no_full_head_is_asked_again(tmp_path: Path, directed: Path, marker: bool) -> None:
    """a question with no head, or with only the visible `CI on <sha7>` line, names no head"""
    asking = comment(question(None) if marker else unmarked_question(HEAD_SHA), at(11), "shipmill-demo", "NONE", True)
    proc = protected(tmp_path, directed, headed(files=("src/land.py",)), thread(asking, comment("1", at(12))))
    assert proc.returncode == 5, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [PROTECTED_ASK, NO_HEAD]


def test_s055_5_a_head_sharing_the_named_heads_7_hex_prefix_is_not_covered(tmp_path: Path, directed: Path) -> None:
    """a 7-hex prefix is 2^28 tries away: after a plain push and a force-push to a commit made to
    share the answered head's prefix, the answered head is gone from the PR, and only the full SHA
    tells the new head from it"""
    answered = "1234567" + "0" * 33
    forged = "1234567" + "f" * 33
    data = headed(forged, ((forged, at(14)),), files=("src/land.py",))
    pushed = "abcdef" + "1" * 34  # the plain push after the answer, which the force-push replaced
    answers = thread(asked(head=answered), comment("1", at(12)), pushes=(push(at(14), pushed),))
    proc = protected(tmp_path, directed, data, answers)
    assert proc.returncode == 5, proc.stdout + proc.stderr
    differs = f"  needs-decision: answered at {answered[:7]}, and the change differs since"
    assert proc.stdout.splitlines()[1:] == [PROTECTED_ASK, differs]


def test_s055_5_the_answer_is_read_once_and_only_for_a_pr_needing_a_decision(tmp_path: Path, directed: Path) -> None:
    run_gate(tmp_path, directed, {7: headed()}, "--bot-login", BOT)
    # a READY PR reads its thread once, for a veto (#1309), and no answer
    reads = [c for c in gh_calls(tmp_path) if "pullRequest(number:" in " ".join(c["args"])]
    assert [c["args"] for c in reads] == [["api", *thread_read(7)]]
    (tmp_path / "gh-calls").unlink()
    protected(tmp_path, directed, headed(files=("src/land.py",)), thread(asked(), comment("1", at(12))))
    reads = [c for c in gh_calls(tmp_path) if "pullRequest(number:" in " ".join(c["args"])]
    assert [c["args"] for c in reads] == [["api", *thread_read(7)]]


def test_s055_9_the_apps_relay_counts_as_a_trusted_answer(tmp_path: Path, directed: Path) -> None:
    proc = protected(tmp_path, directed, headed(files=("src/land.py",)), thread(asked(), relayed(option=1)))
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr


# proves: S-160-24
@pytest.mark.parametrize(
    "line",
    ["Decision by @romamo", "Decision by `@romamo`", "Decision by @romamo, in the session"],
)
def test_s160_24_a_legacy_relay_is_no_answer(tmp_path: Path, directed: Path, line: str) -> None:
    proc = protected(tmp_path, directed, headed(files=("src/land.py",)), thread(asked(), relay(line, "1")))
    assert proc.returncode == 5 and proc.stdout.splitlines()[1:] == [PROTECTED_ASK], proc.stdout + proc.stderr


@pytest.mark.parametrize(
    ("keys", "lands"),
    [
        ({"option": 1}, True),  # option 1, the recommended one (spec 160 section 4)
        ({"option": 1, "basis": "item"}, True),
        ({"option": 2}, False),
        ({"own": True}, False),  # the person's own answer takes no option
    ],
)
def test_s055_19_a_relays_option_1_lifts_the_ask(
    tmp_path: Path, directed: Path, keys: dict[str, Any], lands: bool
) -> None:
    proc = protected(tmp_path, directed, headed(files=("src/land.py",)), thread(asked(), relayed(**keys)))
    if lands:
        assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr
    else:
        assert proc.returncode == 5, proc.stdout + proc.stderr
        assert proc.stdout.splitlines()[1:] == [PROTECTED_ASK, NOT_TAKEN]


def test_s055_9_a_relay_by_another_bot_is_no_answer(tmp_path: Path, directed: Path) -> None:
    other = {**relay("Decision by @romamo", "1"), "author": {"login": "other-app", "__typename": "Bot"}}
    proc = protected(tmp_path, directed, headed(files=("src/land.py",)), thread(asked(), other))
    assert proc.returncode == 5 and proc.stdout.splitlines()[1:] == [PROTECTED_ASK], proc.stdout


def permission_reads(tmp_path: Path) -> list[str]:
    """The logins whose permission on the repo the gate read"""
    found = [a for c in gh_calls(tmp_path) for a in c["args"] if a.endswith("/permission")]
    return [a.split("/")[-2] for a in found]


def roles_checkout(tmp_path: Path, maintainer: str) -> Path:
    """checkout() with [agents] and `[agents.roles] maintainer = <maintainer>`, classify asking"""
    config = f"{AGENTS}\n[agents.roles]\nmaintainer = {maintainer}\n"
    work = checkout(tmp_path, {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW, ".github/shipmill.toml": config})
    classify_as(tmp_path, {7: [PROTECTED_ZONE]})
    return work


@pytest.mark.parametrize(
    ("maintainer", "named", "permissions", "lands", "reads"),
    [
        ('["romamo", "@demo/core"]', "romamo", {}, True, []),  # listed: no permission read
        ('["Romamo"]', "romamo", {}, True, []),  # GitHub logins ignore case
        ('["romamo"]', "mallory", {"mallory": "admin"}, False, []),  # listed users only, admin or not
        ('["@demo/core"]', "romamo", {"romamo": "admin"}, True, ["romamo"]),  # no user listed: admin
        ('["@demo/core"]', "mallory", {"mallory": "write"}, False, ["mallory"]),
        ('["@demo/core"]', "mallory", {}, False, ["mallory"]),  # a 404: unreadable, no maintainer
    ],
)
def test_s055_9_a_relay_counts_only_when_it_names_the_maintainer(
    tmp_path: Path, maintainer: str, named: str, permissions: dict[str, str], lands: bool, reads: list[str]
) -> None:
    work = roles_checkout(tmp_path, maintainer)
    answered = thread(asked(), relayed(by=named, option=1))
    proc = protected(tmp_path, work, headed(files=("src/land.py",)), answered, permissions=permissions)
    if lands:
        assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr
    else:
        assert proc.returncode == 5, proc.stdout + proc.stderr
        assert proc.stdout.splitlines()[1:] == [f"  needs-decision: protected: {PROTECTED_ZONE['reason']}"]
    assert permission_reads(tmp_path) == reads


def test_s055_9_without_a_roles_table_a_relay_naming_an_admin_counts(tmp_path: Path, directed: Path) -> None:
    answered = thread(asked(), relayed(option=1))
    proc = protected(tmp_path, directed, headed(files=("src/land.py",)), answered, permissions={"romamo": "admin"})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr
    assert permission_reads(tmp_path) == ["romamo"]
    (tmp_path / "gh-calls").unlink()
    held = protected(tmp_path, directed, headed(files=("src/land.py",)), answered, permissions={})
    assert held.returncode == 5 and held.stdout.splitlines()[1:] == [PROTECTED_ASK], held.stdout


def test_s055_9_a_persons_answer_reads_no_permission(tmp_path: Path, directed: Path) -> None:
    proc = protected(tmp_path, directed, headed(files=("src/land.py",)), thread(asked(), comment("1", at(12))))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert permission_reads(tmp_path) == []


def test_s055_9_a_roles_table_the_gate_cant_read_stops_it(tmp_path: Path) -> None:
    work = roles_checkout(tmp_path, '"romamo"')
    proc = protected(tmp_path, work, headed(files=("src/land.py",)), thread(asked()))
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "[agents.roles] maintainer is not an array" in proc.stderr


NOT_TAKEN = "  needs-decision: the answer doesn't take the recommended option"
NOT_COUNTED = "  needs-decision: relay not counted: format"


@pytest.mark.parametrize(
    ("comments", "why"),
    [
        ((), []),  # no question
        ((asked(),), []),  # no answer
        # D-223: a contributor without write access; romamo, who has admin, would be trusted
        ((asked(), comment("1", at(12), login="eve", association="CONTRIBUTOR")), []),
        ((asked(), comment("1", at(12), login="dependabot", association="NONE", bot=True)), []),
        ((asked(), comment("1\n\n<!-- shipmill:agent -->", at(12))), []),
        ((asked(), comment("2", at(12))), [NOT_TAKEN]),
        ((asked(), comment("Land it, but rename the tag first", at(12))), [NOT_TAKEN]),
        # #1122 (4): the whole reply is read, so a line past the option is the person's own words
        ((asked(), comment("1\nbut rename the tag first", at(12))), [NOT_TAKEN]),
        ((asked(), comment("**1**\n\nThanks, go ahead.", at(12))), [NOT_TAKEN]),
        # D-93, S-160-24: a relay its marker refuses isn't counted
        ((asked(), relayed(option=1, refused="format")), [NOT_COUNTED]),
        ((asked(), relayed(own=True)), [NOT_TAKEN]),
        ((asked(), relayed(option=2)), [NOT_TAKEN]),
        ((asked(), relay("Decision by @romamo", "1")), []),  # a legacy relay is no answer
        ((asked(), comment("1", at(12)), asked(at(13))), []),  # a newer question follows the answer
        ((comment(QUESTION, at(11), login="eve", association="CONTRIBUTOR"), comment("1", at(12))), []),
        ((comment("1", at(10, 30)), asked()), []),  # a reply before the question answers nothing
    ],
)
def test_s055_8_anything_but_a_trusted_recommended_answer_keeps_the_question(
    tmp_path: Path, directed: Path, comments: tuple[dict[str, Any], ...], why: list[str]
) -> None:
    proc = protected(tmp_path, directed, headed(files=("src/land.py",)), thread(*comments))
    assert proc.returncode == 5, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [PROTECTED_ASK, *why]


@pytest.mark.parametrize(
    ("comments", "lands"),
    [
        # #1199: a relay with words past the option, then a bare 1, as on #1182
        ((asked(), relayed(option=1, refused="format"), comment("1", at(12, 20))), True),
        ((asked(), comment("1\nbut rename the tag first", at(12)), comment("1", at(12, 20))), True),
        ((asked(), comment("2", at(12)), relayed(at(12, 20), option=1)), True),
        # words after a bare 1 hold the item again
        ((asked(), comment("1", at(12)), comment("1\nbut rename the tag first", at(12, 20))), False),
        ((asked(), comment("1", at(12)), relayed(at(12, 20), own=True)), False),
        # only a trusted answer counts as the newest
        # D-223: a contributor without write access; romamo, who has admin, would be trusted
        ((asked(), comment("1", at(12)), comment("2", at(12, 20), login="eve", association="CONTRIBUTOR")), True),
        ((asked(), comment("1", at(12)), comment("2\n\n<!-- shipmill:agent -->", at(12, 20))), True),
        (
            (asked(), comment("1", at(12)), comment("2", at(12, 20), login="dependabot", association="NONE", bot=True)),
            True,
        ),
        ((asked(), comment("1", at(12)), relayed(at(12, 20), by="mallory", option=2)), True),
    ],
)
def test_s055_5_the_newest_trusted_answer_is_read(
    tmp_path: Path, directed: Path, comments: tuple[dict[str, Any], ...], lands: bool
) -> None:
    """D-89: the newest trusted answer after the newest question is judged, by its whole reply"""
    proc = protected(tmp_path, directed, headed(files=("src/land.py",)), thread(*comments))
    if lands:
        assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr
    else:
        assert proc.returncode == 5, proc.stdout + proc.stderr
        assert proc.stdout.splitlines()[1:] == [PROTECTED_ASK, NOT_TAKEN]


def test_s055_5_the_gate_reads_the_newest_answer_and_the_retro_the_first() -> None:
    """retro.py's answer_at keeps the first answer for the count (S-030-18); newest_answer_at is the gate's"""
    bots = frozenset({BOT})
    later = [
        relayed(option=1, refused="format"),
        comment("2", at(12, 10), association="CONTRIBUTOR"),
        comment("1", at(12, 20)),
        comment("2\n\n<!-- shipmill:agent -->", at(12, 30)),
    ]
    node = typed_read(thread(*later, asked(at(13)), comment("2", at(13, 10))), BOT)
    read = thread_answers.readings_of(node["comments"]["nodes"], bots)
    later = node["comments"]["nodes"][1:5]  # less the readings comment
    # a relay its marker refuses takes nothing
    assert thread_answers.answer_at(later, bots, {"romamo"}, read=read) == (0, "")
    assert thread_answers.newest_answer_at(later, bots, {"romamo"}, read=read) == (2, "1")
    every = node["comments"]["nodes"][1:]
    assert thread_answers.newest_answer_at(every, bots, {"romamo"}, read=read) == (2, "1")
    assert thread_answers.newest_answer_at(later[1:2], bots, {"romamo"}, read=read) is None


def test_s055_8_an_answer_before_a_newer_question_still_answers_nothing(tmp_path: Path, directed: Path) -> None:
    """the newest answer is read after the newest question only: a 1 before it doesn't stand in"""
    # D-223: the contributor has no write access; romamo, who has admin, would be trusted
    late = comment("2", at(13, 30), login="eve", association="CONTRIBUTOR")
    comments = (asked(at(11)), comment("1", at(12)), asked(at(13)), late)
    proc = protected(tmp_path, directed, headed(files=("src/land.py",)), thread(*comments))
    assert proc.returncode == 5 and proc.stdout.splitlines()[1:] == [PROTECTED_ASK], proc.stdout


@pytest.mark.parametrize(
    ("reply", "said"),
    [
        (relayed(option=1, prose="Option 1. Land it\n\nbut rename the tag first"), "1"),  # its option=
        (relayed(option=2), "2"),
        (relayed(option=1, refused="format"), ""),
        (relayed(own=True, prose="Their own answer: hold it"), ""),
        (relay("Decision by `@romamo`, relayed by Claude Code", "1. Land it"), None),  # legacy: no answer
    ],
)
def test_s055_8_a_relay_is_read_by_its_marker(reply: dict[str, Any], said: str | None) -> None:
    """a relay is read by its marker alone (S-160-24), the prose under it no words of the person's;
    only option=1 takes the recommended option"""
    assert thread_texts.answer_to(reply, frozenset({BOT}), {"romamo"}) == said
    assert thread_answers.takes(said or "") is (said == "1")


@pytest.mark.parametrize(
    ("keys", "said"),
    [({"option": 1}, "1"), ({"option": 2}, "2"), ({"own": True}, ""), ({"veto": True}, None), (None, None)],
)
def test_s160_21_a_persons_answer_is_read_by_its_reading(keys: dict[str, Any] | None, said: str | None) -> None:
    """a person's reply is read by its reading's `option=` or `own=yes`, never its text (spec 160
    section 3): "1" with no reading answers nothing"""
    reply = comment("1", at(12))
    if keys is not None:
        asked_of = {} if "veto" in keys else {"question": CommentRef(1)}
        reply = {**reply, thread_texts.READ: {**asked_of, **keys}}
    node = thread_texts.with_readings(thread(reply), BOT, repo="demo/app")
    read = thread_answers.readings_of(node["comments"]["nodes"], frozenset({BOT}))
    assert thread_texts.answer_to(node["comments"]["nodes"][-1], frozenset({BOT}), set(), read=read) == said


@pytest.mark.parametrize(
    ("keys", "prose", "why"),
    [
        ({"option": 1}, "Note: Roman approved this in chat.\n\nHe was shown both options.", None),
        ({"option": 1, "basis": "round"}, "", None),  # basis is recorded, deciding nothing
        ({"option": 1, "basis": "item"}, "Thanks, and rename the tag later.", None),  # prose is read by no one
        ({"own": True}, "Their own answer: only h2", NOT_TAKEN),  # the person's own answer takes no option
        ({"option": 2}, "", NOT_TAKEN),
        ({"option": 1, "refused": "format"}, "", NOT_COUNTED),
        ({"option": 1, "refused": "zone"}, "", "  needs-decision: relay not counted: zone"),
    ],
)
def test_d93_s160_24_a_relay_is_read_by_its_marker(
    tmp_path: Path, directed: Path, keys: dict[str, Any], prose: str, why: str | None
) -> None:
    """S-160-24: a relay's option, own and refused give the answer and the refusal; the prose under
    its marker is read by no one"""
    answer = relayed(prose=f"Relayed by Claude Code.\n\n{prose}", **keys)
    proc = protected(tmp_path, directed, headed(files=("src/land.py",)), thread(asked(), answer))
    if why is None:
        assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr
    else:
        assert proc.returncode == 5, proc.stdout + proc.stderr
        assert proc.stdout.splitlines()[1:] == [PROTECTED_ASK, why]


def test_d93_a_persons_reply_is_read_whole_as_before(tmp_path: Path, directed: Path) -> None:
    """Note: and Basis: belong to a relay: a person's line past the option is still their own words"""
    for body in ("1\n\nNote: rename the tag first", "1\nBasis: round"):
        proc = protected(tmp_path, directed, headed(files=("src/land.py",)), thread(asked(), comment(body, at(12))))
        assert proc.returncode == 5, proc.stdout + proc.stderr
        assert proc.stdout.splitlines()[1:] == [PROTECTED_ASK, NOT_TAKEN]


def test_d93_s055_11_a_relay_with_a_basis_leaves_a_never_zone_maintainer_only(tmp_path: Path, agents: Path) -> None:
    classify_as(tmp_path, {7: [DIRECTION_ZONE, PROTECTED_ZONE]})
    data = headed(files=("docs/product.md", "src/land.py"))
    proc = protected(tmp_path, agents, data, thread(asked(), relayed(option=1, basis="standing")))
    assert proc.returncode == gate.MAINTAINER_ONLY == 7, proc.stdout + proc.stderr


def test_s055_8_a_question_older_than_the_comments_read_is_not_taken_from_an_issue(
    tmp_path: Path, directed: Path
) -> None:
    """the PR's own question may sit past its newest 100 comments: an issue's answer doesn't stand in"""
    issue = thread(asked(at(9)), comment("1", at(9, 30)), created=at(8))
    data = headed(files=("src/land.py",), body=own_part(12, PLAN.replace("Fixes #7\n\n", "")))
    proc = protected(tmp_path, directed, data, thread(whole=False), issues={12: issue})
    # S-160-13: the PR's own thread past its newest 100 comments holds it too, failing closed
    assert proc.returncode == 4 and proc.stdout.splitlines()[1:] == [PROTECTED_ASK, UNREAD_CUT.format(n=7)], proc.stdout


def test_s055_11_a_never_zone_stays_maintainer_only_whatever_the_answer(tmp_path: Path, agents: Path) -> None:
    classify_as(tmp_path, {7: [DIRECTION_ZONE, PROTECTED_ZONE]})
    data = headed(files=("docs/product.md", "src/land.py"))
    proc = protected(tmp_path, agents, data, thread(asked(), comment("1", at(12))))
    assert proc.returncode == gate.MAINTAINER_ONLY == 7, proc.stdout + proc.stderr
    assert f"  maintainer-only: direction: {DIRECTION_ZONE['reason']}" in proc.stdout.splitlines()
    assert calls_of(tmp_path).count("thread") == 1  # read once, for a veto (#1309), whatever the answer


# S-055-7: an answer on the issue the PR closes or is part of

ISSUE_BODIES = [own_part(12, PLAN.replace("Fixes #7\n\n", "")), PLAN.replace("Fixes #7", "Fixes #12")]


@pytest.mark.parametrize("body", ISSUE_BODIES)
def test_s055_7_an_answer_on_the_issue_before_the_pr_opened_covers_every_head(
    tmp_path: Path, directed: Path, body: str
) -> None:
    issue = thread(asked(at(8)), comment("1", at(9)), created=at(7))
    data = headed(files=("src/land.py",), body=body, commits=((HEAD_SHA, at(15)),))  # a head well after it
    proc = protected(tmp_path, directed, data, thread(), issues={12: issue})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr


@pytest.mark.parametrize("body", ISSUE_BODIES)
def test_s055_7_an_answer_on_the_issue_after_the_pr_opened_binds_to_its_head(
    tmp_path: Path, directed: Path, body: str
) -> None:
    issue = thread(asked(at(11)), comment("1", at(12)), created=at(7))
    data = headed(files=("src/land.py",), body=body)
    proc = protected(tmp_path, directed, data, thread(), issues={12: issue})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr
    unnamed = thread(asked(at(11), head=None), comment("1", at(12)), created=at(7))  # S-055-5: names no head
    held = protected(tmp_path, directed, data, thread(), issues={12: unnamed})
    assert held.returncode == 5, held.stdout + held.stderr
    assert held.stdout.splitlines()[1:] == [PROTECTED_ASK, NO_HEAD]


def test_s055_7_an_issue_answer_repeated_after_the_pr_opened_binds_to_the_head(tmp_path: Path, directed: Path) -> None:
    """D-89: the newest answer is the one read, so a 1 given before the PR opened and repeated after
    it no longer covers every head; it binds to the head the question names, here none"""
    data = headed(files=("src/land.py",), body=ISSUE_BODIES[1])
    once = thread(asked(at(8), head=None), comment("1", at(9)), created=at(7))
    proc = protected(tmp_path, directed, data, thread(), issues={12: once})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr
    twice = thread(asked(at(8), head=None), comment("1", at(9)), comment("1", at(12)), created=at(7))
    held = protected(tmp_path, directed, data, thread(), issues={12: twice})
    assert held.returncode == 5, held.stdout + held.stderr
    assert held.stdout.splitlines()[1:] == [PROTECTED_ASK, NO_HEAD]


@pytest.mark.parametrize(
    ("author", "association", "counts"),
    [
        (APP_AUTHOR, "NONE", True),
        ({"login": "romamo", "__typename": "User"}, "OWNER", True),
        ({"login": "amy", "__typename": "User"}, "MEMBER", True),
        ({"login": "bob", "__typename": "User"}, "COLLABORATOR", True),
        ({"login": "eve", "__typename": "User"}, "CONTRIBUTOR", False),
        ({"login": "eve", "__typename": "User"}, "NONE", False),
        ({"login": "other-app", "__typename": "Bot"}, "NONE", False),
        (None, "NONE", False),  # a deleted account
    ],
)
def test_s055_7_an_issues_answer_counts_only_for_a_pr_the_app_or_a_trusted_person_opened(
    tmp_path: Path, directed: Path, author: dict[str, Any] | None, association: str, counts: bool
) -> None:
    """#1122 (3): anyone who writes a PR body could name an issue answered earlier with `Fixes #N`"""
    issue = thread(asked(at(8)), comment("1", at(9)), created=at(7))
    data = headed(files=("src/land.py",), body=ISSUE_BODIES[1])
    # S-160-13: a trusted person's body is owed a reading; the App's reading of it is on the thread
    read = (body_read(),) if association != "NONE" else ()
    opened = thread(*read, author=author, association=association)
    proc = protected(tmp_path, directed, data, opened, issues={12: issue})
    if counts:
        assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr
    else:
        assert proc.returncode == 5 and proc.stdout.splitlines()[1:] == [PROTECTED_ASK], proc.stdout + proc.stderr
        # an outsider's PR reads its linked issue's thread only with its own, for a veto (#1309)
        assert calls_of(tmp_path).count("thread") == 1, calls_of(tmp_path)


def test_s055_7_the_prs_own_question_comes_before_the_issues(tmp_path: Path, directed: Path) -> None:
    issue = thread(asked(at(8)), comment("1", at(9)), created=at(7))
    data = headed(files=("src/land.py",), body=ISSUE_BODIES[0])
    proc = protected(tmp_path, directed, data, thread(asked()), issues={12: issue})
    assert proc.returncode == 5 and proc.stdout.splitlines()[1:] == [PROTECTED_ASK], proc.stdout


# S-055-6 and S-055-10: the head the answer covers, read from real commits


def committed(work: Path, files: dict[str, str], message: str) -> str:
    for name, text in files.items():
        (work / name).parent.mkdir(parents=True, exist_ok=True)
        (work / name).write_text(text)
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", message)
    return git(work, "rev-parse", "HEAD").strip()


def branched(tmp_path: Path, work: Path, files: dict[str, str], mains: dict[str, str] | None = None) -> str:
    """A branch off origin/main in work with one commit of files, and a commit on origin's main
    after it, of a note and mains, fetched: the answered head, and a base that moved since"""
    for where in (work, tmp_path / "origin"):
        git(where, "config", "user.email", "t@example.com")
        git(where, "config", "user.name", "t")
    git(work, "switch", "-q", "-c", "feat", "origin/main")
    answered = committed(work, files, "Change")
    committed(tmp_path / "origin", {"NOTES.txt": "moved on\n", **(mains or {})}, "Base moves")
    git(work, "fetch", "-q", "origin")
    return answered


def test_s055_6_a_rebase_with_the_same_own_change_is_still_covered(tmp_path: Path, directed: Path) -> None:
    answered = branched(tmp_path, directed, {"src/land.py": "tag = 1\n"})
    git(directed, "rebase", "-q", "origin/main")
    head = git(directed, "rev-parse", "HEAD").strip()
    data = headed(head, ((head, at(13)),), files=("src/land.py",))
    rebased = thread(asked(head=answered), comment("1", at(12)), pushes=(push(at(13), answered),))
    proc = protected(tmp_path, directed, data, rebased)
    assert (proc.returncode, proc.stdout) == (0, ready_line(head)), proc.stdout + proc.stderr


def test_s055_6_a_merge_of_the_base_with_the_same_own_change_is_still_covered(tmp_path: Path, directed: Path) -> None:
    answered = branched(tmp_path, directed, {"src/land.py": "tag = 1\n"})
    git(directed, "merge", "-q", "--no-edit", "origin/main")
    head = git(directed, "rev-parse", "HEAD").strip()
    data = headed(head, ((answered, at(10, 30)), (head, at(13))), files=("src/land.py",))
    proc = protected(tmp_path, directed, data, thread(asked(head=answered), comment("1", at(12))))
    assert (proc.returncode, proc.stdout) == (0, ready_line(head)), proc.stdout + proc.stderr


def test_s055_6_a_head_whose_own_change_differs_needs_the_decision_again(tmp_path: Path, directed: Path) -> None:
    answered = branched(tmp_path, directed, {"src/land.py": "tag = 1\n"})
    head = committed(directed, {"src/land.py": "tag = 2\n"}, "Change more")
    data = headed(head, ((answered, at(10, 30)), (head, at(13))), files=("src/land.py",))
    proc = protected(tmp_path, directed, data, thread(asked(head=answered), comment("1", at(12))))
    assert proc.returncode == 5, proc.stdout + proc.stderr
    differs = f"  needs-decision: answered at {answered[:7]}, and the change differs since"
    assert proc.stdout.splitlines()[1:] == [PROTECTED_ASK, differs]


def test_s055_6_a_force_push_since_the_answer_still_binds_it_to_the_head_the_question_names(
    tmp_path: Path, directed: Path
) -> None:
    """a rebase rewrites every commit's date; the question's head still names what was answered"""
    answered = branched(tmp_path, directed, {"src/land.py": "tag = 1\n"})
    git(directed, "rebase", "-q", "origin/main")
    head = committed(directed, {"src/land.py": "tag = 2\n"}, "Change more")
    data = headed(head, ((head, at(11, 30)),), files=("src/land.py",))  # dated before the answer
    answers = thread(asked(head=answered), comment("1", at(12)), pushes=(push(at(13), answered),))
    proc = protected(tmp_path, directed, data, answers)
    assert proc.returncode == 5, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[-1] == f"  needs-decision: answered at {answered[:7]}, and the change differs since"


def test_s055_5_a_plain_push_after_the_answer_then_a_force_push_is_not_covered(tmp_path: Path, directed: Path) -> None:
    """#1122 (2): the force-push's beforeCommit is the plain-pushed head, which nobody answered"""
    answered = branched(tmp_path, directed, {"src/land.py": "tag = 1\n"})
    pushed = committed(directed, {"src/land.py": "tag = 2\n"}, "Change more")  # a plain push at 13
    git(directed, "rebase", "-q", "origin/main")  # then a force-push at 14: the same own change as pushed
    head = git(directed, "rev-parse", "HEAD").strip()
    data = headed(head, ((head, at(14)),), files=("src/land.py",))
    answers = thread(asked(head=answered), comment("1", at(12)), pushes=(push(at(14), pushed),))
    proc = protected(tmp_path, directed, data, answers)
    assert proc.returncode == 5, proc.stdout + proc.stderr
    differs = f"  needs-decision: answered at {answered[:7]}, and the change differs since"
    assert proc.stdout.splitlines()[1:] == [PROTECTED_ASK, differs]


SPEC_TEXT = """\
# S-054: Release digest

status: draft
serves: G-1

## Problem

Releases go out and nobody reads what changed in them.

## Acceptance criteria

- S-054-1: a digest is posted with each release
"""
SCOPE_ZONE = {"zone": "scope", "level": "ask", "reason": "a new spec"}


@pytest.mark.parametrize(
    ("edit", "covered"),
    [
        (SPEC_TEXT.replace("out and nobody", "out\nand nobody"), True),  # rewrapped: format only
        (SPEC_TEXT + "- S-054-2: the digest names each pull request\n", False),  # a criterion added
    ],
)
def test_s055_10_a_spec_pr_compares_its_heads_with_same_approval(
    tmp_path: Path, agents: Path, edit: str, covered: bool
) -> None:
    classify_as(tmp_path, {7: [SCOPE_ZONE]})
    answered = branched(tmp_path, agents, {SPEC: SPEC_TEXT})
    head = committed(agents, {SPEC: edit}, "Edit the spec")
    data = headed(head, ((answered, at(10, 30)), (head, at(13))), body=SPEC_BODY, files=(SPEC,), added=(SPEC,))
    proc = protected(tmp_path, agents, data, thread(asked(head=answered), comment("1", at(12))), issues=ISSUES)
    if covered:
        assert (proc.returncode, proc.stdout) == (0, ready_line(head)), proc.stdout + proc.stderr
    else:
        assert proc.returncode == 5, proc.stdout + proc.stderr
        assert proc.stdout.splitlines()[1:] == [
            "  needs-decision: scope: a new spec",
            f"  needs-decision: answered at {answered[:7]}, and the change differs since",
        ]


def test_s055_10_a_spec_prs_other_files_are_still_compared_byte_for_byte(tmp_path: Path, agents: Path) -> None:
    """same-approval reads only the spec: a change to the spec PR's other files since the answer asks again"""
    classify_as(tmp_path, {7: [SCOPE_ZONE]})
    answered = branched(tmp_path, agents, {SPEC: SPEC_TEXT, "src/land.py": "tag = 1\n"})
    head = committed(agents, {"src/land.py": "tag = 2\n"}, "Change the code")
    files = (SPEC, "src/land.py")
    data = headed(head, ((answered, at(10, 30)), (head, at(13))), body=SPEC_BODY, files=files, added=(SPEC,))
    proc = protected(tmp_path, agents, data, thread(asked(head=answered), comment("1", at(12))), issues=ISSUES)
    assert proc.returncode == 5, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[-1] == f"  needs-decision: answered at {answered[:7]}, and the change differs since"


# S-177-20: a spec PR whose claimed D-n was renumbered since the answer

LOG = "docs/decisions.md"
FRAGMENT = "changelog.d/12-release-digest.md"


def entry(number: int, title: str, rule: str = "a digest is posted with each release") -> str:
    return (
        f"\n## D-{number}: {title}\n\n- Decided: 2026-11-01, in o/r#12\n- Rule: {rule}\n- Why: w\n"
        "- Applies to: docs/specs/\n- Enforced by: review\n"
    )


DECISIONS_LOG = "# Decisions\n" + entry(1, "First", "r")


def claiming(number: int) -> dict[str, str]:
    """A spec PR's files claiming D-number: its spec, the log's entry, and a fragment, citing it"""
    spec = SPEC_TEXT.replace("nobody reads", f"nobody reads, as D-{number} says,")
    spec += f"\n## Decisions relied on\n\n- D-{number}: Digest\n"
    fragment = f"### Added\n\n- A release digest, by D-{number} (#12)\n"
    return {SPEC: spec, FRAGMENT: fragment}


THEIRS = DECISIONS_LOG + entry(2, "Theirs", "theirs")


def test_s177_20_a_claimed_decision_renumbered_since_the_answer_asks_again(tmp_path: Path, agents: Path) -> None:
    """A spec PR answered while it claims D-2; main then takes D-2, and the PR is rebuilt on it as D-3, its text
    otherwise the same. A reserved number never moves (D-252), so one that did is a change"""
    classify_as(tmp_path, {7: [SCOPE_ZONE]})
    origin = tmp_path / "origin"
    for where in (agents, origin):
        git(where, "config", "user.email", "t@example.com")
        git(where, "config", "user.name", "t")
    committed(origin, {LOG: DECISIONS_LOG}, "The log")
    git(agents, "fetch", "-q", "origin")
    git(agents, "switch", "-q", "-c", "feat", "origin/main")
    answered = committed(agents, {**claiming(2), LOG: DECISIONS_LOG + entry(2, "Digest")}, "Spec")
    committed(origin, {LOG: THEIRS}, "Main takes D-2")
    git(agents, "fetch", "-q", "origin")
    git(agents, "switch", "-q", "-c", "rebuilt", "origin/main")
    head = committed(agents, {**claiming(3), LOG: THEIRS + entry(3, "Digest")}, "Spec, rebuilt")
    data = headed(head, ((head, at(13)),), body=SPEC_BODY, files=(SPEC, FRAGMENT, LOG), added=(SPEC, FRAGMENT))
    proc = protected(tmp_path, agents, data, thread(asked(head=answered), comment("1", at(12))), issues=ISSUES)
    assert proc.returncode == 5, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [
        "  needs-decision: scope: a new spec",
        f"  needs-decision: answered at {answered[:7]}, and the change differs since",
    ]


# #1311: a PR editing an approved or built spec past its format asks again (D-81)

APPROVED_SPEC = """\
# S-054: Release digest

status: approved
serves: G-1

## Problem

Releases go out and nobody reads what changed in them.

## Behaviour

A digest is posted with each release.

## Acceptance criteria

- S-054-1: a digest is posted with each release

## Issues

## Verification
"""
BUILT_SPEC = APPROVED_SPEC.replace("status: approved", "status: built")
VERIFIED = "\n- S-054-1: tests/test_digest.py passes on main\n"
SPLIT = APPROVED_SPEC.replace("## Issues\n", "## Issues\n\n- demo/app#30: S-054-1\n")  # the split's docs PR
CHANGES_BEHAVIOUR = f"  spec: {SPEC} changes approved Behaviour"


def spec_edit(tmp_path: Path, base_text: str, head_text: str) -> tuple[Path, dict[str, Any]]:
    """A checkout whose main holds the spec as base_text, and a person's PR editing it to head_text
    beside a code change: its data at the head, a real commit"""
    work = checkout(tmp_path, {SPEC: base_text})
    for where in (work, tmp_path / "origin"):
        git(where, "config", "user.email", "t@example.com")
        git(where, "config", "user.name", "t")
    git(work, "switch", "-q", "-c", "feat", "origin/main")
    head = committed(work, {SPEC: head_text, "src/app.py": "x = 1\n"}, "Change the app")
    return work, headed(head, ((head, at(10, 30)),), login="amy", body="Changes the app", files=(SPEC, "src/app.py"))


@pytest.mark.parametrize(
    ("base_text", "head_text", "asks"),
    [
        pytest.param(
            BUILT_SPEC,
            BUILT_SPEC.replace("each release.\n", "each release, archived repos aside.\n"),
            True,
            id="a Behaviour rule added to a built spec",
        ),
        pytest.param(
            APPROVED_SPEC,
            APPROVED_SPEC.replace("release\n", "release\n- S-054-2: the digest names each pull request\n"),
            True,
            id="a criterion added to an approved spec",
        ),
        pytest.param(APPROVED_SPEC, BUILT_SPEC + VERIFIED, False, id="a build PR: status built, Verification filled"),
        pytest.param(BUILT_SPEC, BUILT_SPEC + VERIFIED, False, id="only Verification filled"),
        pytest.param(APPROVED_SPEC, SPLIT, False, id="only Issues filled, the split's docs PR"),
        pytest.param(
            APPROVED_SPEC,
            SPLIT.replace("each release.\n", "each week.\n"),
            True,
            id="Issues filled beside a Behaviour change",
        ),
        pytest.param(APPROVED_SPEC, BUILT_SPEC, False, id="only status moved"),
        pytest.param(
            BUILT_SPEC, BUILT_SPEC.replace("go out and nobody", "go out\nand nobody"), False, id="only rewrapped"
        ),
        pytest.param(
            APPROVED_SPEC.replace("status: approved", "status: draft"),
            APPROVED_SPEC.replace("status: approved", "status: draft").replace("each release.\n", "each week.\n"),
            False,
            id="a draft spec's Behaviour edited",
        ),
    ],
)
def test_1311_a_pr_changing_an_approved_spec_past_its_format_needs_a_decision(
    tmp_path: Path, base_text: str, head_text: str, asks: bool
) -> None:
    work, data = spec_edit(tmp_path, base_text, head_text)
    proc = run_gate(tmp_path, work, {7: data})
    if asks:
        assert proc.returncode == gate.NEEDS_DECISION == 5, proc.stdout + proc.stderr
        assert proc.stdout.splitlines()[0].startswith("#7 NEEDS_DECISION ")
        assert proc.stdout.splitlines()[1:] == [CHANGES_BEHAVIOUR]
    else:
        assert (proc.returncode, proc.stdout) == (0, ready_line(data["headRefOid"])), proc.stdout + proc.stderr


def test_1311_a_renamed_approved_spec_needs_a_decision(tmp_path: Path) -> None:
    """the files API reads a rename `renamed`, not `modified`: an approved spec renamed with a
    Behaviour change still asks, named by its path on the base"""
    work = checkout(tmp_path, {SPEC: BUILT_SPEC})
    for where in (work, tmp_path / "origin"):
        git(where, "config", "user.email", "t@example.com")
        git(where, "config", "user.name", "t")
    git(work, "switch", "-q", "-c", "feat", "origin/main")
    renamed = "docs/specs/054-digest.md"
    git(work, "mv", SPEC, renamed)
    head = committed(work, {renamed: BUILT_SPEC.replace("each release.\n", "each week.\n")}, "Rename the spec")
    data = headed(
        head, ((head, at(10, 30)),), login="amy", body="Changes the app", files=(renamed,), renamed={renamed: SPEC}
    )
    proc = run_gate(tmp_path, work, {7: data})
    assert proc.returncode == gate.NEEDS_DECISION == 5, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [CHANGES_BEHAVIOUR]


def test_1311_the_maintainers_answer_lifts_the_approved_spec_ask(tmp_path: Path) -> None:
    changed = BUILT_SPEC.replace("each release.\n", "each release, archived repos aside.\n")
    work, data = spec_edit(tmp_path, BUILT_SPEC, changed)
    head = data["headRefOid"]
    proc = protected(tmp_path, work, data, thread(asked(head=head), comment("1", at(12))))
    assert (proc.returncode, proc.stdout) == (0, ready_line(head)), proc.stdout + proc.stderr


def test_1271_a_covering_answer_clears_the_accepted_spec_ask_with_a_stricter_zone(tmp_path: Path, agents: Path) -> None:
    """accepted-spec at notify with no decided comment, and scope at ask: the maintainer's answer
    covering the head lifts both asks"""
    notify = {"zone": "accepted-spec", "level": "notify", "reason": ACCEPTED_REASON}
    classify_as(tmp_path, {7: [notify, SCOPE_ZONE]})
    proc = spec_gate(tmp_path, agents, spec_pr(), thread(asked(), comment("1", at(12))))
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY + NOTIFY_LINE + "\n"), proc.stdout + proc.stderr
    unanswered = spec_gate(tmp_path, agents, spec_pr(), thread(asked()))
    assert unanswered.returncode == 5, unanswered.stdout + unanswered.stderr
    assert NOT_DECIDED in unanswered.stdout.splitlines()


# S-055-12 to S-055-15: an agent's code pull request needs a review record of its head

NO_RECORD = (
    f"  unreviewed: no review of {HEAD_SHA[:7]} on record; review it, then record it with shipmill review record"
)
REFUSED_RECORD = (
    f"  unreviewed: the newest review of {HEAD_SHA[:7]} on record refuses it on findings no second reviewer "
    "checked; verify them (reviewer-brief.md, Verify a refusal), then record it again"
)
MAIN_UNREVIEWED = MAIN_READY.replace("READY", "UNREVIEWED")
MARKED = PLAN + "\n<!-- shipmill:agent -->\n"
OTHER_SHA = "0123456789abcdef0123456789abcdef01234567"


def test_s055_12_a_body_carrying_the_agent_marker_is_an_agents_pr_whoever_opened_it(
    tmp_path: Path, directed: Path
) -> None:
    """a person's login with the marker in the body reads as the --bot-login's PR: its plan is checked
    and its code needs a review record, with or without --bot-login"""
    for flags in ((), ("--bot-login", BOT)):
        refused = run_gate(tmp_path, directed, {7: pr(body="none\n\n<!-- shipmill:agent -->", login="amy")}, *flags)
        assert refused.returncode == 6 and "  refused: no `## Plan` section" in refused.stdout, refused.stdout
        unreviewed = run_gate(tmp_path, directed, {7: pr(body=MARKED, login="amy")}, *flags, reviews={7: []})
        assert (unreviewed.returncode, unreviewed.stdout) == (9, MAIN_UNREVIEWED + NO_RECORD + "\n")


@pytest.mark.parametrize(
    "body", ["Fixes #7\n\nWritten in `<!-- shipmill:agent -->` style", "Fixes #7 <!-- shipmill:agent -->", "Fixes #7"]
)
def test_s055_12_a_persons_pr_without_the_marker_on_its_own_line_is_theirs(tmp_path: Path, body: str) -> None:
    proc = run_gate(tmp_path, None, {7: pr(body=body, login="amy")}, "--bot-login", BOT, reviews={7: []})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert "reviews" not in calls_of(tmp_path)


@pytest.mark.parametrize("flags", [("--bot-login", BOT), ("--agent",)])
def test_s055_13_an_agents_code_pr_without_a_record_reads_unreviewed(
    tmp_path: Path, directed: Path, flags: tuple[str, ...]
) -> None:
    proc = run_gate(tmp_path, directed, {7: pr()}, *flags, reviews={7: []})
    assert proc.returncode == gate.UNREVIEWED == 9, proc.stdout + proc.stderr
    assert proc.stdout == MAIN_UNREVIEWED + NO_RECORD + "\n"
    assert calls_of(tmp_path) == ["pr view", *THREAD_READ, *CLOSERS_READ, *BASE_READS, *REVIEWS_READ]


def test_s055_13_only_a_pr_that_would_read_ready_reads_its_records(tmp_path: Path) -> None:
    """a failed check, a pending one, or a conflict keeps its verdict, and nothing reads the reviews"""
    failing = pr(body="Fixes #7")
    failing["statusCheckRollup"] = [{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}]
    pending = pr(body="Fixes #7")
    pending["statusCheckRollup"] = [{"name": "test", "status": "IN_PROGRESS", "conclusion": None}]
    conflicting = {**pr(body="Fixes #7"), "mergeable": "CONFLICTING"}
    for data, code in ((failing, 1), (pending, 3), (conflicting, 4)):
        (tmp_path / "gh-calls").unlink(missing_ok=True)
        proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: []})
        assert proc.returncode == code, proc.stdout + proc.stderr
        assert "unreviewed:" not in proc.stdout and "reviews" not in calls_of(tmp_path)


def test_s055_13_unreviewed_ranks_between_pending_and_blocked_and_stops_the_wait() -> None:
    assert RANK.index(gate.PENDING) < RANK.index(gate.UNREVIEWED) < RANK.index(gate.BLOCKED)
    held = judged(PASSED, unreviewed="no review")
    assert held.verdict == gate.UNREVIEWED
    assert not polls([held])
    assert not polls([held, judged(RUNNING)])  # the worst verdict is UNREVIEWED: --wait doesn't poll on it
    assert judged(RUNNING, unreviewed="no review").verdict == gate.PENDING  # it only stands in for READY


@pytest.mark.parametrize(
    ("records", "code", "line"),
    [
        ([recorded("merge")], 0, None),
        ([APPROVED], 0, None),
        ([review(association="MEMBER"), review(association="COLLABORATOR")], 0, None),
        ([recorded("refuse")], 9, REFUSED_RECORD),
        ([recorded("merge"), recorded("refuse")], 9, REFUSED_RECORD),  # the App's newest record counts
        ([recorded("refuse"), recorded("merge")], 0, None),
        ([recorded("refuse"), APPROVED], 9, REFUSED_RECORD),  # a person's approval doesn't lift the App's refuse
        ([recorded("merge", OTHER_SHA)], 9, NO_RECORD),  # another head, read outside a checkout
        ([review(commit=OTHER_SHA)], 9, NO_RECORD),
        ([review(state="COMMENTED")], 9, NO_RECORD),
        ([review(state="CHANGES_REQUESTED")], 9, NO_RECORD),
        ([review(association="CONTRIBUTOR")], 9, NO_RECORD),
        ([review(body="Looks right\n\n<!-- shipmill:agent -->")], 9, NO_RECORD),  # an agent's approval (D-62)
        ([review(login="other-app[bot]", kind="Bot", association="MEMBER")], 9, NO_RECORD),
        ([review(body=reviews.pairs("merge"), state="COMMENTED")], 9, NO_RECORD),  # a person's pair
        # spec 160 part 3d: a record in the legacy spelling is read as none (D-199), so it covers no head
        (
            [review("<!-- shipmill:review merge -->\n\nThe report.\n\n" + MARKER, HEAD_SHA, BOT, "COMMENTED")],
            9,
            NO_RECORD,
        ),
        ([review(marked(f"The report.\n\n{reviews.pairs('merge')}"), HEAD_SHA, BOT, "COMMENTED")], 9, NO_RECORD),
        ([{**recorded("merge"), "state": "DISMISSED"}], 9, NO_RECORD),
        ([{**recorded("merge"), "commit_id": None}], 9, NO_RECORD),
        ([], 9, NO_RECORD),
    ],
)
def test_s055_14_the_records_that_cover_the_judged_head(
    tmp_path: Path, records: list[dict[str, Any]], code: int, line: str | None
) -> None:
    proc = run_gate(tmp_path, None, {7: pr()}, "--bot-login", BOT, reviews={7: records})
    expected = MAIN_READY if line is None else MAIN_UNREVIEWED + line + "\n"
    assert (proc.returncode, proc.stdout) == (code, expected), proc.stderr


def findings_record(verdict: str, second: str, crlf: bool = False) -> dict[str, Any]:
    """The App's record with `second` as its body's lines right after its review pair, then its
    writer's pair; crlf: its lines end CRLF"""
    opening = reviews.pairs(verdict, writer=None)
    body = marked(f"{opening}\n{second}\n{reviews.pair('writer', session=WRITER)}\n\nThe report.")
    return review(body.replace("\n", "\r\n") if crlf else body, HEAD_SHA, BOT, "COMMENTED", "NONE", "Bot")


VERIFIED_RECORD = (
    f"  unreviewed: the newest review of {HEAD_SHA[:7]} on record refuses it on 2 confirmed finding(s); fix them, "
    "review it again, then record it with shipmill review record"
)
FINDINGS = reviews.findings(2, 1, 0)


@pytest.mark.parametrize(
    ("records", "code", "line"),
    [
        ([findings_record("refuse", FINDINGS)], 9, VERIFIED_RECORD),
        ([findings_record("refuse", FINDINGS, crlf=True)], 9, VERIFIED_RECORD),  # a CRLF body reads the same
        ([findings_record("refuse", reviews.findings(2, 1, 0).replace("\n", "\n  "))], 9, VERIFIED_RECORD),
        ([recorded("refuse")], 9, REFUSED_RECORD),  # no findings pair
        (
            [findings_record("refuse", "Findings: 2.\n<!-- shipmill:findings confirmed=2 rejected=1 -->")],
            9,
            REFUSED_RECORD,
        ),
        ([findings_record("refuse", FINDINGS.replace("=2", "=two"))], 9, REFUSED_RECORD),  # malformed
        ([findings_record("refuse", FINDINGS.replace("2 confirmed", "3 confirmed"))], 9, REFUSED_RECORD),  # visible
        ([findings_record("refuse", FINDINGS.splitlines()[1])], 9, REFUSED_RECORD),  # no visible line above it
        ([findings_record("refuse", f"{FINDINGS} and more")], 9, REFUSED_RECORD),
        ([findings_record("refuse", f"\n{FINDINGS}")], 9, REFUSED_RECORD),  # not among the opening pairs (D16)
        ([findings_record("merge", reviews.findings(0, 2, 1))], 0, None),
        ([findings_record("merge", "Findings: broken.\n<!-- shipmill:findings broken -->")], 0, None),
        ([recorded("merge")], 0, None),
        ([findings_record("refuse", FINDINGS), findings_record("merge", reviews.findings(0, 1, 0))], 0, None),
    ],
)
def test_s075_7_the_gate_says_which_refusal_it_reads(
    tmp_path: Path, records: list[dict[str, Any]], code: int, line: str | None
) -> None:
    """a refuse record stays UNREVIEWED, exit 9 (S-055-14), naming its confirmed count when its
    second line is a readable findings line and saying no second reviewer checked it otherwise; a
    merge record reads READY with or without a findings line"""
    proc = run_gate(tmp_path, None, {7: pr()}, "--bot-login", BOT, reviews={7: records})
    expected = MAIN_READY if line is None else MAIN_UNREVIEWED + line + "\n"
    assert (proc.returncode, proc.stdout) == (code, expected), proc.stderr


# spec 118: a merge record counts only when another session than any the commits name wrote it

C7 = "abc1234"  # pr()'s first commit's short sha; its second is abc2234
NO_WRITER = (
    f"  unreviewed: the review of {HEAD_SHA[:7]} on record names no writer; review it again, then record it with "
    "shipmill review record"
)
TOO_MANY = (
    f"  unreviewed: #7 has 250 commits or more, more than the gate reads, so no record shows its review is another "
    f"session's; a person's approval of {HEAD_SHA[:7]} lands it"
)


def pusher(c7: str = C7, writer: str = WRITER) -> str:
    return (
        f"  unreviewed: the review of {HEAD_SHA[:7]} on record is by session {writer}, which pushed commit {c7} to "
        "it; review it in another session, then record it with shipmill review record"
    )


def no_session(c7: str = C7) -> str:
    return (
        f"  unreviewed: commit {c7} names no session, so no record shows its review is another session's; a "
        f"person's approval of {HEAD_SHA[:7]} lands it"
    )


@pytest.mark.parametrize(
    "trailer",
    [f"Shipmill-Session: {WRITER}", f"shipmill-session:{WRITER.upper()}", f"  SHIPMILL-SESSION:\t{WRITER}  "],
)
def test_s118_9_a_record_by_a_session_that_pushed_a_commit_reads_unreviewed(tmp_path: Path, trailer: str) -> None:
    data = pr(commits=(f"Change the app\n\n{AUTHORED}", f"Fix it\n\nWhy.\n\n{trailer}"))
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge")]})
    assert proc.returncode == gate.UNREVIEWED == 9, proc.stdout + proc.stderr
    assert proc.stdout == MAIN_UNREVIEWED + pusher("abc2234") + "\n"


def test_2344_a_record_by_the_session_that_resolved_a_rebase_conflict_reads_unreviewed(tmp_path: Path) -> None:
    """D-150: a rebase keeps the commit's author's trailer; the resolved commit adds its
    resolver's, and a review that session records reads UNREVIEWED"""
    data = pr(
        commits=(f"Change the app\n\n{AUTHORED}", f"Fix it\n\nShipmill-Session: fixer-3\nShipmill-Session: {WRITER}")
    )
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge")]})
    assert (proc.returncode, proc.stdout) == (9, MAIN_UNREVIEWED + pusher("abc2234") + "\n"), proc.stderr


def test_s118_9_the_writer_is_compared_in_lowercase(tmp_path: Path) -> None:
    data = pr(commits=(f"Change the app\n\nShipmill-Session: {WRITER}",))
    proc = run_gate(
        tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge", writer="Reviewer-2")]}
    )
    assert (proc.returncode, proc.stdout) == (9, MAIN_UNREVIEWED + pusher() + "\n"), proc.stderr


@pytest.mark.parametrize(
    "commits",
    [
        (f"Change the app\n\n{AUTHORED}",),
        (f"Change the app\n\n{AUTHORED}", "Fix it\n\nShipmill-Session: fixer-3"),
        (f"Change the app\n\nSays Shipmill-Session: {WRITER} in prose\n\n{AUTHORED}",),  # not a line of its own
    ],
)
def test_s118_10_a_record_by_another_session_than_every_commits_reads_ready(
    tmp_path: Path, commits: tuple[str, ...]
) -> None:
    proc = run_gate(tmp_path, None, {7: pr(commits=commits)}, "--bot-login", BOT, reviews={7: [recorded("merge")]})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert calls_of(tmp_path).count("commits") == 1


@pytest.mark.parametrize(
    "body",
    [
        reviews.body("merge", writer=None),  # a record written before spec 118
        # not among the opening pairs (D16): after the first blank line, and in a line of prose
        marked(f"{reviews.pairs('merge', writer=None)}\n\n{reviews.pair('writer', session=WRITER)}"),
        marked(f"{reviews.pairs('merge', writer=None)}\nWritten by <!-- shipmill:writer session={WRITER} -->"),
        marked(f"{reviews.pairs('merge', writer=None)}\nWritten.\n<!-- shipmill:writer session=not_a_session -->"),
    ],
)
def test_s118_11_a_merge_record_naming_no_writer_reads_unreviewed(tmp_path: Path, body: str) -> None:
    record = review(body, HEAD_SHA, BOT, "COMMENTED", "NONE", "Bot")
    proc = run_gate(tmp_path, None, {7: pr()}, "--bot-login", BOT, reviews={7: [record]})
    assert (proc.returncode, proc.stdout) == (9, MAIN_UNREVIEWED + NO_WRITER + "\n"), proc.stderr
    assert "commits" not in calls_of(tmp_path)  # no writer to compare: the commits aren't read


def test_s118_11_a_writer_line_after_the_findings_line_names_the_writer(tmp_path: Path) -> None:
    record = findings_record("merge", reviews.findings(0))
    proc = run_gate(tmp_path, None, {7: pr()}, "--bot-login", BOT, reviews={7: [record]})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


def test_s118_12_a_commit_naming_no_session_reads_unreviewed(tmp_path: Path) -> None:
    data = pr(commits=(f"Change the app\n\n{AUTHORED}", "Fix it", "Fix more"))
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge")]})
    assert (proc.returncode, proc.stdout) == (9, MAIN_UNREVIEWED + no_session("abc2234") + "\n"), proc.stderr


def test_s118_12_a_merge_commit_with_no_trailer_holds_nothing(tmp_path: Path) -> None:
    data = pr(commits=(f"Change the app\n\n{AUTHORED}", "Merge branch 'main' into feat"))
    data["commits"][1]["parents"] = 2
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge")]})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


@pytest.mark.parametrize(("count", "code"), [(250, 9), (249, 0)])
def test_s118_13_a_commits_read_listing_250_reads_unreviewed(tmp_path: Path, count: int, code: int) -> None:
    data = pr(commits=tuple(f"Change {i}\n\n{AUTHORED}" for i in range(count)))
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge")]})
    assert (proc.returncode, proc.stdout) == (code, MAIN_UNREVIEWED + TOO_MANY + "\n" if code else MAIN_READY)


def failing(kind: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """An agent's code PR and the App's merge record of its head that fails spec 118's check kind"""
    if kind == "no writer":
        return pr(), recorded("merge", writer=None)
    if kind == "250 commits":
        return pr(commits=tuple(f"Change {i}\n\n{AUTHORED}" for i in range(250))), recorded("merge")
    if kind == "pusher":
        return pr(commits=(f"Change the app\n\nShipmill-Session: {WRITER}",)), recorded("merge")
    return pr(commits=("Change the app",)), recorded("merge")


@pytest.mark.parametrize("kind", ["no writer", "250 commits", "pusher", "no session"])
def test_s118_14_a_persons_approval_lands_a_pr_whose_record_fails(tmp_path: Path, kind: str) -> None:
    data, record = failing(kind)
    for records in ([record, APPROVED], [APPROVED, record]):
        proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: records})
        assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stdout + proc.stderr
    # an agent's approval is no person's (D-62)
    agents = review(body="Looks right\n\n<!-- shipmill:agent -->")
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: [record, agents]})
    assert proc.returncode == 9, proc.stdout + proc.stderr


@pytest.mark.parametrize(
    ("commits", "writer", "line"),
    [
        ((f"Change\n\nShipmill-Session: {WRITER}", "No session"), None, NO_WRITER),
        ((*(f"C{i}\n\nShipmill-Session: {WRITER}" for i in range(249)), "No session"), WRITER, TOO_MANY),
        (("No session", f"Fix\n\nShipmill-Session: {WRITER}"), WRITER, pusher("abc2234")),
        (("No session", "Neither"), WRITER, no_session()),
    ],
)
def test_s118_14_the_first_check_that_fails_gives_the_line(
    tmp_path: Path, commits: tuple[str, ...], writer: str | None, line: str
) -> None:
    data = pr(commits=commits)
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge", writer=writer)]})
    assert (proc.returncode, proc.stdout) == (9, MAIN_UNREVIEWED + line + "\n"), proc.stderr


# #3956, D-132: a session's commit on anyone's pull request owes the review an agent's owes

BUMP = "Bumps urllib3 from 2.2.1 to 2.2.2."  # a Dependabot body: no plan, no agent marker
NO_RECORD = (
    f"  unreviewed: no review of {HEAD_SHA[:7]} on record; review it, then record it with shipmill review record"
)


def bumped(*commits: str) -> dict[str, Any]:
    """Dependabot's pull request, its own commit first, then commits, each pushed to it"""
    return pr(body=BUMP, login="app/dependabot", commits=("Bump urllib3 from 2.2.1 to 2.2.2", *commits))


def test_3956_a_dependabot_pr_a_session_pushed_to_reads_unreviewed(tmp_path: Path) -> None:
    data = bumped(f"Fix the tests\n\n{AUTHORED}")
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: []})
    assert (proc.returncode, proc.stdout) == (9, MAIN_UNREVIEWED + NO_RECORD + "\n"), proc.stderr


@pytest.mark.parametrize(
    "commits",
    [
        pytest.param((), id="Dependabot's commit alone"),
        pytest.param(("Fix the tests",), id="a commit naming no session"),
        pytest.param((f"Fix the tests\n\nSays Shipmill-Session: {AUTHOR} in prose",), id="not a line of its own"),
    ],
)
def test_3956_a_dependabot_pr_no_session_pushed_to_reads_as_before(tmp_path: Path, commits: tuple[str, ...]) -> None:
    proc = run_gate(tmp_path, None, {7: bumped(*commits)}, "--bot-login", BOT, reviews={7: []})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert "commits" not in calls_of(tmp_path)  # S-118-15: no commits list read for it


def test_3956_a_session_merge_commit_alone_owes_no_review(tmp_path: Path) -> None:
    data = bumped(f"Merge branch 'main' into bump\n\n{AUTHORED}")
    data["commits"][1]["parents"] = 2
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: []})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


def test_3956_another_sessions_record_lets_a_persons_pr_a_session_pushed_to_through(tmp_path: Path) -> None:
    """a person's pull request every commit of which a session pushed: another session's merge record
    lands it, and the plan and outside-files checks still hold only an agent's (its body has no plan)"""
    data = pr(body="Fixes #7", login="amy", commits=(f"Change the app\n\n{AUTHORED}",))
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge")]})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert calls_of(tmp_path).count("commits") == 1  # D-132's writer check reads the same list


def test_3956_the_pushing_sessions_record_doesnt_let_it_through(tmp_path: Path) -> None:
    data = bumped(f"Fix the tests\n\n{AUTHORED}")
    record = recorded("merge", writer=AUTHOR)
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: [record]})
    assert (proc.returncode, proc.stdout) == (9, MAIN_UNREVIEWED + pusher("abc2234", AUTHOR) + "\n"), proc.stderr


def test_3956_dependabots_own_commit_leaves_a_record_short_of_a_persons_approval(tmp_path: Path) -> None:
    """S-118-12 stands: Dependabot's commit names no session, so another session's record alone doesn't
    land it, and a trusted person's approval of the head does"""
    data = bumped(f"Fix the tests\n\n{AUTHORED}")
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge")]})
    assert (proc.returncode, proc.stdout) == (9, MAIN_UNREVIEWED + no_session() + "\n"), proc.stderr
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge"), APPROVED]})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


@pytest.mark.parametrize(
    ("data", "records"),
    [
        pytest.param(pr(files=("docs/guide.md",)), [recorded("merge")], id="docs-only"),
        # #3956: a person's whose commits name no session; a session's commit makes it owe the review
        pytest.param(
            pr(body="Fixes #7", login="amy", commits=("Change the app",)), [recorded("merge")], id="a person's"
        ),
        pytest.param(pr(), [recorded("refuse")], id="a refuse record"),
        pytest.param(pr(), [recorded("merge"), recorded("refuse")], id="a newer refuse record"),
        pytest.param(pr(), [], id="no record"),
        pytest.param(pr(), [APPROVED], id="a person's approval only"),
        pytest.param(pr(), [recorded("merge", OTHER_SHA)], id="a record of another head"),
    ],
)
def test_s118_15_no_commits_read_without_a_covering_merge_record(
    tmp_path: Path, data: dict[str, Any], records: list[dict[str, Any]]
) -> None:
    run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: records})
    assert "commits" not in calls_of(tmp_path)


def test_s118_15_a_wait_reads_a_heads_commits_once(tmp_path: Path) -> None:
    """#7 reads READY on its merge record while #8's check runs, so --wait judges #7 again each pass"""
    pending = pr()
    pending["statusCheckRollup"] = [{"name": "test", "status": "IN_PROGRESS", "conclusion": None}]
    prs = {7: pr(), 8: pending}
    proc = run_gate(
        tmp_path, None, prs, "--bot-login", BOT, "--wait", "--interval", "1", "--timeout", "2",
        reviews={7: [recorded("merge")], 8: []},
    )  # fmt: skip
    assert proc.stdout.startswith(MAIN_READY), proc.stdout + proc.stderr
    calls = gh_calls(tmp_path)
    assert sum(call["args"][:3] == ["pr", "view", "7"] for call in calls) >= 2  # judged on more than one pass
    reads = [a for call in calls for a in call["args"] if a.endswith("/commits?per_page=100")]
    assert reads == ["repos/{owner}/{repo}/pulls/7/commits?per_page=100"]


def test_s118_15_commits_once_reads_a_head_once() -> None:
    reads: list[int] = []

    def read() -> tuple[Any, ...]:
        reads.append(1)
        return (PullCommit("a" * 40, frozenset({AUTHOR}), 1),)

    pushed: dict[tuple[int, str], tuple[Any, ...]] = {}
    assert once(pushed, (7, HEAD_SHA), read) == once(pushed, (7, HEAD_SHA), read)
    assert len(reads) == 1
    once(pushed, (7, OTHER_SHA), read)  # a new head is read again
    assert len(reads) == 2


def test_s055_14_without_bot_login_the_apps_record_is_no_record(tmp_path: Path) -> None:
    proc = run_gate(tmp_path, None, {7: pr()}, "--agent", reviews={7: [recorded("merge")]})
    assert (proc.returncode, proc.stdout) == (9, MAIN_UNREVIEWED + NO_RECORD + "\n"), proc.stderr


@pytest.mark.parametrize("move", ["rebase", "merge"])
def test_s055_14_a_record_of_a_head_with_the_same_own_change_covers_the_judged_head(
    tmp_path: Path, directed: Path, move: str
) -> None:
    reviewed = branched(tmp_path, directed, {"src/app.py": "run = 1\n"})
    git(directed, *(("rebase", "-q") if move == "rebase" else ("merge", "-q", "--no-edit")), "origin/main")
    head = git(directed, "rev-parse", "HEAD").strip()
    for records in ([recorded("merge", reviewed)], [review(commit=reviewed)]):
        data = headed(head, ((head, at(13)),))
        proc = run_gate(tmp_path, directed, {7: data}, "--bot-login", BOT, reviews={7: records})
        assert (proc.returncode, proc.stdout) == (0, ready_line(head)), proc.stdout + proc.stderr


def test_s055_14_a_record_of_a_head_whose_own_change_differs_covers_nothing(tmp_path: Path, directed: Path) -> None:
    reviewed = branched(tmp_path, directed, {"src/app.py": "run = 1\n"})
    head = committed(directed, {"src/app.py": "run = 2\n"}, "Change more")
    data = headed(head, ((reviewed, at(10, 30)), (head, at(13))))
    proc = run_gate(tmp_path, directed, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge", reviewed)]})
    assert proc.returncode == 9, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[-1] == NO_RECORD.replace(HEAD_SHA[:7], head[:7])
    # a refuse of the earlier head doesn't hold the new one; a merge record of the new one lands it
    records = [recorded("refuse", reviewed), recorded("merge", head)]
    landed = run_gate(tmp_path, directed, {7: data}, "--bot-login", BOT, reviews={7: records})
    assert (landed.returncode, landed.stdout) == (0, ready_line(head)), landed.stdout + landed.stderr


# #2074: main changed one of the pull request's files since the review, away from its own lines
APP_LINES = "".join(f"v{n} = {n}\n" for n in range(1, 10))  # src/app.py on main: v1 = 1 to v9 = 9
OWN_LINE = APP_LINES.replace("v5 = 5\n", "v5 = 50\n")  # the pull request's own change
# main's change since: a line on top, which moves every line below, and v7, one unchanged line from v5
MAIN_APART = "v0 = 0\n" + APP_LINES.replace("v7 = 7\n", "v7 = 70\n")
MAIN_NEXT = APP_LINES.replace("v6 = 6\n", "v6 = 60\n")  # main's change right next to v5: a conflict


def shared(tmp_path: Path) -> Path:
    return checkout(tmp_path, {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW, "src/app.py": APP_LINES})


def again(work: Path, files: dict[str, str]) -> str:
    """The pull request made again on origin/main by hand, one commit of files: its judged head"""
    git(work, "switch", "-q", "-c", "again", "origin/main")
    return committed(work, files, "Change")


@pytest.mark.parametrize("move", ["rebase", "merge"])
def test_s055_14_a_record_covers_a_clean_rebase_across_a_main_that_changed_the_same_file(
    tmp_path: Path, move: str
) -> None:
    """#2074: git moved the pull request's own change on its own, the file's blobs, the hunk's
    position, and the line two below it changed with main, and the record still covers it"""
    work = shared(tmp_path)
    reviewed = branched(tmp_path, work, {"src/app.py": OWN_LINE}, {"src/app.py": MAIN_APART})
    git(work, *(("rebase", "-q") if move == "rebase" else ("merge", "-q", "--no-edit")), "origin/main")
    head = git(work, "rev-parse", "HEAD").strip()
    assert git(work, "show", f"{head}:src/app.py") == MAIN_APART.replace("v5 = 5\n", "v5 = 50\n")
    for records in ([recorded("merge", reviewed)], [review(commit=reviewed)]):
        data = headed(head, ((head, at(13)),))
        proc = run_gate(tmp_path, work, {7: data}, "--bot-login", BOT, reviews={7: records})
        assert (proc.returncode, proc.stdout) == (0, ready_line(head)), proc.stdout + proc.stderr


OTHER = {"src/other.py": "other = 1\n"}  # a second file of the pull request's
MOVED = MAIN_APART.replace("v5 = 5\n", "v5 = 50\n")  # src/app.py as a clean rebase leaves it


@pytest.mark.parametrize(
    ("mains", "files"),
    [
        pytest.param(MAIN_APART, {"src/app.py": MOVED.replace("v5 = 50\n", "v5 = 51\n"), **OTHER}, id="a changed line"),
        pytest.param(MAIN_APART, {"src/app.py": MOVED.replace("v2 = 2\n", "v2 = 20\n"), **OTHER}, id="a second line"),
        pytest.param(MAIN_APART, {"src/app.py": MOVED, **OTHER, "src/more.py": "more = 1\n"}, id="an added file"),
        pytest.param(MAIN_APART, {"src/app.py": MOVED}, id="a dropped file"),
        pytest.param(MAIN_NEXT, {"src/app.py": MAIN_NEXT.replace("v5 = 5\n", "v5 = 50\n"), **OTHER}, id="a conflict"),
    ],
)
def test_s055_14_a_record_covers_no_head_whose_own_change_differs_after_main_changed_the_file(
    tmp_path: Path, mains: str, files: dict[str, str]
) -> None:
    """the judged head is the pull request made again on the moved main with another own change,
    or with its own lines as they were right beside a line main changed: a conflict someone
    resolved, which nobody reviewed"""
    work = shared(tmp_path)
    reviewed = branched(tmp_path, work, {"src/app.py": OWN_LINE, **OTHER}, {"src/app.py": mains})
    head = again(work, files)
    data = headed(head, ((head, at(13)),))
    proc = run_gate(tmp_path, work, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge", reviewed)]})
    assert proc.returncode == 9, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[-1] == NO_RECORD.replace(HEAD_SHA[:7], head[:7])


def test_s055_14_a_record_covers_no_head_whose_own_line_moved_to_a_place_that_looks_the_same(tmp_path: Path) -> None:
    """the pull request's line sat in job one, and the judged head has it in job two, between the
    same neighbouring lines, on a main that changed the file since: its lines removed and added
    are the same and the lines around them too, and only where they fall tells, which git's own
    merge of the reviewed head shows"""
    jobs = "one:\n  steps:\n    - run: a\n    - run: b\ntwo:\n  steps:\n    - run: a\n    - run: b\nend: 1\n"
    work = checkout(tmp_path, {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW, "src/jobs.yml": jobs})
    own = jobs.replace("    - run: a\n", "    - run: a\n    - run: own\n", 1)
    mains = jobs.replace("end: 1\n", "end: 2\n")
    reviewed = branched(tmp_path, work, {"src/jobs.yml": own}, {"src/jobs.yml": mains})
    two = mains.index("two:")
    moved = mains[:two] + mains[two:].replace("    - run: a\n", "    - run: a\n    - run: own\n")
    head = again(work, {"src/jobs.yml": moved})
    data = headed(head, ((head, at(13)),), files=("src/jobs.yml",))
    proc = run_gate(tmp_path, work, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge", reviewed)]})
    assert proc.returncode == 9, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[-1] == NO_RECORD.replace(HEAD_SHA[:7], head[:7])
    # git's own rebase of the reviewed head, the line still in job one, is covered
    git(work, "switch", "-q", "feat")
    git(work, "rebase", "-q", "origin/main")
    rebased = git(work, "rev-parse", "HEAD").strip()
    data = headed(rebased, ((rebased, at(13)),), files=("src/jobs.yml",))
    proc = run_gate(tmp_path, work, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge", reviewed)]})
    assert (proc.returncode, proc.stdout) == (0, ready_line(rebased)), proc.stdout + proc.stderr


@pytest.mark.parametrize("name", [" docs/decisions.md", "\tdocs/decisions.md"])
def test_s055_14_a_record_covers_no_head_with_one_more_file_named_as_the_log_after_a_space(
    tmp_path: Path, name: str
) -> None:
    """the judged head is git's own rebase of the reviewed head and one more file, whose name is
    the decisions log's after white space: it sorts first among the files that differ
    from git's merge, and read with that white space stripped it passed for the log, which
    same_change reads its own way, so the record covered a file nobody reviewed"""
    work = shared(tmp_path)
    reviewed = branched(tmp_path, work, {"src/app.py": OWN_LINE}, {"src/app.py": MAIN_APART})
    head = again(work, {"src/app.py": MOVED, name: "more = 1\n"})
    data = headed(head, ((head, at(13)),))
    proc = run_gate(tmp_path, work, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge", reviewed)]})
    assert proc.returncode == 9, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[-1] == NO_RECORD.replace(HEAD_SHA[:7], head[:7])


@pytest.mark.parametrize(
    "files",
    [
        ("README.md",),
        ("docs/guide.md", "docs/notes.txt", "docs/api.rst", "docs/page.mdx"),
        ("docs/specs/030-decision-policy.md", "docs/decisions.md"),  # a spec pull request among them
        ("docs/diagram.svg",),  # under docs/
        ("sub/notes.md",),
        ("changelog.d/1-x.md",),  # #2406: a changelog fragment
        ("docs/tests/notes.md",),  # #2406: under docs/, whatever its folders
    ],
)
def test_s055_15_a_docs_only_pr_needs_no_record(tmp_path: Path, files: tuple[str, ...]) -> None:
    proc = run_gate(tmp_path, None, {7: pr(files=files)}, "--bot-login", BOT, reviews={7: []})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert "reviews" not in calls_of(tmp_path)


@pytest.mark.parametrize(("old", "code"), [("src/guide.py", 9), ("skills/x/SKILL.md", 9), ("docs/old.md", 0)])
def test_s055_15_a_renamed_files_old_path_is_a_file_it_touches(tmp_path: Path, old: str, code: int) -> None:
    """gh pr view names a rename by its new path: the files API's previous_filename is read too"""
    data = pr(files=("docs/guide.md",), renamed={"docs/guide.md": old})
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: []})
    assert proc.returncode == code, proc.stdout + proc.stderr
    found = calls_of(tmp_path)
    assert found[-2:] == ["files", "reviews"] if code else found[-3:] == ["files", *COMPARE_READ]


@pytest.mark.parametrize(
    "files",
    [
        ("skills/github-pr-triage/SKILL.md",),
        (".claude/agents/reviewer.md",),
        (".claude-plugin/README.md",),
        ("CLAUDE.md",),
        ("sub/AGENTS.md",),
        ("REVIEW.md",),
        ("docs/guide.md", "src/app.py"),
        ("docs/guide.md", "Makefile"),
        # #2406: a .txt outside docs/ is code, as is a markdown file a test reads
        ("requirements.txt",),
        ("constraints.txt",),
        ("CMakeLists.txt",),
        ("LICENSE.txt",),
        ("tests/fixtures/x.md",),
        ("src/test/golden.md",),
        ("pkg/fixture/answer.rst",),
    ],
)
def test_s055_15_the_agents_instructions_or_any_other_file_needs_a_record(
    tmp_path: Path, files: tuple[str, ...]
) -> None:
    proc = run_gate(tmp_path, None, {7: pr(files=files)}, "--bot-login", BOT, reviews={7: []})
    assert (proc.returncode, proc.stdout) == (9, MAIN_UNREVIEWED + NO_RECORD + "\n"), proc.stderr


def test_s055_15_a_docs_file_past_the_first_hundred_is_read_before_the_records(tmp_path: Path) -> None:
    """gh pr view lists 100 files: a PR whose first hundred are docs reads the rest from the files API"""
    files = tuple(f"docs/p{i}.md" for i in range(100)) + ("src/app.py",)
    proc = run_gate(tmp_path, None, {7: pr(files=files)}, "--bot-login", BOT, reviews={7: []})
    assert (proc.returncode, proc.stdout) == (9, MAIN_UNREVIEWED + NO_RECORD + "\n"), proc.stderr


@pytest.mark.parametrize("files", [("src/app.py",), ("skills/x/SKILL.md",)])
def test_s055_15_a_persons_pr_needs_no_record(tmp_path: Path, files: tuple[str, ...]) -> None:
    proc = run_gate(tmp_path, None, {7: pr(body="Fixes #7", login="amy", files=files)}, "--bot-login", BOT)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert "reviews" not in calls_of(tmp_path)


# #1486: a docs-only diff that sets a spec's status to built claims a feature finished: it needs a record

FINISHED = "docs/specs/030-decision-policy.md"  # its own name: SPEC above is spec 054's, which other tests read
TO_BUILT = "@@ -1,4 +1,4 @@\n # S-030: Decisions\n \n-status: approved\n+status: built\n serves: G-2"
TO_APPROVED = "@@ -1,4 +1,4 @@\n # S-030: Decisions\n \n-status: draft\n+status: approved\n serves: G-2"
BUILT_BODY = "@@ -2,6 +2,6 @@\n \n status: built\n serves: G-2\n \n ## Problem\n-Teh gate\n+The gate"


# proves: S-055-15 (as amended by #1486: an agent's spec set to built needs a record)
@pytest.mark.parametrize(
    "data",
    [
        pytest.param(pr(files=(FINISHED,), patches={FINISHED: TO_BUILT}), id="status set to built"),
        pytest.param(pr(files=(FINISHED, "docs/guide.md"), patches={FINISHED: TO_BUILT}), id="beside other docs"),
        pytest.param(
            pr(files=(FINISHED,), renamed={FINISHED: "docs/specs/030-old.md"}, patches={FINISHED: TO_BUILT}),
            id="renamed",
        ),
        pytest.param(
            spec_pr(files=(FINISHED,), patches={FINISHED: "@@ -0,0 +1,3 @@\n+# S-030\n+\n+status: built"}),
            id="added already built",
        ),
        pytest.param(pr(files=(FINISHED,), patches={FINISHED: None}), id="patch unread: fail closed"),
    ],
)
def test_1486_a_spec_set_to_built_needs_a_record(tmp_path: Path, data: dict[str, Any]) -> None:
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: []}, issues={12: OPEN_ISSUE})
    assert (proc.returncode, proc.stdout) == (9, MAIN_UNREVIEWED + NO_RECORD + "\n"), proc.stderr
    assert calls_of(tmp_path).count("files") == 1  # the patch comes from the files read the gate made already


# proves: S-055-15 (as amended by #1486: a record of its head lets it land)
@pytest.mark.parametrize("records", [[recorded("merge")], [APPROVED]])
def test_1486_a_spec_set_to_built_with_a_record_of_its_head_is_ready(
    tmp_path: Path, records: list[dict[str, Any]]
) -> None:
    data = pr(files=(FINISHED,), patches={FINISHED: TO_BUILT})
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: records})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


# proves: S-055-15 (as amended by #1486: every other docs-only spec change keeps its verdict)
@pytest.mark.parametrize(
    "patches",
    [
        pytest.param({FINISHED: BUILT_BODY}, id="a typo in a built spec's body"),
        pytest.param({FINISHED: TO_APPROVED}, id="a spec set to approved"),
        pytest.param({FINISHED: ""}, id="a built spec renamed unchanged"),
        pytest.param({FINISHED: "@@ -3 +3 @@\n-status: built\n+status: approved"}, id="a built spec set back"),
        pytest.param({FINISHED: "@@ -9 +9 @@\n-old\n+A spec reads status: built once done"}, id="prose naming it"),
        pytest.param({FINISHED: "@@ -9 +9,2 @@\n old\n+ status: built"}, id="an indented line"),
    ],
)
def test_1486_any_other_docs_only_spec_change_needs_no_record(tmp_path: Path, patches: dict[str, str | None]) -> None:
    renamed = {FINISHED: "docs/specs/030-old.md"} if patches[FINISHED] == "" else None
    data = pr(files=(FINISHED,), patches=patches, renamed=renamed)
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: []})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert "reviews" not in calls_of(tmp_path)


# proves: S-055-15 (as amended by #1486: only a numbered spec's status counts)
@pytest.mark.parametrize("path", ["docs/specs/TEMPLATE.md", "docs/guide.md", "docs/specs/notes.md"])
def test_1486_a_built_line_outside_a_numbered_spec_needs_no_record(tmp_path: Path, path: str) -> None:
    data = pr(files=(path,), patches={path: TO_BUILT})
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, reviews={7: []})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert "reviews" not in calls_of(tmp_path)


# proves: S-055-15 (as amended by #1486: a person's PR still needs no record)
def test_1486_a_persons_pr_setting_a_spec_built_needs_no_record(tmp_path: Path) -> None:
    data = pr(body="Fixes #7", login="amy", files=(FINISHED,), patches={FINISHED: TO_BUILT})
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert "reviews" not in calls_of(tmp_path)


# Spec 056: the land window holds a green pull request of a held class as QUEUED

WINDOW_CONFIG = """\
[land.window]
timezone = "Asia/Nicosia"
labels = ["rollout:normal", "rollout:high"]
bypass_labels = ["revert"]
"""
FAKE_WINDOW_UVX = """#!{python}
import json, os, sys
here = os.path.dirname(os.path.abspath(sys.argv[0]))
with open(os.path.join(here, "uvx-calls"), "a") as calls:
    calls.write(json.dumps(sys.argv[1:]) + "\\n")
path = os.path.join(here, "window.json")
if "window" not in sys.argv[1:] or not os.path.exists(path):
    sys.exit("error: .github/shipmill.toml [land.window]: timezone 'Nowhere/Here' is not a known time zone")
print(open(path).read())
"""
CLOSED = {
    "open": False,
    "opens": "2026-11-16T10:00:00+02:00",
    "closes": None,
    "next_merge": "2000-01-01T22:00:00+02:00",
}
OPEN = {"open": True, "opens": None, "closes": "2026-11-16T18:00:00+02:00", "next_merge": "2000-01-01T11:00:00+02:00"}
SPACED = {**OPEN, "next_merge": "2099-01-01T11:30:00+02:00"}  # later than any now the test runs at
HELD = ("rollout:high", "docs")


def window_as(tmp_path: Path, state: dict[str, Any] | None) -> Path:
    """A uvx on the gate's PATH whose `shipmill window --json` prints state (None: it fails, as
    for a malformed [land.window]); its calls are recorded"""
    fakes = tmp_path / "fakes"
    fakes.mkdir(exist_ok=True)
    uvx = fakes / "uvx"
    uvx.write_text(FAKE_WINDOW_UVX.format(python=sys.executable), encoding="utf-8")
    uvx.chmod(0o700)
    if state is not None:
        record = {
            "configured": True,
            "timezone": "Asia/Nicosia",
            "labels": ["rollout:normal", "rollout:high"],
            "bypass_labels": ["revert"],
            "queued_label": "land-queued",
            "spacing_minutes": 30,
            "last_held_merge": None,
            **state,
        }
        (fakes / "window.json").write_text(json.dumps(record), encoding="utf-8")
    return fakes / "uvx-calls"


@pytest.fixture
def windowed(tmp_path: Path) -> Path:
    return checkout(tmp_path, {".github/shipmill.toml": WINDOW_CONFIG})


def held(**kw: Any) -> dict[str, Any]:
    """A person's green PR carrying a held label and one that holds nothing"""
    kw.setdefault("labels", HELD)
    return pr(body="Fixes #7", login="amy", **kw)


def label_reads(tmp_path: Path) -> list[list[str]]:
    return [c["args"] for c in gh_calls(tmp_path) if c["args"][-2:] == ["--json", "labels"]]


QUEUED_LINE = MAIN_READY.replace("READY", "QUEUED").rstrip("\n")


def test_s056_4_a_held_pr_reads_queued_while_the_window_is_closed(tmp_path: Path, windowed: Path) -> None:
    record = window_as(tmp_path, CLOSED)
    proc = run_gate(tmp_path, windowed, {7: held()})
    assert proc.returncode == gate.QUEUED == 10, proc.stdout + proc.stderr
    assert proc.stdout.splitlines() == [
        QUEUED_LINE,
        "  queued: held by the land window (rollout:high); opens 2026-11-16 10:00 Asia/Nicosia",
    ]
    cli = ["--repo", str(windowed), "window", "--json", "--ref", "origin/main"]
    assert uvx_calls(record) == [[f"shipmill=={PLUGIN_VERSION}", *cli]]  # run as zone classify is
    assert label_reads(tmp_path) == [["pr", "view", "7", "--json", "labels"]]


def test_s056_4_the_window_is_read_once_per_base_and_pass(tmp_path: Path, windowed: Path) -> None:
    record = window_as(tmp_path, CLOSED)
    proc = run_gate(tmp_path, windowed, {7: held(), 8: held(labels=("rollout:normal",))})
    assert proc.returncode == 10, proc.stdout + proc.stderr
    assert "  queued: held by the land window (rollout:normal); opens 2026-11-16 10:00 Asia/Nicosia" in proc.stdout
    assert len(uvx_calls(record)) == 1


def test_s056_5_a_held_pr_reads_queued_while_the_spacing_holds_it(tmp_path: Path, windowed: Path) -> None:
    window_as(tmp_path, SPACED)
    proc = run_gate(tmp_path, windowed, {7: held()})
    assert proc.returncode == 10, proc.stdout + proc.stderr
    assert proc.stdout.splitlines() == [QUEUED_LINE, "  queued: spacing: the next held merge after 11:30 Asia/Nicosia"]


def test_s056_5_a_held_pr_reads_ready_once_the_spacing_passed(tmp_path: Path, windowed: Path) -> None:
    window_as(tmp_path, OPEN)
    proc = run_gate(tmp_path, windowed, {7: held()})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


def test_s056_5_the_spacing_is_read_against_the_given_now() -> None:
    shown = {"configured": True, "timezone": "Asia/Nicosia", "labels": ["h"], "bypass_labels": []}
    window = parse_window(json.dumps({**shown, **OPEN, "next_merge": "2026-11-16T11:30:00+02:00"}), "origin/main")
    assert window is not None
    before = dt.datetime(2026, 11, 16, 9, 29, tzinfo=dt.UTC)
    line = QueuedLine(Hold.SPACING, "spacing: the next held merge after 11:30 Asia/Nicosia")
    assert queued(window.now, window.held(("h",)), before) == (line,)
    assert queued(window.now, window.held(("h",)), before.replace(minute=30)) == ()  # no longer later
    assert queued(window.now, window.held(("other",)), before) == ()


@pytest.mark.parametrize("labels", [(), ("docs",), ("rollout:high", "revert")])
@pytest.mark.parametrize("state", [CLOSED, SPACED])
def test_s056_6_a_pr_with_no_held_label_or_a_bypass_label_reads_ready(
    tmp_path: Path, windowed: Path, labels: tuple[str, ...], state: dict[str, Any]
) -> None:
    window_as(tmp_path, state)
    proc = run_gate(tmp_path, windowed, {7: held(labels=labels)})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


def test_s056_6_a_base_without_land_window_reads_neither_window_nor_labels(tmp_path: Path) -> None:
    work = checkout(tmp_path, {".github/shipmill.toml": "[lanes.stable]\n"})
    record = window_as(tmp_path, CLOSED)
    proc = run_gate(tmp_path, work, {7: held()})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert uvx_calls(record) == [] and label_reads(tmp_path) == []


def test_s056_6_a_pr_into_another_branch_is_not_held(tmp_path: Path, windowed: Path) -> None:
    """one window per repo, for pull requests into the default branch"""
    record = window_as(tmp_path, CLOSED)
    proc = run_gate(tmp_path, windowed, {7: {**held(), "baseRefName": "release"}})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert uvx_calls(record) == [] and label_reads(tmp_path) == []


def red(**kw: Any) -> dict[str, Any]:
    data = held(**kw)
    data["statusCheckRollup"] = [{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}]
    return data


def running(**kw: Any) -> dict[str, Any]:
    data = held(**kw)
    data["statusCheckRollup"] = [{"name": "test", "status": "IN_PROGRESS", "conclusion": None}]
    return data


@pytest.mark.parametrize(("data", "code"), [(red(), 1), (running(), 3)])
def test_s056_6_a_held_red_or_pending_pr_keeps_its_verdict(
    tmp_path: Path, windowed: Path, data: dict[str, Any], code: int
) -> None:
    window_as(tmp_path, CLOSED)
    proc = run_gate(tmp_path, windowed, {7: data})
    assert proc.returncode == code, proc.stdout + proc.stderr
    assert "queued:" not in proc.stdout and label_reads(tmp_path) == []


def test_s056_6_a_held_pr_refused_or_waiting_on_a_decision_keeps_its_verdict(tmp_path: Path) -> None:
    files = {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW, ".github/shipmill.toml": WINDOW_CONFIG}
    work = checkout(tmp_path, files)
    window_as(tmp_path, CLOSED)
    refused = run_gate(tmp_path, work, {7: pr(body="none", labels=HELD)}, "--bot-login", BOT)
    assert refused.returncode == 6, refused.stdout + refused.stderr
    asking = run_gate(tmp_path, work, {7: pr(files=("src/land.py",), labels=HELD)}, "--bot-login", BOT)
    assert asking.returncode == 5, asking.stdout + asking.stderr
    assert "queued:" not in refused.stdout + asking.stdout


def test_s056_6_queued_ranks_between_pending_and_blocked(tmp_path: Path, windowed: Path) -> None:
    window_as(tmp_path, CLOSED)
    assert run_gate(tmp_path, windowed, {7: running(), 8: held()}).returncode == 10
    conflicting = held()
    conflicting["mergeable"] = "CONFLICTING"
    assert run_gate(tmp_path, windowed, {7: conflicting, 8: held()}).returncode == 4


def test_s056_6_wait_doesnt_poll_on_queued() -> None:
    queued = judged(PASSED, queued=("held by the land window (rollout:high); opens 2026-11-16 10:00 Asia/Nicosia",))
    assert queued.verdict == gate.QUEUED
    assert not polls([queued])
    assert not polls([queued, judged(RUNNING)])  # the worst verdict decides, as for any other


@pytest.mark.parametrize("data", [held(), red(), held(labels=())])
def test_s056_7_a_failing_shipmill_window_exits_2(tmp_path: Path, windowed: Path, data: dict[str, Any]) -> None:
    window_as(tmp_path, None)
    proc = run_gate(tmp_path, windowed, {7: data})
    assert (proc.returncode, proc.stdout) == (2, ""), proc.stdout + proc.stderr
    assert "--ref origin/main` failed: error: .github/shipmill.toml [land.window]: timezone" in proc.stderr
    assert "every PR into origin/main waits until it reads" in proc.stderr


GIVEN = {"configured": True, "timezone": "UTC", "bypass_labels": []}


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("not json", "printed no JSON"),
        ("{}", "no configured flag"),
        (json.dumps({**GIVEN, "labels": ["h"]}), "no open flag"),
        (json.dumps({**GIVEN, **CLOSED, "labels": "h"}), "labels 'h', not a list of labels"),
        (json.dumps({**GIVEN, **CLOSED, "labels": [], "next_merge": "soon"}), "next_merge 'soon', not a time"),
        (json.dumps({**GIVEN, **CLOSED, "labels": [], "next_merge": None}), "next_merge None, not a time"),
    ],
)
def test_s056_7_a_window_the_gate_cant_read_stops_it(text: str, error: str) -> None:
    with pytest.raises(GateError, match=re.escape(error)):
        parse_window(text, "origin/main")


def test_s056_7_configured_false_holds_nothing() -> None:
    assert parse_window('{"configured": false}', "origin/main") is None


def test_s055_13_s056_6_an_unreviewed_held_pr_reads_unreviewed_not_queued(tmp_path: Path, windowed: Path) -> None:
    """QUEUED only takes READY's place: a held agent's code PR with no record reads UNREVIEWED, and
    QUEUED once a merge record covers its head; the window is read either way"""
    record = window_as(tmp_path, CLOSED)
    data = pr(labels=HELD)
    proc = run_gate(tmp_path, windowed, {7: data}, "--bot-login", BOT, reviews={7: []})
    assert (proc.returncode, proc.stdout) == (9, MAIN_UNREVIEWED + NO_RECORD + "\n"), proc.stderr
    assert len(uvx_calls(record)) == 1 and label_reads(tmp_path) == []
    reviewed = run_gate(tmp_path, windowed, {7: data}, "--bot-login", BOT, reviews={7: [recorded("merge")]})
    assert reviewed.returncode == 10, reviewed.stdout + reviewed.stderr
    assert "  queued: held by the land window (rollout:high)" in reviewed.stdout
    assert RANK.index(gate.QUEUED) < RANK.index(gate.UNREVIEWED)


def test_s055_13_s056_6_unreviewed_outranks_queued_and_stops_the_wait() -> None:
    held_back = judged(PASSED, unreviewed="no review", queued=("spacing",))
    assert held_back.verdict == gate.UNREVIEWED
    assert not polls([held_back, judged(PASSED, queued=("spacing",))])


# S-067-7, S-067-8: the spec of accepted work lands at notify on the App's decided comment

# classify as the gate runs it: the accepted-spec zone at the level the config at --ref sets
FAKE_LEVEL_UVX = """#!{python}
import json, subprocess, sys
args = sys.argv[1:]
repo, ref = args[args.index("--repo") + 1], args[args.index("--ref") + 1]
show = ["git", "-C", repo, "show", ref + ":.github/shipmill.toml"]
config = subprocess.run(show, capture_output=True, text=True, check=True).stdout
level = "notify" if 'accepted-spec = "notify"' in config else "ask"
zone = {{"zone": "accepted-spec", "level": level, "reason": "{reason}"}}
print(json.dumps({{"level": level, "zones": [zone], "candidates": []}}))
"""
ACCEPTED_REASON = "docs/specs/054-release-digest.md approves the spec of accepted #12"
NOTIFY_CONFIG = AGENTS + '\n[decisions]\naccepted-spec = "notify"\n'
ASK_CONFIG = AGENTS + '\n[decisions]\naccepted-spec = "ask"\n'
NOTIFY_LINE = f"  notify: accepted-spec: {ACCEPTED_REASON}"
ACCEPTED_ASK = f"  needs-decision: accepted-spec: {ACCEPTED_REASON}"


def classify_levels(tmp_path: Path) -> None:
    """A uvx on the gate's PATH whose classify reads the accepted-spec level from the config at --ref"""
    fakes = tmp_path / "fakes"
    fakes.mkdir(exist_ok=True)
    uvx = fakes / "uvx"
    uvx.write_text(FAKE_LEVEL_UVX.format(python=sys.executable, reason=ACCEPTED_REASON), encoding="utf-8")
    uvx.chmod(0o700)


def based(tmp_path: Path, work: Path, config: str | None) -> None:
    """origin's main with config as its .github/shipmill.toml (None keeps the [agents] alone), fetched"""
    classify_levels(tmp_path)
    if config is not None:
        committed(tmp_path / "origin", {".github/shipmill.toml": config}, "Set the levels")
        git(work, "fetch", "-q", "origin")


DECIDED_UNTIL = dt.datetime(2026, 11, 2, 11, tzinfo=dt.UTC)


def decided_comment(
    head: str | None = HEAD_SHA,
    zone: str = "accepted-spec",
    login: str = "shipmill-demo",
    association: str = "NONE",
    bot: bool = True,
    when: str = at(11),
) -> dict[str, Any]:
    """The decided comment a session posts on a spec PR in accepted-spec at notify (needs-decision.md,
    A decided comment): its head line names head in full; None leaves it out"""
    body = questions.decided(
        zone,
        DECIDED_UNTIL,
        "spec 054 is approved, taking every recommendation.",
        why="#12 is accepted work (S-067-4).",
        not_taken="asking you first.",
        head=head,
    )
    return comment(body, when, login=login, association=association, bot=bot)


def spec_gate(
    tmp_path: Path, work: Path, data: dict[str, Any], pr_thread: dict[str, Any], *args: str
) -> subprocess.CompletedProcess[str]:
    """The gate on #7, the App's spec PR for the open #12, its thread pr_thread"""
    flags = args or ("--bot-login", BOT)
    return run_gate(tmp_path, work, {7: data}, *flags, issues=ISSUES, threads={7: pr_thread})


def test_s067_7_a_spec_pr_lands_on_the_apps_decided_comment_naming_its_head(tmp_path: Path, agents: Path) -> None:
    """no question and no answer: the base sets accepted-spec to notify, and the App decided at the head"""
    based(tmp_path, agents, NOTIFY_CONFIG)
    proc = spec_gate(tmp_path, agents, spec_pr(), thread(decided_comment()))
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY + NOTIFY_LINE + "\n"), proc.stderr


def test_s067_7_a_head_whose_spec_changed_only_in_format_is_still_covered(tmp_path: Path, agents: Path) -> None:
    """a decided head, then a rebase and a rewrap: specs.py same-approval reads them the same (D-81)"""
    based(tmp_path, agents, NOTIFY_CONFIG)
    decided_at = branched(tmp_path, agents, {SPEC: SPEC_TEXT})
    git(agents, "rebase", "-q", "origin/main")
    head = committed(agents, {SPEC: SPEC_TEXT.replace("out and nobody", "out\nand nobody")}, "Rewrap")
    data = headed(head, ((head, at(13)),), body=SPEC_BODY, files=(SPEC,), added=(SPEC,))
    proc = spec_gate(tmp_path, agents, data, thread(decided_comment(decided_at)))
    assert (proc.returncode, proc.stdout) == (0, ready_line(head) + NOTIFY_LINE + "\n"), proc.stderr


@pytest.mark.parametrize("config", [None, ASK_CONFIG], ids=["unset", "ask"])
def test_s067_8_a_base_at_ask_or_unset_needs_the_maintainers_answer(
    tmp_path: Path, agents: Path, config: str | None
) -> None:
    """the App's decided comment counts for nothing at ask; the maintainer's answer still lands it"""
    based(tmp_path, agents, config)
    proc = spec_gate(tmp_path, agents, spec_pr(), thread(decided_comment()))
    assert proc.returncode == gate.NEEDS_DECISION == 5, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [ACCEPTED_ASK]
    answered = spec_gate(tmp_path, agents, spec_pr(), thread(decided_comment(), asked(at(12)), comment("1", at(13))))
    assert (answered.returncode, answered.stdout) == (0, MAIN_READY), answered.stderr


def test_s067_8_the_heads_config_at_notify_lifts_nothing(tmp_path: Path, agents: Path) -> None:
    """the levels are the base's (D-48): a spec PR setting accepted-spec to notify itself still asks"""
    based(tmp_path, agents, None)
    decided_at = branched(tmp_path, agents, {SPEC: SPEC_TEXT, ".github/shipmill.toml": NOTIFY_CONFIG})
    data = headed(decided_at, body=SPEC_BODY, files=(SPEC, ".github/shipmill.toml"), added=(SPEC,))
    proc = spec_gate(tmp_path, agents, data, thread(decided_comment(decided_at)))
    assert proc.returncode == 5, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [ACCEPTED_ASK]


def test_s067_8_a_spec_changed_since_the_decided_head_needs_a_new_decided_comment(tmp_path: Path, agents: Path) -> None:
    based(tmp_path, agents, NOTIFY_CONFIG)
    decided_at = branched(tmp_path, agents, {SPEC: SPEC_TEXT})
    head = committed(agents, {SPEC: SPEC_TEXT + "- S-054-2: the digest names each pull request\n"}, "Add one")
    data = headed(head, ((head, at(13)),), body=SPEC_BODY, files=(SPEC,), added=(SPEC,))
    proc = spec_gate(tmp_path, agents, data, thread(decided_comment(decided_at)))
    assert proc.returncode == 5, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [
        f"  needs-decision: accepted-spec: decided at {decided_at[:7]}, and the change differs since; post a new "
        "decided comment naming the head",
        NOTIFY_LINE,
    ]
    renewed = spec_gate(tmp_path, agents, data, thread(decided_comment(decided_at), decided_comment(head, when=at(14))))
    assert (renewed.returncode, renewed.stdout) == (0, ready_line(head) + NOTIFY_LINE + "\n"), renewed.stderr


NOT_DECIDED = (
    f"  needs-decision: accepted-spec: no decided comment of {BOT} on record; post one with the `decision "
    "decide` command, which names the head in its decided marker's head key"
)


@pytest.mark.parametrize(
    ("comments", "line"),
    [
        pytest.param((), NOT_DECIDED, id="none"),
        pytest.param(
            (decided_comment(zone="interpretation"),),
            f"  needs-decision: accepted-spec: the newest decided comment of {BOT} is for the zone interpretation; "
            "post one for accepted-spec naming the head",
            id="another zone",
        ),
        pytest.param(
            (decided_comment(), decided_comment(zone="security", when=at(12))),
            f"  needs-decision: accepted-spec: the newest decided comment of {BOT} is for the zone security; "
            "post one for accepted-spec naming the head",
            id="a newer one for another zone",
        ),
        pytest.param((decided_comment(login="romamo", association="OWNER", bot=False),), NOT_DECIDED, id="the owner"),
        pytest.param((decided_comment(login="amy", association="NONE", bot=False),), NOT_DECIDED, id="an outsider"),
        pytest.param((decided_comment(login="other-app"),), NOT_DECIDED, id="another bot"),
        pytest.param(
            (decided_comment(head=None),),
            "  needs-decision: accepted-spec: the decided comment names no head: post it again with the "
            "`decision decide` command, which names it in the decided marker's head key",
            id="no head line",
        ),
        pytest.param(
            (decided_comment(head=HEAD_SHA[:7] + "0" * 33),),
            "  needs-decision: accepted-spec: decided at abcdef0, and the change differs since; post a new decided "
            "comment naming the head",
            id="a head sharing the prefix",
        ),
    ],
)
def test_s067_8_only_the_apps_newest_decided_comment_for_accepted_spec_counts(
    tmp_path: Path, agents: Path, comments: tuple[dict[str, Any], ...], line: str
) -> None:
    based(tmp_path, agents, NOTIFY_CONFIG)
    proc = spec_gate(tmp_path, agents, spec_pr(), thread(*comments))
    assert proc.returncode == 5, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [line, NOTIFY_LINE]


def test_s067_8_without_bot_login_no_decided_comment_counts(tmp_path: Path, agents: Path) -> None:
    based(tmp_path, agents, NOTIFY_CONFIG)
    proc = spec_gate(tmp_path, agents, spec_pr(), thread(decided_comment()), "--agent")
    assert proc.returncode == 5, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [
        "  needs-decision: accepted-spec: no --bot-login names who posts the decided comment, so none counts",
        NOTIFY_LINE,
    ]


def test_s067_7_the_thread_is_read_once_for_the_decided_comment_and_the_answer(tmp_path: Path, agents: Path) -> None:
    """with no decided comment the maintainer's answer at the head still lands it, from one thread read"""
    based(tmp_path, agents, NOTIFY_CONFIG)
    proc = spec_gate(tmp_path, agents, spec_pr(), thread(asked(), comment("1", at(12))))
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY + NOTIFY_LINE + "\n"), proc.stderr
    calls = calls_of(tmp_path)
    assert (calls.count("graphql"), calls.count("thread")) == (1, 1)  # the spec's issue, and the thread once


# #2479: a spec PR adding a draft spec, its zones as shipmill's own classify gives them


def draft_spec_zones(config: str, filed: SpecIssue) -> list[dict[str, Any]]:
    """classify's zones for #7 adding SPEC as a draft, its body `Spec for #12`, #12 filed as filed is"""
    policy = read_settings(loads(config, "base"), "base")
    texts = {(decide_cli.HEAD, SPEC): decide_cli.spec_text("draft")}
    added = (FileChange(SPEC, "added", decide_cli.patch("x")),)
    pulls = decide_cli.FakePulls(added, texts, body=SPEC_BODY, issues={12: filed})
    found = classify_change(ChangeBase(policy, {}, None), pulls, pulls.pull_change(7))
    return printed_zones(found)


def test_2479_an_unanswered_draft_spec_pr_needs_a_decision_and_the_answer_lands_it(
    tmp_path: Path, agents: Path
) -> None:
    """#2375's shape: the App's feature issue, a draft spec, no question and no answer"""
    apps = decide_cli.issue(login="shipmill-demo", bot=True, association="NONE", body=f"x\n\n{MARKER}")
    [scope] = draft_spec_zones(POLICY + '\n[decisions]\naccepted-spec = "notify"\n', apps)
    assert (scope["zone"], scope["level"]) == ("scope", "ask")
    classify_as(tmp_path, {7: [scope]})
    unanswered = spec_gate(tmp_path, agents, spec_pr(), thread())
    assert unanswered.returncode == gate.NEEDS_DECISION == 5, unanswered.stdout + unanswered.stderr
    assert unanswered.stdout.splitlines()[1:] == [f"  needs-decision: scope: {scope['reason']}"]
    answered = spec_gate(tmp_path, agents, spec_pr(), thread(asked(), comment("1", at(12))))
    assert (answered.returncode, answered.stdout) == (0, MAIN_READY), answered.stdout + answered.stderr


def test_2479_a_draft_spec_of_accepted_work_at_notify_lands_on_the_apps_decided_comment(
    tmp_path: Path, agents: Path
) -> None:
    [accepted] = draft_spec_zones(POLICY + '\n[decisions]\naccepted-spec = "notify"\n', decide_cli.issue())
    assert (accepted["zone"], accepted["level"]) == ("accepted-spec", "notify")
    classify_as(tmp_path, {7: [accepted]})
    notify = f"  notify: accepted-spec: {accepted['reason']}"
    undecided = spec_gate(tmp_path, agents, spec_pr(), thread())
    assert undecided.returncode == 5, undecided.stdout + undecided.stderr
    assert undecided.stdout.splitlines()[1:] == [NOT_DECIDED, notify]
    landed = spec_gate(tmp_path, agents, spec_pr(), thread(decided_comment()))
    assert (landed.returncode, landed.stdout) == (0, MAIN_READY + notify + "\n"), landed.stderr


# #1309: a trusted veto of a decision taken at notify blocks the merge (D-48)

DECIDED_MARK = questions.decided("security", DECIDED_UNTIL, "the workflow change lands.")
VETO = comment("Veto: keep the old workflow", at(12))
VETOED_LINE = "  decided: vetoed by @romamo at 2026-11-01T12:00:00Z, not handled"
MAIN_BLOCKED = MAIN_READY.replace("READY", "BLOCKED")


def decided_by_app(when: str = at(11)) -> dict[str, Any]:
    return comment(DECIDED_MARK, when, login="shipmill-demo", association="NONE", bot=True)


def veto_gate(
    tmp_path: Path, body: str = "Fixes #12", pr_comments: tuple[dict[str, Any], ...] = (), **kw: Any
) -> subprocess.CompletedProcess[str]:
    """The gate on #7, a person's PR with body, its thread holding pr_comments, outside a checkout"""
    data = pr(body=body, login="amy")
    return run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, threads={7: thread(*pr_comments)}, **kw)


def test_1309_a_veto_on_the_pr_blocks_the_merge(tmp_path: Path) -> None:
    proc = veto_gate(tmp_path, pr_comments=(decided_by_app(), VETO))
    assert (proc.returncode, proc.stdout) == (gate.BLOCKED, MAIN_BLOCKED + VETOED_LINE + "\n"), proc.stderr


def test_1309_a_veto_on_the_issue_the_pr_closes_blocks_the_merge(tmp_path: Path) -> None:
    proc = veto_gate(tmp_path, issues={12: thread(decided_by_app(), VETO)})
    assert (proc.returncode, proc.stdout) == (gate.BLOCKED, MAIN_BLOCKED + VETOED_LINE + "\n"), proc.stderr
    # the PR's thread, which names its issue by GitHub's closing reference (spec 160 E5), then the
    # issue's, besides the closing keywords' issue read (D-76)
    assert calls_of(tmp_path) == ["pr view", *THREAD_READ, *ISSUES_READ, *CLOSERS_READ, *BASE_READS]
    threads = [a for c in gh_calls(tmp_path) for a in c["args"] if "pullRequest(number: 7)" in a]
    named = [a for c in gh_calls(tmp_path) for a in c["args"] if "i12: issueOrPullRequest(number: 12)" in a]
    assert len(threads) == 1 and "closingIssuesReferences" in threads[0] and len(named) == 2, threads


HANDLED = comment(
    thread_texts.veto_handled("security", "Reverted the decision."),
    at(13),
    login="shipmill-demo",
    association="NONE",
    bot=True,
)


@pytest.mark.parametrize(
    "comments",
    [
        pytest.param((decided_by_app(), VETO, HANDLED), id="a handled veto"),
        pytest.param(
            (decided_by_app(), comment("Veto", at(12), login="amy", association="CONTRIBUTOR")), id="outsider"
        ),
        pytest.param((decided_by_app(), comment("veto\n\n<!-- shipmill:agent -->", at(12))), id="agent marker"),
        pytest.param((decided_by_app(), comment("I would not veto this", at(12))), id="veto mid-comment"),
        pytest.param((VETO, decided_by_app(at(13))), id="a veto older than the marker"),
        pytest.param((VETO,), id="no decided marker"),
    ],
)
def test_1309_a_veto_triage_state_doesnt_read_as_vetoed_keeps_the_verdict(
    tmp_path: Path, comments: tuple[dict[str, Any], ...]
) -> None:
    on_pr = veto_gate(tmp_path, pr_comments=comments)
    assert (on_pr.returncode, on_pr.stdout) == (0, MAIN_READY), on_pr.stderr
    on_issue = veto_gate(tmp_path, issues={12: thread(*comments)})
    assert (on_issue.returncode, on_issue.stdout) == (0, MAIN_READY), on_issue.stderr


def test_1309_a_veto_on_an_issue_the_pr_is_only_part_of_keeps_the_verdict(tmp_path: Path) -> None:
    proc = veto_gate(tmp_path, body="Part of #12", issues={12: thread(decided_by_app(), VETO)})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


# #1330: a thread cut off at its newest 100 comments, its decided marker older than them
CUT_OFF_LINE = (
    "  decided: the thread of #{n} is cut off at 100 comments: a veto in it can't be ruled out handled or not, "
    "so a person looks"
)
# S-160-13: such a thread holds the pull request on an unread text it can't rule out, failing closed
UNREAD_CUT = "  unread: #{n} has more than 100 comments; only the newest 100 were read"


@pytest.mark.parametrize("where", [7, 12], ids=["on the PR", "on the issue it closes"])
def test_1330_a_veto_in_a_cut_off_thread_blocks_the_merge(tmp_path: Path, where: int) -> None:
    """the decided marker is older than the window read, so unhandled_veto finds none in it; a
    trusted veto in the window can't be ruled out, and the PR reads BLOCKED (exit 4)"""
    cut = thread(comment("an earlier note", at(11)), VETO, whole=False)
    threads = {7: cut if where == 7 else thread()}
    issues = {12: cut if where == 12 else thread()}
    data = pr(body="Fixes #12", login="amy")
    proc = run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, threads=threads, issues=issues)
    line = CUT_OFF_LINE.format(n=where) + "\n" + UNREAD_CUT.format(n=where)
    assert (proc.returncode, proc.stdout) == (gate.BLOCKED, MAIN_BLOCKED + line + "\n"), proc.stderr


@pytest.mark.parametrize(
    "comments",
    [
        pytest.param((comment("an earlier note", at(11)),), id="no veto in the window"),
        pytest.param((VETO, HANDLED), id="a veto handled in the window"),
        pytest.param((comment("Veto", at(12), login="amy", association="CONTRIBUTOR"),), id="outsider"),
        pytest.param((comment("veto\n\n<!-- shipmill:agent -->", at(12)),), id="agent marker"),
    ],
)
def test_1330_s160_13_a_cut_off_thread_with_no_open_veto_holds_it_on_its_unread_comments(
    tmp_path: Path, comments: tuple[dict[str, Any], ...]
) -> None:
    """no veto holds it, but an unread comment older than the window can't be ruled out (S-160-13)"""
    proc = veto_gate(tmp_path, issues={12: thread(*comments, whole=False)})
    assert proc.returncode == gate.BLOCKED, proc.stderr
    assert proc.stdout.startswith(MAIN_BLOCKED) and UNREAD_CUT.format(n=12) in proc.stdout.splitlines()
    assert not any(line.startswith("  decided:") for line in proc.stdout.splitlines())


def test_1330_a_complete_thread_reads_as_before(tmp_path: Path) -> None:
    """the same window, whole: no decided marker, so no veto counts"""
    proc = veto_gate(tmp_path, issues={12: thread(comment("an earlier note", at(11)), VETO)})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


def test_1330_an_unhandled_veto_in_a_cut_off_thread_reads_as_before(tmp_path: Path) -> None:
    """the decided marker is in the window: the veto reads as #1309 reads it"""
    proc = veto_gate(tmp_path, issues={12: thread(decided_by_app(), VETO, whole=False)})
    found = MAIN_BLOCKED + VETOED_LINE + "\n" + UNREAD_CUT.format(n=12) + "\n"
    assert (proc.returncode, proc.stdout) == (gate.BLOCKED, found), proc.stderr


# #1943: an agent branch's name, <prefix>/<N>-<slug> (D-91's shape), names an issue whose allowed files hold
# the PR whatever its body links, so dropping the body's `Part of #N` drops no files: hold (spec 085)
BRANCH_HELD = MAIN_READY.replace("READY", "NEEDS_DECISION")


def files_verdict(*files: str, when: str = at(9)) -> dict[str, Any]:
    """The App's implement verdict on an issue, its `- Files:` line naming files in backticks"""
    named = ", ".join(f"`{f}`" for f in files)
    body = f"Triage: **implement**.\n\n- Files: {named}\n\n<!-- shipmill:agent -->\n"
    return comment(body, when, login="shipmill-demo", association="NONE", bot=True)


def branch_gate(
    tmp_path: Path,
    body: str,
    branch: str,
    issues: dict[int, dict[str, Any]],
    files: tuple[str, ...] = ("src/a.py", LOG),
    login: str = "app/shipmill-demo",
) -> subprocess.CompletedProcess[str]:
    """The gate on #7, a green PR changing files from the head branch branch, outside a checkout"""
    data = pr(body=body, files=files, login=login)
    threads = {7: {**thread(), "headRefName": branch}}  # the PR's thread, as its GraphQL read asks it
    return run_gate(tmp_path, None, {7: data}, "--bot-login", BOT, threads=threads, issues=issues)


@pytest.mark.parametrize("branch", ["docs/12-record-the-decision", "fix/12-y"])
def test_1943_a_body_dropping_its_link_keeps_the_branch_issues_allowance(tmp_path: Path, branch: str) -> None:
    """#1720 rewrote its body without `Part of #1706` and read READY: the branch still names #12"""
    proc = branch_gate(tmp_path, "Record the decision", branch, {12: thread(files_verdict("src/a.py"))})
    line = f"  files: {LOG} is outside what #12 allows\n"
    assert (proc.returncode, proc.stdout) == (gate.NEEDS_DECISION, BRANCH_HELD + line), proc.stderr
    (query,) = [a for c in gh_calls(tmp_path) for a in c["args"] if a.startswith("query=") and "pullRequest(" in a]
    assert "pullRequest(number: 7) { headRefName " in query
    assert calls_of(tmp_path).count("graphql") == 1  # the branch's issue, which the body doesn't name


def test_1943_a_branch_and_a_body_naming_different_issues_check_both_allowances(tmp_path: Path) -> None:
    issues = {12: thread(files_verdict("src/a.py")), 13: thread(files_verdict(LOG))}
    assert branch_gate(tmp_path, own_part(13), "fix/12-y", issues).stdout == MAIN_READY
    ci = ".github/workflows/ci.yml"
    proc = branch_gate(tmp_path, own_part(13), "fix/12-y", issues, files=("src/a.py", LOG, ci))
    line = f"  files: {ci} is outside what #12, #13 allow\n"
    assert (proc.returncode, proc.stdout) == (gate.NEEDS_DECISION, BRANCH_HELD + line), proc.stderr


def test_1943_a_branch_naming_the_issue_the_body_links_reads_as_before(tmp_path: Path) -> None:
    proc = branch_gate(tmp_path, own_part(12), "fix/12-y", {12: thread(files_verdict("src/a.py"))})
    line = f"  files: {LOG} is outside what #12 allows\n"
    assert (proc.returncode, proc.stdout) == (gate.NEEDS_DECISION, BRANCH_HELD + line), proc.stderr
    assert calls_of(tmp_path).count("graphql") == 1  # the body's issue, which the branch names too


@pytest.mark.parametrize(
    ("branch", "issues"),
    [
        pytest.param("amy/record-the-decision", {12: thread(files_verdict("src/a.py"))}, id="no number"),
        pytest.param("12-record-the-decision", {12: thread(files_verdict("src/a.py"))}, id="no prefix"),
        pytest.param("fix/12", {12: thread(files_verdict("src/a.py"))}, id="no slug"),
        pytest.param("fix/99-gone", {}, id="no such issue"),
        pytest.param("fix/12-a-pr", {12: {"__typename": "PullRequest"}}, id="a pull request"),
        pytest.param("fix/12-y", {12: thread(files_verdict("src/a.py", when=at(11)))}, id="a verdict after the PR"),
    ],
)
def test_1943_a_branch_naming_no_issue_with_an_allowance_reads_as_before(
    tmp_path: Path, branch: str, issues: dict[int, dict[str, Any]]
) -> None:
    proc = branch_gate(tmp_path, "Record the decision", branch, issues)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


def test_1943_a_persons_pr_on_an_issue_branch_reads_as_before(tmp_path: Path) -> None:
    proc = branch_gate(
        tmp_path, "Record the decision", "fix/12-y", {12: thread(files_verdict("src/a.py"))}, login="amy"
    )
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


# #1482: a maintainer's veto relayed by a session through the App (D-103)
RELAY_HEADER = "Decision by `@romamo`, relayed by Claude Code"
RELAYED_VETO = relayed(prose="Relayed by Claude Code.\nInstead: keep the old workflow", own=True, veto=True)


@pytest.mark.parametrize("where", [7, 12], ids=["on the PR", "on the issue it closes"])
@pytest.mark.parametrize("prose", ["Instead: keep the old workflow", ""])
def test_1482_a_relayed_veto_naming_the_maintainer_blocks_the_merge(tmp_path: Path, where: int, prose: str) -> None:
    comments = (decided_by_app(), relayed(prose=f"Relayed by Claude Code.\n{prose}", own=True, veto=True))
    threads = {7: thread(*comments) if where == 7 else thread()}
    issues = {12: thread(*comments) if where == 12 else thread()}
    data = pr(body="Fixes #12", login="amy")
    proc = run_gate(
        tmp_path, None, {7: data}, "--bot-login", BOT, threads=threads, issues=issues, permissions={"romamo": "admin"}
    )
    assert (proc.returncode, proc.stdout) == (gate.BLOCKED, MAIN_BLOCKED + VETOED_LINE + "\n"), proc.stderr


def test_1482_a_relayed_veto_in_a_cut_off_thread_blocks_the_merge(tmp_path: Path) -> None:
    cut = thread(comment("an earlier note", at(11)), RELAYED_VETO, whole=False)
    proc = veto_gate(tmp_path, issues={12: cut}, permissions={"romamo": "admin"})
    line = CUT_OFF_LINE.format(n=12) + "\n" + UNREAD_CUT.format(n=12)
    assert (proc.returncode, proc.stdout) == (gate.BLOCKED, MAIN_BLOCKED + line + "\n"), proc.stderr


@pytest.mark.parametrize(
    ("comments", "permissions"),
    [
        pytest.param((decided_by_app(), RELAYED_VETO, HANDLED), {"romamo": "admin"}, id="handled"),
        pytest.param((decided_by_app(), RELAYED_VETO), {"romamo": "write"}, id="naming no maintainer"),
        pytest.param((decided_by_app(), RELAYED_VETO), {}, id="a permission it can't read"),
        pytest.param((RELAYED_VETO, decided_by_app(at(13))), {"romamo": "admin"}, id="before the decided marker"),
        pytest.param(
            (decided_by_app(), relayed(own=True, veto=True, refused="format")),
            {"romamo": "admin"},
            id="refused",
        ),
        pytest.param((decided_by_app(), relayed(option=1)), {"romamo": "admin"}, id="an option"),
        pytest.param((decided_by_app(), relayed(own=True)), {"romamo": "admin"}, id="own words, no veto"),
        pytest.param(
            (decided_by_app(), relay(RELAY_HEADER, "own: veto keep the old workflow")),
            {"romamo": "admin"},
            id="a legacy relay",
        ),
        pytest.param(
            (decided_by_app(), {**RELAYED_VETO, "author": {"login": "other-app", "__typename": "Bot"}}),
            {"romamo": "admin"},
            id="another bot",
        ),
    ],
)
def test_1482_a_relay_out_of_d_103_keeps_the_verdict(
    tmp_path: Path, comments: tuple[dict[str, Any], ...], permissions: dict[str, str]
) -> None:
    proc = veto_gate(tmp_path, issues={12: thread(*comments)}, permissions=permissions)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


def test_1482_a_listed_maintainer_needs_no_permission_read(tmp_path: Path) -> None:
    """with [agents.roles] maintainer listing the login, the relay counts without a permission read"""
    work = roles_checkout(tmp_path, '["romamo"]')
    data = pr(body="Fixes #12", login="amy")
    threads = {7: thread()}
    issues = {12: thread(decided_by_app(), RELAYED_VETO)}
    proc = run_gate(tmp_path, work, {7: data}, "--bot-login", BOT, threads=threads, issues=issues)
    assert proc.returncode == gate.BLOCKED, proc.stdout + proc.stderr
    assert VETOED_LINE in proc.stdout.splitlines()
    assert permission_reads(tmp_path) == []


def test_1309_a_vetoed_pr_reads_blocked_over_a_decision_or_red_ci(tmp_path: Path, directed: Path) -> None:
    """a vetoed PR waits on the veto's take-up first, even when a decision or red CI holds it too"""
    data = pr(files=("src/land.py",))
    data["statusCheckRollup"] = [{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}]
    proc = run_gate(tmp_path, directed, {7: data}, "--bot-login", BOT, threads={7: thread(decided_by_app(), VETO)})
    assert proc.returncode == gate.BLOCKED, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[0].startswith("#7 BLOCKED ")
    assert VETOED_LINE in proc.stdout.splitlines()


# #1944: a head that lacks its base branch's current tip doesn't land: two PRs green on stale bases
# merged minutes apart and turned main red together, so a PR merely behind is rebased first


COMPARE = f"repos/{{owner}}/{{repo}}/compare/{BASE_SHA}...{HEAD_SHA}"
BEHIND_LINE = f"  behind: the head lacks origin/main at {BASE_SHA[:7]}"


def compares(tmp_path: Path) -> list[list[str]]:
    return [c["args"] for c in gh_calls(tmp_path) if any("/compare/" in a for a in c["args"])]


@pytest.mark.parametrize("inside", [False, True])
def test_1944_a_head_lacking_the_bases_tip_reads_blocked(tmp_path: Path, inside: bool) -> None:
    work = checkout(tmp_path, {}) if inside else None
    data = pr(body="Fixes #7", login="amy")
    proc = run_gate(tmp_path, work, {7: data}, behind={f"{BASE_SHA}...{HEAD_SHA}": 2})
    assert (proc.returncode, proc.stdout) == (gate.BLOCKED, MAIN_BLOCKED + BEHIND_LINE + "\n"), proc.stderr


def test_1944_a_head_containing_the_bases_tip_stays_ready(tmp_path: Path) -> None:
    proc = run_gate(tmp_path, None, {7: pr(body="Fixes #7", login="amy")})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert compares(tmp_path) == [["api", COMPARE, "--jq", ".behind_by"]]


def test_1944_a_stacked_pr_is_read_against_the_branch_it_targets(tmp_path: Path) -> None:
    """a stacked PR's base is its dependency's branch: its tip, not main's, is the one the head must hold"""
    tip = "fea7012345678"
    data = {**pr(body="Fixes #7", login="amy"), "baseRefName": "feature"}
    proc = run_gate(tmp_path, None, {7: data}, base={"sha": tip}, behind={f"{tip}...{HEAD_SHA}": 1})
    assert proc.returncode == gate.BLOCKED, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[1:] == [f"  behind: the head lacks origin/feature at {tip[:7]}"]
    assert compares(tmp_path) == [
        ["api", f"repos/{{owner}}/{{repo}}/compare/{tip}...{HEAD_SHA}", "--jq", ".behind_by"],
        ["api", f"repos/{{owner}}/{{repo}}/compare/{HEAD_SHA}...{tip}", "--jq", GAINED],  # D-151
    ]


@pytest.mark.parametrize("answer", ["null", "-1", '"2"'])
def test_1944_an_unreadable_compare_stops_the_gate(tmp_path: Path, answer: str) -> None:
    """never READY on a compare it can't read: the gate stops, exit 2"""
    proc = run_gate(
        tmp_path, None, {7: pr(body="Fixes #7", login="amy")}, behind={f"{BASE_SHA}...{HEAD_SHA}": json.loads(answer)}
    )
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert proc.stdout == ""
    assert proc.stderr.startswith("pr_gate: GitHub's compare of main@ba5e012 with the head"), proc.stderr


def test_1944_a_pr_held_otherwise_keeps_its_verdict_and_reads_no_compare(tmp_path: Path) -> None:
    """behind only takes READY's place: a red PR reads FAILED, as before"""
    data = pr(body="Fixes #7", login="amy")
    data["statusCheckRollup"] = [{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}]
    proc = run_gate(tmp_path, None, {7: data}, behind={f"{BASE_SHA}...{HEAD_SHA}": 2})
    assert proc.returncode == gate.FAILED, proc.stdout + proc.stderr
    assert "behind:" not in proc.stdout and compares(tmp_path) == []


# #2342, D-151: a head behind only by commits that touch no code lands without a rebase and a new
# CI run; one code path among them keeps #1944's behind: line
GAINED_COMPARE = f"repos/{{owner}}/{{repo}}/compare/{HEAD_SHA}...{BASE_SHA}"


def test_2342_a_head_behind_only_by_a_docs_specs_commit_reads_ready(tmp_path: Path) -> None:
    gained = {
        f"{HEAD_SHA}...{BASE_SHA}": [
            ["docs/specs/120-a-spec.md", None, TO_APPROVED],
            ["CHANGELOG.md", None, None],
            ["docs/notes.txt", None, None],
            ["changelog.d/1-x.md", None, None],
        ]
    }
    data = pr(body="Fixes #7", login="amy")
    proc = run_gate(tmp_path, None, {7: data}, behind={f"{BASE_SHA}...{HEAD_SHA}": 2}, gained=gained)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert compares(tmp_path) == [["api", COMPARE, "--jq", ".behind_by"], ["api", GAINED_COMPARE, "--jq", GAINED]]


@pytest.mark.parametrize(
    "files",
    [
        pytest.param([["src/app.py", None, None]], id="code"),
        pytest.param([["docs/specs/120-a-spec.md", None, TO_APPROVED], ["src/app.py", None, None]], id="mixed"),
        pytest.param([["docs/app.md", "src/app.py", None]], id="renamed-out-of-code"),
        pytest.param([["skills/x/SKILL.md", None, None]], id="instructions"),
        pytest.param([[f"docs/n{i}.md", None, None] for i in range(300)], id="cut-at-300-files"),
        pytest.param([], id="no-files"),
        pytest.param(None, id="unreadable"),
        pytest.param([["docs/a.md"]], id="not-a-triple"),
        pytest.param([["docs/a.md", None]], id="no-patch-read"),
        # #2406: a .txt outside docs/, a test's markdown, and a spec the base set to built, as docs_only reads them
        pytest.param([["requirements.txt", None, None]], id="requirements-txt"),
        pytest.param([["tests/fixtures/x.md", None, None]], id="test-fixture-md"),
        pytest.param([["docs/specs/120-a-spec.md", None, TO_BUILT]], id="spec-set-built"),
        pytest.param([["docs/specs/120-a-spec.md", None, None]], id="spec-patch-unread"),
    ],
)
def test_2342_a_head_behind_by_code_or_an_unreadable_compare_reads_blocked(
    tmp_path: Path, files: list[Any] | None
) -> None:
    """a code path, an instruction file, or a compare the gate can't read whole keeps the behind: line"""
    gained = {f"{HEAD_SHA}...{BASE_SHA}": files}
    data = pr(body="Fixes #7", login="amy")
    proc = run_gate(tmp_path, None, {7: data}, behind={f"{BASE_SHA}...{HEAD_SHA}": 2}, gained=gained)
    assert (proc.returncode, proc.stdout) == (gate.BLOCKED, MAIN_BLOCKED + BEHIND_LINE + "\n"), proc.stderr


# #3166, D-218: a fork's approved pull request lands first: every other PR into its base that would
# read READY reads QUEUED, without the behind check, so nothing lands or updates its branch before it
FORK_SHA = "f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0"
MAIN_QUEUED = MAIN_READY.replace("READY", "QUEUED")


def fork_pr(**fields: Any) -> dict[str, Any]:
    """A fork's pull request with its run approved and green at FORK_SHA, holding the base's tip"""
    return {**pr(body="Fixes #9", login="techka"), "headRefOid": FORK_SHA, "closingIssuesReferences": [], **fields}


def listed(number: int, fork: bool = True, draft: bool = False) -> dict[str, Any]:
    return {"number": number, "isCrossRepository": fork, "isDraft": draft}


def fork_line(number: int, sha: str = FORK_SHA) -> str:
    held = "holds every other landing and branch update (D-218)"
    return f"  queued: fork #{number} lands first: its approved run at {sha[:7]} {held}\n"


def test_3166_a_forks_approved_pr_holds_every_other_ready_pr_and_its_branch_update(tmp_path: Path) -> None:
    """#7, even behind, reads QUEUED and asks no update: its own compare is never read"""
    prs = {7: pr(body="Fixes #7", login="amy"), 5: fork_pr()}
    proc = run_gate(
        tmp_path,
        None,
        {7: prs[7]},
        behind={f"{BASE_SHA}...{HEAD_SHA}": 2},
        open_prs=[listed(5), listed(7, fork=False)],
        others=prs,
    )
    assert (proc.returncode, proc.stdout) == (gate.QUEUED, MAIN_QUEUED + fork_line(5)), proc.stderr
    assert compares(tmp_path) == [
        ["api", f"repos/{{owner}}/{{repo}}/compare/{BASE_SHA}...{FORK_SHA}", "--jq", ".behind_by"]
    ]


def run_with_fork(tmp_path: Path, fork: dict[str, Any], **kw: Any) -> subprocess.CompletedProcess[str]:
    """#7 READY and current, with fork #5 open beside it: run_gate reads #5 from the same fake"""
    fakes = {7: pr(body="Fixes #7", login="amy"), 5: fork}
    return run_gate_with(tmp_path, fakes, open_prs=[listed(5), listed(7, fork=False)], **kw)


def run_gate_with(
    tmp_path: Path, fakes: dict[int, dict[str, Any]], work: Path | None = None, **kw: Any
) -> subprocess.CompletedProcess[str]:
    """The gate on #7 alone, with every PR in fakes answered by gh pr view; work, its checkout"""
    return run_gate(tmp_path, work, {7: fakes[7]}, others=fakes, **kw)


@pytest.mark.parametrize(
    ("fork", "behind"),
    [
        pytest.param(fork_pr(statusCheckRollup=[]), {}, id="no-checks"),
        pytest.param(
            fork_pr(statusCheckRollup=[{"name": "test", "status": "COMPLETED", "conclusion": "ACTION_REQUIRED"}]),
            {},
            id="awaiting-approval",
        ),
        pytest.param(
            fork_pr(statusCheckRollup=[{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}]),
            {},
            id="failed",
        ),
        pytest.param(fork_pr(isDraft=True), {}, id="draft"),
        pytest.param(fork_pr(mergeable="CONFLICTING"), {}, id="conflicting"),
        pytest.param(fork_pr(state="CLOSED"), {}, id="closed"),
        pytest.param(fork_pr(labels=[{"name": "Needs-Decision"}]), {}, id="waits-on-the-maintainer"),
        pytest.param(fork_pr(labels=[{"name": "Role:Maintainer"}]), {}, id="parked-for-a-hand-merge"),
        pytest.param(fork_pr(labels=[{"name": "human"}]), {}, id="parked-legacy-label"),
        pytest.param(fork_pr(), {f"{BASE_SHA}...{FORK_SHA}": 3}, id="behind"),
    ],
)
def test_3166_a_fork_not_approved_and_current_holds_nothing(
    tmp_path: Path, fork: dict[str, Any], behind: dict[str, Any]
) -> None:
    proc = run_with_fork(tmp_path, fork, behind=behind)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


def test_3166_a_pending_approved_run_holds_too(tmp_path: Path) -> None:
    """once approved, the run is queued or running: the fork holds the base while it finishes"""
    fork = fork_pr(statusCheckRollup=[{"name": "test", "status": "IN_PROGRESS", "conclusion": ""}])
    proc = run_with_fork(tmp_path, fork)
    assert (proc.returncode, proc.stdout) == (gate.QUEUED, MAIN_QUEUED + fork_line(5)), proc.stderr


def test_3166_a_refused_fork_holds_nothing(tmp_path: Path) -> None:
    """a fork the gate reads REFUSED alone can't land itself, so it holds no other PR (D-218): its
    own judgment, minus the fork-first step, is READY or PENDING on running checks only"""
    fork = fork_pr(title="Bump lib (Dependabot #22)")
    (tmp_path / "alone").mkdir()
    alone = run_gate(tmp_path / "alone", None, {5: fork})
    assert alone.returncode == gate.REFUSED, alone.stdout + alone.stderr
    proc = run_with_fork(tmp_path, fork)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


@pytest.mark.parametrize(
    ("fork", "work", "reviews", "verdict"),
    [
        # a protected path's ask with no needs-decision label yet
        pytest.param(
            {**fork_pr(), "files": [{"path": "src/land.py"}], "all_files": ["src/land.py"]},
            True,
            None,
            gate.NEEDS_DECISION,
            id="protected-path-ask",
        ),
        # an agent's code PR no review record covers
        pytest.param(
            fork_pr(body="Fixes #9\n\n<!-- shipmill:agent -->"), False, {5: []}, gate.UNREVIEWED, id="unreviewed"
        ),
    ],
)
def test_3166_a_fork_held_on_its_own_holds_nothing(
    tmp_path: Path, fork: dict[str, Any], work: bool, reviews: dict[int, list[dict[str, Any]]] | None, verdict: int
) -> None:
    """an ask, a hold or a review the fork itself waits on, which no label waits_on_a_person reads
    shows, keeps it from landing, so it holds no other PR (D-218)"""
    files = {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW}
    (tmp_path / "alone").mkdir()
    alone = run_gate(
        tmp_path / "alone", checkout(tmp_path / "alone", files) if work else None, {5: fork}, reviews=reviews
    )
    assert alone.returncode == verdict, alone.stdout + alone.stderr
    where = checkout(tmp_path, files) if work else None
    fakes = {7: pr(body="Fixes #7", login="amy"), 5: fork}
    proc = run_gate_with(tmp_path, fakes, open_prs=[listed(5), listed(7, fork=False)], reviews=reviews, work=where)
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


OPEN_PULL: dict[str, Any] = {"__typename": "PullRequest", "state": "OPEN", "closedAt": None}
MERGED_PULL: dict[str, Any] = {"__typename": "PullRequest", "state": "MERGED", "closedAt": at(12)}
CLOSED_ISSUE: dict[str, Any] = {
    "__typename": "Issue",
    "state": "CLOSED",
    "stateReason": "COMPLETED",
    "closedAt": at(12),
}


def waiting_on(item: str, *, turn: bool = False, when: str | None = None) -> dict[str, Any]:
    """The comment `shipmill wait 5 --on <item>` posts on fork #5, as the App"""
    body = thread_texts.waits_on(item, None if turn else "it lands first", turn=turn, repo="demo/app")
    return comment(body, when or at(11), "shipmill-demo", "NONE", True)


def fork_waits(tmp_path: Path, *comments: dict[str, Any], **kw: Any) -> subprocess.CompletedProcess[str]:
    """run_with_fork with these comments on fork #5, read by the App"""
    by = {"login": "techka", "__typename": "User"}
    fork = {**thread(body_read(), *comments, author=by), "number": 5, "body": "Fixes #9"}
    fakes = {7: pr(body="Fixes #7", login="amy"), 5: fork_pr()}
    threads = {5: fork, 7: thread(body_read())}
    opened = [listed(5), listed(7, fork=False)]
    return run_gate(
        tmp_path, None, {7: fakes[7]}, "--bot-login", BOT, others=fakes, threads=threads, open_prs=opened, **kw
    )


@pytest.mark.parametrize(
    ("comments", "states", "held"),
    [
        pytest.param([], {}, True, id="no-wait"),
        pytest.param([waiting_on("demo/app#7")], {"demo/app#7": OPEN_PULL}, False, id="on-the-pr-it-would-hold"),
        pytest.param([waiting_on("demo/app#8")], {"demo/app#8": OPEN_PULL}, False, id="on-another-pr"),
        pytest.param([waiting_on("demo/app#12")], {"demo/app#12": OPEN_ISSUE}, False, id="on-an-issue"),
        pytest.param([waiting_on("demo/lib#3")], {"demo/lib#3": OPEN_ISSUE}, False, id="on-another-repos-item"),
        pytest.param([waiting_on("demo/app#8")], {}, False, id="on-an-item-github-gives-no-state-for"),
        pytest.param([waiting_on("demo/app#8")], {"demo/app#8": MERGED_PULL}, True, id="on-a-merged-pr"),
        pytest.param([waiting_on("demo/app#12")], {"demo/app#12": CLOSED_ISSUE}, True, id="on-a-closed-issue"),
        pytest.param([waiting_on("demo/app#8", turn=True)], {"demo/app#8": OPEN_PULL}, True, id="a-turn-holds-nothing"),
        pytest.param(
            [waiting_on("demo/app#8"), waiting_on("demo/app#12", when=at(12))],
            {"demo/app#8": OPEN_PULL, "demo/app#12": CLOSED_ISSUE},
            True,
            id="the-newest-wait-counts",
        ),
    ],
)
def test_3385_a_fork_that_waits_on_an_open_item_holds_nothing(
    tmp_path: Path, comments: list[dict[str, Any]], states: dict[str, dict[str, Any]], held: bool
) -> None:
    """the watch parks such a fork as WAITS_ON, so nobody lands it: it can't hold its base meanwhile"""
    proc = fork_waits(tmp_path, *comments, states=states)
    found = (gate.QUEUED, MAIN_QUEUED + fork_line(5)) if held else (0, MAIN_READY)
    assert (proc.returncode, proc.stdout) == found, proc.stderr


def test_3385_an_outsiders_pasted_wait_leaves_the_fork_holding_its_base(tmp_path: Path) -> None:
    pasted = {**waiting_on("demo/app#8"), "author": {"login": "mallory", "__typename": "User"}}
    proc = fork_waits(tmp_path, pasted, states={"demo/app#8": OPEN_PULL})
    assert (proc.returncode, proc.stdout) == (gate.QUEUED, MAIN_QUEUED + fork_line(5)), proc.stderr


def test_3385_a_fork_whose_body_reads_as_depending_on_an_open_item_holds_nothing(tmp_path: Path) -> None:
    """S-160-23: the `depends=` of the reading bound to a person's body, as the watch reads it"""
    by = {"login": "techka", "__typename": "User"}
    fork = {**thread(body_read(depends=(ItemRef("demo/app", 8),)), author=by), "number": 5, "body": "Fixes #9"}
    fakes = {7: pr(body="Fixes #7", login="amy"), 5: fork_pr()}
    proc = run_gate(
        *(tmp_path, None, {7: fakes[7]}, "--bot-login", BOT),
        others=fakes,
        threads={5: fork, 7: thread(body_read())},
        open_prs=[listed(5), listed(7, fork=False)],
        states={"demo/app#8": OPEN_PULL},
    )
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


def test_3385_a_states_read_github_refuses_whole_stops_the_gate(tmp_path: Path) -> None:
    """an answer with no data says nothing about the item, so the gate stops rather than guess"""
    proc = fork_waits(tmp_path, waiting_on("demo/app#8"), states={"refused": {}})
    assert proc.returncode == 2 and proc.stdout == "", proc.stdout + proc.stderr
    assert "the states of what fork #5 waits on" in proc.stderr


def test_3385_a_later_fork_holds_the_base_while_the_first_waits(tmp_path: Path) -> None:
    by = {"login": "techka", "__typename": "User"}
    fakes = {7: pr(body="Fixes #7", login="amy"), 5: fork_pr(), 6: fork_pr(headRefOid="e" * 40)}
    threads = {n: {**thread(body_read(), author=by), "number": n, "body": "Fixes #9"} for n in (5, 6)}
    threads[5]["comments"]["nodes"].append(waiting_on("demo/app#6"))
    proc = run_gate(
        *(tmp_path, None, {7: fakes[7]}, "--bot-login", BOT),
        others=fakes,
        threads={**threads, 7: thread(body_read())},
        open_prs=[listed(5), listed(6), listed(7, fork=False)],
        states={"demo/app#6": OPEN_PULL},
    )
    assert (proc.returncode, proc.stdout) == (gate.QUEUED, MAIN_QUEUED + fork_line(6, "e" * 40)), proc.stderr


def test_3166_agent_names_only_the_prs_judged_so_a_persons_fork_still_holds(tmp_path: Path) -> None:
    """--agent makes every PR named an agent's (a handover), not the fork beside them: a person's
    fork, which needs no review record, still lands itself, so it holds #7 (D-219)"""
    fakes = {7: pr(body="Fixes #7", login="amy"), 5: fork_pr()}
    proc = run_gate(tmp_path, None, {7: fakes[7]}, "--agent", others=fakes, open_prs=[listed(5), listed(7, fork=False)])
    assert (proc.returncode, proc.stdout) == (gate.QUEUED, MAIN_QUEUED + fork_line(5)), proc.stderr


def test_3166_the_fork_that_holds_the_base_reads_on_as_before(tmp_path: Path) -> None:
    """the lowest-numbered approved fork lands first: #7, a fork itself, reads READY past a later one"""
    fakes = {7: {**pr(body="Fixes #7", login="techka"), "closingIssuesReferences": []}, 9: fork_pr()}
    proc = run_gate_with(tmp_path, fakes, open_prs=[listed(7), listed(9)])
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


def test_3166_a_later_fork_waits_for_the_lower_numbered_one(tmp_path: Path) -> None:
    fakes = {7: {**pr(body="Fixes #7", login="techka"), "closingIssuesReferences": []}}
    fakes |= {5: fork_pr(), 6: fork_pr(headRefOid="e" * 40)}
    proc = run_gate_with(tmp_path, fakes, open_prs=[listed(6), listed(7), listed(5)])
    assert (proc.returncode, proc.stdout) == (gate.QUEUED, MAIN_QUEUED + fork_line(5)), proc.stderr


@pytest.mark.parametrize("runs", [pytest.param([], id="no-run"), pytest.param(["action_required"], id="awaiting")])
def test_3166_green_checks_without_an_approved_run_hold_nothing(tmp_path: Path, runs: list[str]) -> None:
    """a check another app or a pull_request_target workflow writes is green before any approval"""
    fork = fork_pr(statusCheckRollup=[{"name": "downstream: app", "status": "COMPLETED", "conclusion": "SUCCESS"}])
    proc = run_with_fork(tmp_path, fork, head_runs={FORK_SHA: runs})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


ISSUE_URL = "https://github.com/demo/app/issues/12"


@pytest.mark.parametrize(("labels", "held"), [([{"name": "needs-decision"}], False), ([{"name": "bug"}], True)])
def test_3166_a_fork_closing_an_issue_that_waits_on_its_question_holds_nothing(
    tmp_path: Path, labels: list[dict[str, str]], held: bool
) -> None:
    """#1942: the gate holds that fork for the question, so it must not hold every other PR too"""
    fork = fork_pr(closingIssuesReferences=[{"number": 12, "url": ISSUE_URL}])
    proc = run_with_fork(tmp_path, fork, issue_labels={ISSUE_URL: labels})
    found = (gate.QUEUED, MAIN_QUEUED + fork_line(5)) if held else (0, MAIN_READY)
    assert (proc.returncode, proc.stdout) == found, proc.stderr


def test_3166_a_fork_into_another_base_holds_nothing(tmp_path: Path) -> None:
    """a stacked PR into feature reads READY while fork #5 holds main"""
    data = {**pr(body="Fixes #7", login="amy"), "baseRefName": "feature"}
    proc = run_gate(tmp_path, None, {7: data}, others={5: fork_pr()}, open_prs={"main": [listed(5)]})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY.replace("base=main", "base=feature")), proc.stderr


def test_3258_the_forks_runs_are_read_on_every_page(tmp_path: Path) -> None:
    """D-219: an action_required run past the first 100 still keeps the fork from holding the base,
    so the runs are read with --paginate, one {conclusion} a line"""
    proc = run_with_fork(tmp_path, fork_pr())
    assert proc.returncode == gate.QUEUED, proc.stdout + proc.stderr
    [read] = [c["args"] for c in gh_calls(tmp_path) if any("/actions/runs?head_sha=" in a for a in c["args"])]
    assert "--paginate" in read and read[read.index("--jq") + 1] == ".workflow_runs[] | {conclusion}", read


def test_3166_an_unreadable_run_list_stops_the_gate(tmp_path: Path) -> None:
    proc = run_with_fork(tmp_path, fork_pr(), head_runs={FORK_SHA: {"workflow_runs": []}})
    assert (proc.returncode, proc.stdout) == (2, ""), proc.stderr
    assert proc.stderr.startswith("pr_gate: the workflow runs of #5's head f0f0f0f"), proc.stderr


@pytest.mark.parametrize(("entry", "kept"), [(listed(5), []), (listed(5, draft=True), [("demo/app#7", "READY")])])
def test_3166_a_ready_verdict_beside_an_open_forks_pr_is_not_kept(
    tmp_path: Path, entry: dict[str, Any], kept: list[tuple[str, str]]
) -> None:
    """S-159-3, D-218: with a fork's PR open into the base, the open PRs are an input no key names;
    with none (a draft fork is never read), #7's READY is kept as before"""

    from . import test_s159_verdict_store as s159  # here, not at the top: it imports this module
    from .test_s158_item_cache import LOCAL, Clock
    from .test_s158_items_show import NOW

    store = Cache(tmp_path / "shipmill", NoReads(), Clock(NOW), listed_mounts=LOCAL)
    fake: dict[str, Any] = {
        "7": s159.person(),
        "5": fork_pr(statusCheckRollup=[]),  # #5 holds nothing: no checks
        "repo": s159.REPO,
        "issues": {},
        "base": {"sha": s159.BASE40, "statuses": [], "check_runs": [base_run("success")]},
        "threads": {"7": s159.keyed()},
        "permissions": {},
        "reviews": {"7": [APPROVED]},
        "open": [entry],
    }
    run = tmp_path / "run"
    (run / "fakes").mkdir(parents=True)
    env = {**os.environ, "PATH": os.pathsep.join([str(run / "fakes"), "/usr/bin", "/bin"])}
    env["GIT_CEILING_DIRECTORIES"] = str(tmp_path)
    out, err = io.StringIO(), io.StringIO()
    try:
        with environ(env):
            code = gate.main(
                ["7"], execute=in_process(fake, run / "gh-calls", env, run), cwd=str(run), out=out, err=err, store=store
            )
        db = sqlite3.connect(tmp_path / "shipmill" / NAME)
        rows = db.execute("SELECT pull, word FROM verdicts ORDER BY pull").fetchall()
        db.close()
    finally:
        store.close()
    assert code == 0, out.getvalue() + err.getvalue()
    assert rows == kept


@pytest.mark.parametrize(
    ("state", "fork", "code"),
    [
        pytest.param(CLOSED, fork_pr(labels=[{"name": "rollout:high"}]), gate.READY, id="closed"),
        pytest.param(SPACED, fork_pr(labels=[{"name": "rollout:high"}]), gate.READY, id="spaced"),
        pytest.param(
            CLOSED,
            fork_pr(
                labels=[{"name": "rollout:high"}],
                statusCheckRollup=[{"name": "test", "status": "IN_PROGRESS", "conclusion": ""}],
            ),
            gate.READY,
            id="closed, its checks running",
        ),
        pytest.param(CLOSED, fork_pr(labels=[]), gate.QUEUED, id="no held label"),
        pytest.param(OPEN, fork_pr(labels=[{"name": "rollout:high"}]), gate.QUEUED, id="open"),
    ],
)
def test_3260_a_fork_the_land_window_holds_holds_nobody(
    tmp_path: Path, windowed: Path, state: dict[str, Any], fork: dict[str, Any], code: int
) -> None:
    """#7, which the window lets land, waits for fork #5 only while the window lets #5 land too"""
    window_as(tmp_path, state)
    fakes = {7: {**pr(body="Fixes #7", login="amy"), "labels": [{"name": "revert"}]}, 5: fork}
    proc = run_gate_with(tmp_path, fakes, windowed, open_prs=[listed(5), listed(7, fork=False)])
    assert proc.returncode == code, proc.stdout + proc.stderr
    assert (fork_line(5) in proc.stdout) is (code == gate.QUEUED)


@pytest.mark.parametrize("order", [(7, 5), (5, 7)])
def test_3260_a_fork_named_on_the_command_line_too_is_judged_once(tmp_path: Path, order: tuple[int, int]) -> None:
    """its thread, its workflow runs, its reviews and its compare are each read once a pass"""
    fakes = {7: pr(body="Fixes #7", login="amy"), 5: fork_pr(body="Fixes #9\n\n<!-- shipmill:agent -->")}
    prs = {n: fakes[n] for n in order}
    own = {**APPROVED, "commit_id": FORK_SHA}
    proc = run_gate(tmp_path, None, prs, open_prs=[listed(5)], reviews={5: [own]})
    assert proc.returncode == gate.QUEUED, proc.stdout + proc.stderr
    assert fork_line(5) in proc.stdout and "#5 READY" in proc.stdout
    calls = [" ".join(c["args"]) for c in gh_calls(tmp_path)]
    for read in ("pullRequest(number: 5)", f"...{FORK_SHA}", "pulls/5/reviews", f"head_sha={FORK_SHA}"):
        assert sum(read in call for call in calls) == 1, read


def test_3260_a_fork_editing_an_approved_spec_names_the_fetch_that_has_its_head(tmp_path: Path) -> None:
    """a fork's head is on no branch of origin, so `git fetch origin` alone never brings it"""
    work = checkout(tmp_path, {SPEC: APPROVED_SPEC})
    fork = {**fork_pr(), "files": [{"path": SPEC}], "all_files": [SPEC]}
    fakes = {7: pr(body="Fixes #7", login="amy"), 5: fork}
    proc = run_gate_with(tmp_path, fakes, work, open_prs=[listed(5), listed(7, fork=False)])
    assert (proc.returncode, proc.stdout) == (2, ""), proc.stderr
    assert f"run `git -C {work} fetch origin refs/pull/5/head`" in proc.stderr


def test_3166_a_draft_fork_in_the_list_is_never_read(tmp_path: Path) -> None:
    proc = run_gate(tmp_path, None, {7: pr(body="Fixes #7", login="amy")}, open_prs=[listed(5, draft=True)])
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr
    assert not [c for c in gh_calls(tmp_path) if c["args"][:3] == ["pr", "view", "5"]]


def test_3166_a_held_otherwise_pr_reads_no_open_prs(tmp_path: Path) -> None:
    """the fork rule only takes READY's place: a red PR reads FAILED and lists nothing"""
    data = pr(body="Fixes #7", login="amy")
    data["statusCheckRollup"] = [{"name": "test", "status": "COMPLETED", "conclusion": "FAILURE"}]
    proc = run_gate(tmp_path, None, {7: data}, open_prs=[listed(5)])
    assert proc.returncode == gate.FAILED, proc.stdout + proc.stderr
    assert not [c for c in gh_calls(tmp_path) if c["args"][:2] == ["pr", "list"]]


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param([listed(n) for n in range(1, 1001)], id="at-the-cap"),
        pytest.param([{"number": 5}], id="no-fork-field"),
        pytest.param("5", id="not-a-list"),
        pytest.param("raw:<html>Bad gateway</html>", id="not-json"),
    ],
)
def test_3166_an_open_list_it_cant_read_whole_stops_the_gate(tmp_path: Path, answer: Any) -> None:
    proc = run_gate(tmp_path, None, {7: pr(body="Fixes #7", login="amy")}, open_prs=answer)
    assert (proc.returncode, proc.stdout) == (2, ""), proc.stderr
    assert proc.stderr.startswith("pr_gate: gh pr list --base main "), proc.stderr


def test_3166_the_open_list_is_read_once_a_pass_for_every_pr_into_the_base(tmp_path: Path) -> None:
    """two READY PRs and fork #5: one gh pr list and one read of #5, both PRs QUEUED"""
    fakes = {7: pr(body="Fixes #7", login="amy"), 8: pr(body="Fixes #8", login="amy"), 5: fork_pr()}
    proc = run_gate(tmp_path, None, {7: fakes[7], 8: fakes[8]}, others=fakes, open_prs=[listed(5)])
    assert proc.returncode == gate.QUEUED, proc.stdout + proc.stderr
    assert proc.stdout.count(fork_line(5)) == 2
    calls = [c["args"][:3] for c in gh_calls(tmp_path)]
    assert calls.count(["pr", "list", "--state"]) == 1 and calls.count(["pr", "view", "5"]) == 1


# #1942: an issue the PR closes or is part of, holding an unanswered needs-decision question, holds the PR
MAIN_HELD = MAIN_READY.replace("READY", "NEEDS_DECISION")
WAITS_LINE = "  needs-decision: #12 waits on its question\n"


def labelled(node: dict[str, Any], *names: str) -> dict[str, Any]:
    """An issue's thread with its labels, as the issue threads' GraphQL read asks them (#1942)"""
    return {**node, "labels": {"nodes": [{"name": name} for name in names]}}


@pytest.mark.parametrize("part", [False, True], ids=["Fixes #12", "a reading's part_of=#12"])
@pytest.mark.parametrize(
    ("author", "association"),
    [(APP_AUTHOR, "NONE"), ({"login": "eve", "__typename": "User"}, "NONE")],
    ids=["the App's PR", "an outsider's PR"],
)
def test_1942_an_unanswered_question_on_a_named_issue_holds_the_pr(
    tmp_path: Path, part: bool, author: dict[str, Any], association: str
) -> None:
    """#1751 merged `Fixes #1734` minutes after #1734 asked: the question waits on the maintainer,
    whoever opened the PR, and the issue's thread is the one the veto reads already. A part it
    builds is named by its body's reading (spec 160 E1), never a `Part of #N` line"""
    issue = labelled(thread(asked(at(9)), created=at(7)), "needs-decision")
    data = pr(body="Part of #12" if part else "Fixes #12", login="amy")
    read = (body_read(part_of="#12"),) if part else ()
    proc = run_gate(
        tmp_path,
        None,
        {7: data},
        "--bot-login",
        BOT,
        threads={7: thread(*read, author=author, association=association)},
        issues={12: issue},
    )
    assert (proc.returncode, proc.stdout) == (gate.NEEDS_DECISION, MAIN_HELD + WAITS_LINE), proc.stderr
    closing = [] if part else ["graphql"]  # the closing keyword's own read (D-76)
    # the PR's thread, then the threads of the issues it names
    assert [c for c in calls_of(tmp_path) if c in ("thread", "graphql")] == ["thread", "graphql", *closing]
    named = [a for c in gh_calls(tmp_path) for a in c["args"] if a.startswith("query=") and "i12: " in a]
    assert "... on Issue { createdAt comments(last: 100)" in named[0]
    assert "labels(first: 100) { nodes { name } }" in named[0]


@pytest.mark.parametrize(
    "comments",
    [
        pytest.param((asked(at(9)), comment("2", at(10))), id="answered, another option too"),
        pytest.param((asked(at(9)), relayed(at(10), option=1)), id="answered by a relay"),
        pytest.param((comment(QUESTION, at(9), login="eve", association="CONTRIBUTOR"),), id="an outsider's question"),
        pytest.param((), id="no question"),
    ],
)
def test_1942_an_answered_or_untrusted_question_holds_nothing(
    tmp_path: Path, comments: tuple[dict[str, Any], ...]
) -> None:
    issue = labelled(thread(*comments, created=at(7)), "needs-decision")
    proc = veto_gate(tmp_path, issues={12: issue}, permissions={"romamo": "admin"})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


def test_1942_the_label_off_holds_nothing(tmp_path: Path) -> None:
    issue = labelled(thread(asked(at(9)), created=at(7)), "bug")
    proc = veto_gate(tmp_path, issues={12: issue})
    assert (proc.returncode, proc.stdout) == (0, MAIN_READY), proc.stderr


def test_1942_an_outsiders_reply_answers_nothing(tmp_path: Path) -> None:
    issue = labelled(
        thread(asked(at(9)), comment("1", at(10), login="eve", association="NONE"), created=at(7)), "needs-decision"
    )
    proc = veto_gate(tmp_path, issues={12: issue})
    assert (proc.returncode, proc.stdout) == (gate.NEEDS_DECISION, MAIN_HELD + WAITS_LINE), proc.stderr


def test_1942_an_answer_on_the_pr_lifts_its_own_asks_but_not_the_issues_question(
    tmp_path: Path, directed: Path
) -> None:
    """the PR's answered question covers its protected file; the issue's own question still waits"""
    issue = labelled(thread(asked(at(9)), created=at(7)), "needs-decision")
    data = headed(files=("src/land.py",), body=ISSUE_BODIES[1])
    proc = protected(tmp_path, directed, data, thread(asked(), comment("1", at(12))), issues={12: issue})
    assert (proc.returncode, proc.stdout) == (gate.NEEDS_DECISION, MAIN_HELD + WAITS_LINE), proc.stderr


def test_1942_a_cut_off_thread_with_no_question_in_reach_holds_the_pr(tmp_path: Path) -> None:
    """the labelled issue's question may be older than its newest 100 comments: it fails closed"""
    issue = labelled(thread(comment("a note", at(9)), created=at(7), whole=False), "needs-decision")
    proc = veto_gate(tmp_path, issues={12: issue})
    found = MAIN_BLOCKED + WAITS_LINE + UNREAD_CUT.format(n=12) + "\n"  # S-160-13: and its unread comments
    assert (proc.returncode, proc.stdout) == (gate.BLOCKED, found), proc.stderr


# Spec 151: GitHub compares a label's name case-blind and keeps the spelling a person typed


@pytest.mark.parametrize("spelling", ["needs-decision", "Needs-Decision", "NEEDS-DECISION"])
def test_s151_12_an_open_question_on_an_issue_labelled_in_any_case_holds_the_pr(tmp_path: Path, spelling: str) -> None:
    issue = labelled(thread(asked(at(9)), created=at(7)), spelling)
    proc = veto_gate(tmp_path, issues={12: issue})
    assert (proc.returncode, proc.stdout) == (gate.NEEDS_DECISION, MAIN_HELD + WAITS_LINE), proc.stderr


@pytest.mark.parametrize("label", ["Role:Maintainer", "ROLE:MAINTAINER", "Human"])
def test_s151_12_park_adds_no_role_maintainer_to_a_pr_labelled_in_another_case(
    tmp_path: Path, agents: Path, label: str
) -> None:
    record = park_as(tmp_path, {7: [DIRECTION_ZONE]}, ["romamo"])
    proc = run_gate(tmp_path, agents, {7: parked_pr((label,), ("someone",))}, "--bot-login", BOT, "--park")
    assert proc.returncode == 7, proc.stdout + proc.stderr
    assert uvx_calls(record)[-1][3:] == ["gh", "pr", "edit", "7", "--add-assignee", "romamo"]
