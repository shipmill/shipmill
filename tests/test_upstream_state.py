"""Spec 038, #588: the coordinator's view of every open upstream report across the product's
repos (upstream_state.py), and its rows in the watch, over a scripted forge, without gh or
the network"""

import datetime as dt
import functools
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.commands import Words, state_upstream
from shipmill.config import Refused, product_repos
from shipmill.domain import ShipmillError
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.items.upstream_reports import ACTION, ReportRow, ReportState
from shipmill.forge import upstream_reads
from shipmill.forge.upstream_reads import product_readers
from shipmill.model import ItemRef

from . import questions, threads, watch_out
from .conftest import at_origin_head, inited_checkout
from .moved_commands import Ran, Run, help_of, moved, refusal
from .tick_parts import decide
from .watch_lines import parse_findings

ROOT = Path(__file__).resolve().parents[1]
WATCH = ROOT / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"
WORDS = ("state", "upstream")
HOME = "acme/product"
API = "acme/api"
SDK = "other-org/sdk"
BOT = "shipmill-app[bot]"
OPENED = "2026-10-01T10:00:00Z"  # when each report was opened
QUESTION = questions.question("which repo owns the index?", ("This repo owns it", "Another repo owns it"), to="amy")
NAMED = 'name = "product"\nmode = "off"\n'  # what every config needs
AGENTS = '[agents]\nprompt = "watch {repo}"\napp_id = 7\n'
CONFIG = f'{NAMED}{AGENTS}\n[product]\nrepos = ["{API}", "{SDK}"]\n'
NOW = dt.datetime(2026, 10, 24, 12, 0, tzinfo=dt.UTC)


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


def said(
    body: str, who: str = "amy", association: str = "OWNER", bot: bool = False, at: str = "2026-10-01T10:00:00Z"
) -> dict[str, Any]:
    author = {"__typename": "Bot" if bot else "User", "login": who.removesuffix("[bot]") if bot else who}
    return {"body": body, "createdAt": at, "author": author, "authorAssociation": association}


CLOSED_AT = "2026-10-20T10:00:00Z"  # when a scripted child closed, unless it says otherwise


def read_by(by: str = BOT, repo: str = HOME, depends: tuple[str, ...] = (), **keys: Any) -> dict[str, Any]:
    """The readings comment by by (the App, else the maintainer's own account) that reads the
    report's body (spec 160) with keys, and depends (each `owner/name#N`, or `#N` of repo): a
    person's `Depends on` line alone counts for nothing"""
    bot = by.endswith("[bot]")
    if depends:
        keys["depends"] = tuple(ItemRef.parse(d, home=repo) for d in depends)
    return {
        "author": {"__typename": "Bot" if bot else "User", "login": by.removesuffix("[bot]")},
        "authorAssociation": "NONE" if bot else "OWNER",
        "body": threads.reading(None, OPENED, repo=repo, **keys),
        "createdAt": OPENED,
        "databaseId": 9001,
    }


class Forge:
    """A scripted GitHub behind each repo's runner: its issues, and every call, recorded as
    (the repo whose runner made it, the query's kind, its variables)"""

    def __init__(self) -> None:
        self.issues: dict[tuple[str, str, int], dict[str, Any]] = {}
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.broken: str | None = None  # a repo whose runner answers every query with an error
        self.missing = "NOT_FOUND"  # the error of a child that isn't there

    def add(
        self,
        ref: str,
        *comments: dict[str, Any],
        labels: tuple[str, ...] = ("upstream",),
        body: str = "",
        author: str = "amy",
        association: str = "OWNER",
        bot: bool = False,
        subs: tuple[str, ...] = (),
        blocked: tuple[str, ...] = (),
        state: str = "OPEN",
        reason: str | None = None,
        kind: str = "Issue",
        older: tuple[list[dict[str, Any]], ...] = (),
        closed_at: str | None = CLOSED_AT,
    ) -> None:
        """older: pages of comments before ``comments``, oldest first, read by paging back;
        blocked: the issues GitHub records it blocked by (blockedBy, #3718);
        closed_at: when it closed, given only once it isn't open"""
        repo, _, number = ref.partition("#")
        owner, _, name = repo.partition("/")
        # each person's typed comment read by the App as a session reads it (spec 160 section 3)
        node = threads.read_typed({"number": int(number), "comments": {"nodes": list(comments)}}, BOT, repo=repo)
        comments = tuple(node["comments"]["nodes"])
        self.issues[(owner.lower(), name.lower(), int(number))] = {
            "repo": repo,
            "number": int(number),
            "author": {
                "__typename": "Bot" if bot else "User",
                "login": author.removesuffix("[bot]") if bot else author,
            },
            "authorAssociation": association,
            "labels": labels,
            "body": body,
            "comments": list(comments),
            "subs": subs,
            "blocked": blocked,
            "more_blocked": False,
            "state": state,
            "stateReason": reason,
            "kind": kind,
            "older": list(older),
            "closedAt": None if state == "OPEN" else closed_at,
        }

    def get(self, owner: str, name: str, number: int) -> dict[str, Any]:
        return self.issues[(owner.lower(), name.lower(), number)]

    def node(self, ref: str) -> dict[str, Any]:
        repo, _, number = ref.partition("#")
        owner, _, name = repo.partition("/")
        item = self.get(owner, name, int(number))
        return {
            "number": item["number"],
            "state": item["state"],
            "stateReason": item["stateReason"],
            "closedAt": item["closedAt"],
            "repository": {"nameWithOwner": item["repo"]},
        }

    def readers(self, repo: str) -> Any:
        def run(query: str, variables: dict[str, Any]) -> dict[str, Any]:
            return self.answer(repo, query, variables)

        return run

    def answer(self, reader: str, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        kinds = {
            upstream_reads.REPORTS: "reports",
            upstream_reads.REPORT: "report",
            upstream_reads.COMMENTS: "comments",
        }
        kind = kinds.get(query, "children")
        self.calls.append((reader, kind, dict(variables)))
        if self.broken is not None and reader.lower() == self.broken.lower():
            return {"errors": [{"type": "FORBIDDEN", "message": "Resource not accessible by integration"}]}
        if kind == "children":
            data: dict[str, Any] = {}
            errors = []
            for key in variables:
                if key.startswith("o"):
                    i = key[1:]
                    wanted = (variables[f"o{i}"].lower(), variables[f"n{i}"].lower(), variables[f"k{i}"])
                    if wanted not in self.issues:
                        data[f"c{i}"] = {"issueOrPullRequest": None}
                        path = [f"c{i}", "issueOrPullRequest"]
                        why = f"Could not resolve to an issue {wanted[2]}"
                        errors.append({"type": self.missing, "path": path, "message": why})
                        continue
                    item = self.issues[wanted]
                    node = {"__typename": item["kind"], "state": item["state"], "closedAt": item["closedAt"]}
                    if item["kind"] == "Issue":
                        node["stateReason"] = item["stateReason"]
                    data[f"c{i}"] = {"issueOrPullRequest": node}
            return {"data": data, **({"errors": errors} if errors else {})}
        owner, name = variables["owner"], variables["name"]
        if kind == "reports":
            nodes = [
                {"number": i["number"], "author": i["author"], "authorAssociation": i["authorAssociation"]}
                for (o, n, _), i in sorted(self.issues.items())
                if (o, n) == (owner.lower(), name.lower()) and "upstream" in i["labels"] and i["state"] == "OPEN"
            ]
            page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}
            return {"data": {"repository": {"issues": page}}}
        item = self.get(owner, name, variables["number"])
        older = item["older"]
        if kind == "comments":  # page back: cursor pK is the K-th page before the newest
            k = int(variables["cursor"].removeprefix("p"))
            more = k + 1 < len(older)
            page = {
                "pageInfo": {"hasPreviousPage": more, "startCursor": f"p{k + 1}" if more else None},
                "nodes": older[-(k + 1)],
            }
            return {"data": {"repository": {"issue": {"comments": page}}}}
        issue = {
            "number": item["number"],
            "body": item["body"],
            "createdAt": OPENED,
            "lastEditedAt": None,
            "author": item["author"],
            "authorAssociation": item["authorAssociation"],
            "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": n} for n in item["labels"]]},
            "comments": {
                "pageInfo": {"hasPreviousPage": bool(older), "startCursor": "p0" if older else None},
                "nodes": item["comments"],
            },
            "subIssues": {"pageInfo": {"hasNextPage": False}, "nodes": [self.node(s) for s in item["subs"]]},
        }
        if "blockedBy(" in query:  # GitHub answers only the fields the query asks for
            issue["blockedBy"] = {
                "pageInfo": {"hasNextPage": item["more_blocked"]},
                "nodes": [self.node(b) for b in item["blocked"]],
            }
        return {"data": {"repository": {"issue": issue}}}

    def read(self, ref: str) -> list[tuple[str, str]]:
        """The (reader, kind) of each call that read ref's own fields or named it as a child"""
        repo, _, number = ref.partition("#")
        owner, _, name = repo.partition("/")
        found = []
        for reader, kind, variables in self.calls:
            if kind in ("report", "comments") and (variables["owner"], variables["name"], variables["number"]) == (
                owner,
                name,
                int(number),
            ):
                found.append((reader, kind))
            if kind == "children":
                for key, value in variables.items():
                    i = key[1:]
                    if key.startswith("o") and (value, variables[f"n{i}"], variables[f"k{i}"]) == (
                        owner,
                        name,
                        int(number),
                    ):
                        found.append((reader, kind))
        return found


def checkout(tmp_path: Path, config: str = CONFIG) -> Path:
    inited_checkout(tmp_path)
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    at_origin_head(tmp_path)
    return tmp_path


def ran_state(forge: Forge, folder: Path, *args: str) -> Ran:
    """`shipmill state upstream` run as the CLI runs it, in the checkout, over the scripted forge"""
    command: dict[Words, Run] = {WORDS: functools.partial(state_upstream.run, readers=forge.readers)}
    return moved(command, ["--repo", str(folder), *WORDS, HOME, *args])


def run_state(forge: Forge, folder: Path, *args: str) -> tuple[int, list[dict[str, str]]]:
    """Its exit code and its rows"""
    done = ran_state(forge, folder, *args)
    answer = json.loads(done.out)
    assert (answer["ok"], answer["home"], answer["action"]) == (True, HOME, done.code == 1)
    return done.code, answer["rows"]


def refused(forge: Forge, folder: Path, *args: str) -> str:
    """The message of the refusal it exits 2 with, which is all it prints: never a partial report"""
    done = ran_state(forge, folder, *args)
    answer = json.loads(done.out)
    (refusal,) = answer["refusals"]
    assert (done.code, answer["ok"], "rows" in answer) == (2, False, False)
    return str(refusal["message"])


def states(rows: list[dict[str, str]]) -> dict[str, tuple[str, str]]:
    return {r["ref"]: (r["state"], r["note"]) for r in rows}


# -- S-038-18 ------------------------------------------------------------------------------


def product_forge() -> Forge:
    forge = Forge()
    forge.add(f"{HOME}#1")  # no children, no question
    forge.add(f"{HOME}#2", said(QUESTION, BOT, "NONE", bot=True), labels=("upstream", "needs-decision"))
    forge.add(
        f"{API}#3",
        said(QUESTION, BOT, "NONE", bot=True),
        said("acme/api owns it"),
        labels=("upstream", "needs-decision"),
        author=BOT,
        association="NONE",
        bot=True,
    )
    forge.add(f"{API}#4", subs=(f"{API}#40", f"{SDK}#41"))
    forge.add(f"{API}#40", labels=(), state="CLOSED", reason="COMPLETED")
    forge.add(f"{SDK}#41", labels=())
    forge.add(f"{SDK}#5", read_by(repo=SDK, depends=(f"{API}#51",)), subs=(f"{SDK}#50",), body=f"Depends on {API}#51\n")
    forge.add(f"{SDK}#50", labels=(), state="CLOSED", reason="COMPLETED")
    forge.add(f"{API}#51", labels=(), state="CLOSED", reason="COMPLETED")
    forge.add(f"{SDK}#6", subs=(f"{SDK}#60", f"{SDK}#61"))
    forge.add(f"{SDK}#60", labels=(), state="CLOSED", reason="COMPLETED")
    forge.add(f"{SDK}#61", labels=(), state="CLOSED", reason="NOT_PLANNED")
    return forge


def test_s038_18_one_line_per_open_report_of_the_home_and_every_listed_repo(tmp_path: Path) -> None:
    forge = product_forge()
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert code == 1
    assert [r["ref"] for r in rows] == [f"{HOME}#1", f"{HOME}#2", f"{API}#3", f"{API}#4", f"{SDK}#5", f"{SDK}#6"]
    assert states(rows) == {
        f"{HOME}#1": ("ROUTE_DUE", "no children"),
        f"{HOME}#2": ("ASKED", "waits on a reply"),
        f"{API}#3": ("ANSWERED", "answered by @amy"),
        f"{API}#4": ("ROUTED", f"children 1/2 closed {API}#40:closed {SDK}#41:open"),
        f"{SDK}#5": ("CLOSE_DUE", f"completed, children 2/2 closed {API}#51:closed {SDK}#50:closed"),
        f"{SDK}#6": ("CLOSE_DUE", f"not_planned, children 2/2 closed {SDK}#60:closed {SDK}#61:not_planned"),
    }
    # each repo is read through its own runner: the home repo's, and each listed repo's
    assert {
        (reader, variables["owner"] + "/" + variables["name"])
        for reader, kind, variables in forge.calls
        if kind == "reports"
    } == {
        (HOME, HOME),
        (API, API),
        (SDK, SDK),
    }


def test_s038_18_the_text_lines_and_exit_0_when_nothing_is_due(tmp_path: Path) -> None:
    forge = Forge()
    forge.add(f"{HOME}#2", said(QUESTION, "amy"), labels=("upstream", "needs-decision"))
    forge.add(f"{API}#4", subs=(f"{API}#40",))
    forge.add(f"{API}#40", labels=())
    forge.add(f"{API}#9", labels=("bug",))  # no upstream label: not a report
    forge.add(f"{SDK}#7", state="CLOSED", reason="COMPLETED")  # a closed report: not read
    done = ran_state(forge, checkout(tmp_path), "--text")
    assert done.code == 0
    assert done.out.splitlines() == [
        f"home: {HOME}",
        f"ref: {HOME}#2  state: ASKED  note: waits on a reply",
        f"ref: {API}#4  state: ROUTED  note: children 0/1 closed {API}#40:open",
    ]


def test_s038_18_comments_are_paged_back_to_the_question(tmp_path: Path) -> None:
    forge = Forge()
    pages = ([said(QUESTION, BOT, "NONE", bot=True)], [said("+1", "eve", "NONE")])
    forge.add(f"{HOME}#2", said("acme/api owns it"), labels=("upstream", "needs-decision"), older=pages)
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert (code, states(rows)) == (1, {f"{HOME}#2": ("ANSWERED", "answered by @amy")})
    assert [kind for _, kind, _ in forge.calls].count("comments") == 2


@pytest.mark.parametrize(("by", "state"), [("amy", "ANSWERED"), ("bob", "ASKED")])
def test_3536_a_relayed_answer_counts_by_the_default_branchs_maintainer(tmp_path: Path, by: str, state: str) -> None:
    """The branch's working tree names bob the maintainer, and the default branch amy"""
    forge = Forge()
    relay = said(questions.relay(1, by=by, asked_body=QUESTION), BOT, "NONE", bot=True)
    forge.add(f"{HOME}#2", said(QUESTION, BOT, "NONE", bot=True), relay, labels=("upstream", "needs-decision"))

    def naming(login: str) -> str:
        return f'{CONFIG}\n[agents.roles]\nmaintainer = ["{login}"]\n'

    root = checkout(tmp_path, naming("amy"))
    (root / ".github" / "shipmill.toml").write_text(naming("bob"), encoding="utf-8")
    _, rows = run_state(forge, root, "--bot-login", BOT)
    assert states(rows)[f"{HOME}#2"][0] == state


def test_s038_18_a_labelled_report_with_no_question_waits_too(tmp_path: Path) -> None:
    forge = Forge()
    forge.add(f"{HOME}#2", labels=("upstream", "needs-decision"), subs=(f"{API}#40",))
    forge.add(f"{API}#40", labels=(), state="CLOSED", reason="COMPLETED")
    code, rows = run_state(forge, checkout(tmp_path))
    assert (code, states(rows)) == (0, {f"{HOME}#2": ("ASKED", "labelled, no question")})


def test_s038_18_a_pull_request_closed_unmerged_closes_the_report_as_not_planned(tmp_path: Path) -> None:
    forge = Forge()
    forge.add(f"{HOME}#1", read_by(depends=(f"{API}#8", f"{API}#9")), body=f"Depends on {API}#8\nDepends on {API}#9\n")
    forge.add(f"{API}#8", labels=(), state="MERGED", kind="PullRequest")
    forge.add(f"{API}#9", labels=(), state="CLOSED", kind="PullRequest")
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert (code, states(rows)) == (
        1,
        {f"{HOME}#1": ("CLOSE_DUE", f"not_planned, children 2/2 closed {API}#8:merged {API}#9:closed_unmerged")},
    )


@pytest.mark.parametrize("broken", [HOME, API, SDK])
def test_s038_18_a_gh_failure_exits_2_with_no_partial_report(tmp_path: Path, broken: str) -> None:
    forge = product_forge()
    forge.broken = broken
    assert "Resource not accessible by integration" in refused(forge, checkout(tmp_path))


def test_s038_18_a_child_that_cant_be_read_exits_2(tmp_path: Path) -> None:
    forge = Forge()
    forge.add(f"{HOME}#1")
    forge.add(f"{HOME}#2", read_by(depends=(f"{SDK}#99",)), body=f"Depends on {SDK}#99\n")  # no such issue
    assert "Could not resolve to an issue 99" in refused(forge, checkout(tmp_path), "--bot-login", BOT)


STRANGER = "stranger/lib"  # a repo outside the product, whose issues a person set as blocking by hand


def test_3718_a_report_blocked_by_an_open_issue_outside_the_product_reads_routed(tmp_path: Path) -> None:
    forge = Forge()
    forge.add(f"{HOME}#1", blocked=(f"{STRANGER}#7",))
    forge.add(f"{STRANGER}#7", labels=())
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert (code, states(rows)) == (0, {f"{HOME}#1": ("ROUTED", f"children 0/1 closed {STRANGER}#7:open")})
    assert forge.read(f"{STRANGER}#7") == []  # its state came with the report's own read


@pytest.mark.parametrize("reason", ["COMPLETED", "NOT_PLANNED"])
def test_3718_a_report_whose_blocked_by_issues_all_closed_reads_as_with_closed_sub_issues(
    tmp_path: Path, reason: str
) -> None:
    closed = (f"{STRANGER}#7", f"{API}#8")

    def rows_of(native: bool, folder: Path) -> dict[str, tuple[str, str]]:
        forge = Forge()
        forge.add(f"{HOME}#1", blocked=closed if native else (), subs=() if native else closed)
        forge.add(f"{STRANGER}#7", labels=(), state="CLOSED", reason="COMPLETED")
        forge.add(f"{API}#8", labels=(), state="CLOSED", reason=reason)
        folder.mkdir()
        return states(run_state(forge, checkout(folder), "--bot-login", BOT)[1])

    closing, state = ("completed", "closed") if reason == "COMPLETED" else ("not_planned", "not_planned")
    expected = {f"{HOME}#1": ("CLOSE_DUE", f"{closing}, children 2/2 closed {API}#8:{state} {STRANGER}#7:closed")}
    assert rows_of(True, tmp_path / "blocked") == rows_of(False, tmp_path / "subs") == expected


def test_3718_a_report_with_more_than_a_page_of_blocked_by_exits_2(tmp_path: Path) -> None:
    forge = Forge()
    forge.add(f"{HOME}#1", blocked=(f"{STRANGER}#7",))
    forge.add(f"{STRANGER}#7", labels=())
    forge.get("acme", "product", 1)["more_blocked"] = True
    message = refused(forge, checkout(tmp_path), "--bot-login", BOT)
    assert f"{HOME}#1 has more than 100 blockedBy, which this read does not page" in message


@pytest.mark.parametrize("missing", ["NOT_FOUND", "FORBIDDEN"])
def test_3758_an_unreadable_child_outside_the_product_is_its_own_reports_alone(tmp_path: Path, missing: str) -> None:
    """Deleted, or made private: the other reports, one that shares the query among them, read as before"""
    forge = Forge()
    forge.missing = missing
    forge.add(f"{HOME}#1")
    forge.add(f"{HOME}#2", read_by(depends=(f"{STRANGER}#99", f"{API}#8")))
    forge.add(f"{HOME}#3", read_by(depends=(f"{STRANGER}#7",)))
    forge.add(f"{API}#8", labels=(), state="CLOSED", reason="COMPLETED")
    forge.add(f"{STRANGER}#7", labels=())
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    progress = f"children 1/2 closed {API}#8:closed {STRANGER}#99:unreadable"
    assert (code, states(rows)) == (
        1,
        {
            f"{HOME}#1": ("ROUTE_DUE", "no children"),
            f"{HOME}#2": (
                "CHILD_UNREADABLE",
                f"{STRANGER}#99 can't be read: Could not resolve to an issue 99, {progress}",
            ),
            f"{HOME}#3": ("ROUTED", f"children 0/1 closed {STRANGER}#7:open"),
        },
    )


def test_3758_a_report_with_an_unreadable_child_alone_needs_no_agent(tmp_path: Path) -> None:
    forge = Forge()
    forge.add(f"{HOME}#2", read_by(depends=(f"{STRANGER}#99",)))
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert (code, [row["state"] for row in rows]) == (0, ["CHILD_UNREADABLE"])


@pytest.mark.parametrize("missing", ["RATE_LIMITED", "INTERNAL"])
def test_3758_another_error_on_an_outside_child_still_exits_2(tmp_path: Path, missing: str) -> None:
    forge = Forge()
    forge.missing = missing
    forge.add(f"{HOME}#1")
    forge.add(f"{HOME}#2", read_by(depends=(f"{STRANGER}#99",)))
    assert "Could not resolve to an issue 99" in refused(forge, checkout(tmp_path), "--bot-login", BOT)


@pytest.mark.parametrize(
    ("config", "said"),
    [
        (AGENTS, "has no [product] repos"),
        ('[product]\nhome = "acme/product"\n', "has no [product] repos"),
        (f'{AGENTS}[product]\nrepos = ["{API}", "{HOME}"]\n', "lists the home repo"),
        ('[product]\nrepos = ["acme"]\n', "each repo is owner/name"),
        ("[product]\nrepos = []\n", "must list at least one repo"),
        (f'[product]\nhome = "{HOME}"\nrepos = ["{API}"]\n', "can't both be set"),
        (f'[product]\nrepos = ["{API}", "ACME/api"]\n', "twice"),
    ],
)
def test_s038_18_a_config_it_refuses_exits_2_before_any_read(tmp_path: Path, config: str, said: str) -> None:
    forge = product_forge()
    assert said in refused(forge, checkout(tmp_path, NAMED + config))
    assert forge.calls == []


def test_s038_18_the_listed_repos_are_read_with_the_product_token(tmp_path: Path) -> None:
    """The home repo through the session's gh, each listed repo through `shipmill gh --product`
    as the plugin's pinned release, run in the checkout"""
    top = checkout(tmp_path)
    ran: list[list[str]] = []

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"data": {}}), "")

    readers = product_readers(HOME, functools.partial(state_upstream.product_gh, top), execute)
    for repo in (HOME, API):
        readers(repo)("query { x }", {"owner": "o"})
    version = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
    assert ran[0][:3] == ["gh", "api", "graphql"]
    assert ran[1][:8] == ["uvx", f"shipmill=={version}", "--repo", str(top), "gh", "--product", API, "api"]
    assert ran[1][8] == "graphql"


# -- S-038-19 ------------------------------------------------------------------------------


@pytest.mark.parametrize("association", ["NONE", "CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", "FIRST_TIMER"])
def test_s038_19_an_untrusted_report_reads_untrusted_and_nothing_of_it_is_read(
    tmp_path: Path, association: str
) -> None:
    forge = Forge()
    # it would read CLOSE_DUE, ANSWERED, or ROUTE_DUE if its fields were read
    forge.add(
        f"{API}#3",
        said(QUESTION, BOT, "NONE", bot=True),
        said("acme/api owns it"),
        labels=("upstream", "needs-decision"),
        body=f"Depends on {SDK}#30\nStands in for {SDK}#31\n",
        author="eve",
        association=association,
        subs=(f"{SDK}#30",),
    )
    forge.add(f"{SDK}#30", labels=(), state="CLOSED", reason="COMPLETED")
    forge.add(f"{HOME}#1", author="eve", association=association)
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert code == 0
    assert states(rows) == {
        f"{HOME}#1": ("UNTRUSTED", f"opened by @eve ({association.lower()})"),
        f"{API}#3": ("UNTRUSTED", f"opened by @eve ({association.lower()})"),
    }
    # only the reports' list was read: no body, label, comment, or child of either
    assert {kind for _, kind, _ in forge.calls} == {"reports"}
    assert forge.read(f"{API}#3") == [] and forge.read(f"{SDK}#30") == [] and forge.read(f"{HOME}#1") == []


def test_s038_19_the_bot_login_and_trusted_authors_are_read(tmp_path: Path) -> None:
    forge = Forge()
    forge.add(f"{HOME}#1", author=BOT, association="NONE", bot=True)
    forge.add(f"{API}#2", author="max", association="MEMBER")
    forge.add(f"{SDK}#3", author="cat", association="COLLABORATOR")
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert code == 1
    assert {r["state"] for r in rows} == {"ROUTE_DUE"}
    # without --bot-login the bot's own report is no one's it trusts
    code, rows = run_state(forge, checkout(tmp_path / "again"))
    assert states(rows)[f"{HOME}#1"] == ("UNTRUSTED", "opened by @shipmill-app[bot] (none)")


def test_s038_19_an_outsiders_comment_never_answers_and_their_marker_never_asks(tmp_path: Path) -> None:
    forge = Forge()
    labels = ("upstream", "needs-decision")
    forge.add(f"{HOME}#1", said(QUESTION, BOT, "NONE", bot=True), said("acme/api!", "eve", "NONE"), labels=labels)
    forge.add(
        f"{HOME}#2",
        said(QUESTION, BOT, "NONE", bot=True),
        said("acme/api"),
        said(QUESTION, "eve", "NONE"),
        labels=labels,
    )
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert states(rows) == {
        f"{HOME}#1": ("ASKED", "waits on a reply"),
        f"{HOME}#2": ("ANSWERED", "answered by @amy"),
    }
    assert code == 1


# -- S-038-20 ------------------------------------------------------------------------------


def test_s038_20_children_are_sub_issues_and_depends_readings_each_once_across_repos(tmp_path: Path) -> None:
    forge = Forge()
    body = f"Depends on {API}#10\nDepends on ACME/API#11 and {SDK}#12\n- Depends on #13\n"
    read = read_by(depends=(f"{API}#10", "ACME/API#11", f"{SDK}#12", "#13"))
    forge.add(f"{HOME}#1", read, body=body, subs=(f"{API}#11",))
    forge.add(f"{API}#10", labels=(), state="CLOSED", reason="COMPLETED")  # a link the forge refused: text only
    forge.add(f"{API}#11", labels=())
    forge.add(f"{SDK}#12", labels=(), state="CLOSED", reason="COMPLETED")
    forge.add(f"{HOME}#13", labels=(), state="CLOSED", reason="COMPLETED")
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert (code, states(rows)) == (
        0,
        {
            f"{HOME}#1": (
                "ROUTED",
                f"children 3/4 closed {API}#10:closed {API}#11:open {HOME}#13:closed {SDK}#12:closed",
            )
        },
    )
    # the sub-issue the reading names too is read once, from the sub-issues; each
    # other child through its own repo's runner
    assert forge.read(f"{API}#11") == [] and forge.read(f"{API}#10") == [(API, "children")]
    assert forge.read(f"{SDK}#12") == [(SDK, "children")] and forge.read(f"{HOME}#13") == [(HOME, "children")]


def test_s038_20_a_depends_reading_alone_makes_a_child(tmp_path: Path) -> None:
    forge = Forge()
    forge.add(f"{SDK}#5", body=f"Depends on {API}#10\n")
    # spec 160 (#2960): the line alone makes no child
    code, rows = run_state(forge, checkout(tmp_path / "line"), "--bot-login", BOT)
    assert (code, states(rows)) == (1, {f"{SDK}#5": ("ROUTE_DUE", "no children")})
    forge = Forge()
    forge.add(f"{SDK}#5", read_by(repo=SDK, depends=(f"{API}#10",)), body=f"Depends on {API}#10\n")
    forge.add(f"{API}#10", labels=(), state="CLOSED", reason="NOT_PLANNED")
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert (code, states(rows)) == (
        1,
        {f"{SDK}#5": ("CLOSE_DUE", f"not_planned, children 1/1 closed {API}#10:not_planned")},
    )


def test_s038_20_a_stand_in_line_puts_link_in_the_route_due_note(tmp_path: Path) -> None:
    forge = Forge()
    forge.add(f"{API}#2", body=f"We need a bulk endpoint.\n\nStands in for {SDK}#31\n")
    forge.add(f"{API}#3", body=f"- stands in for: https://github.com/{SDK}/issues/32\n")
    forge.add(f"{API}#4", body=f"Mentions {SDK}#33, which it stands in for only mid-line\n")
    code, rows = run_state(forge, checkout(tmp_path))
    assert (code, states(rows)) == (
        1,
        {
            f"{API}#2": ("ROUTE_DUE", f"link {SDK}#31"),
            f"{API}#3": ("ROUTE_DUE", f"link {SDK}#32"),
            f"{API}#4": ("ROUTE_DUE", "no children"),
        },
    )
    # once linked, the stand-in's issue is a child like any other
    forge.add(f"{SDK}#31", labels=())
    forge.issues[("acme", "api", 2)]["subs"] = (f"{SDK}#31",)
    code, rows = run_state(forge, checkout(tmp_path / "again"))
    assert states(rows)[f"{API}#2"] == ("ROUTED", f"children 0/1 closed {SDK}#31:open")


# -- S-038-21 ------------------------------------------------------------------------------


def upstream_row(ref: str, state: str, note: str = "a note from a report's text") -> dict[str, str]:
    return {"ref": ref, "state": state, "note": note}


def reports(*rows: dict[str, str]) -> state_upstream.UpstreamReports:
    """What `state upstream` reads for the rows"""
    found = tuple(ReportRow(row["ref"], ReportState(row["state"]), row["note"]) for row in rows)
    return state_upstream.UpstreamReports("state upstream", HOME, any(row.state in ACTION for row in found), found)


def answering(answer: state_upstream.UpstreamReports | Exception) -> tuple[Any, list[tuple[str, Path, str | None]]]:
    """A read that gives the answer, or fails with it, and what it was asked"""
    calls: list[tuple[str, Path, str | None]] = []

    def read(home: str, top: Path, bot_login: str | None) -> state_upstream.UpstreamReports:
        calls.append((home, top, bot_login))
        if isinstance(answer, Exception):
            raise answer
        return answer

    return read, calls


def test_s038_21_the_watch_reports_the_due_asked_and_untrusted_reports(ws: ModuleType, tmp_path: Path) -> None:
    lines = [
        upstream_row(f"{HOME}#1", "ROUTE_DUE"),
        upstream_row(f"{HOME}#2", "ASKED"),
        upstream_row(f"{API}#3", "ANSWERED"),
        upstream_row(f"{API}#4", "ROUTED"),
        upstream_row(f"{SDK}#5", "CLOSE_DUE"),
        upstream_row(f"{SDK}#6", "UNTRUSTED"),
        upstream_row(f"{SDK}#7", "ASKED"),
        upstream_row(f"{SDK}#8", "CHILD_UNREADABLE"),
    ]
    read, calls = answering(reports(*lines))
    w = ws.configured(CONFIG, tmp_path, repo=HOME, bot_login=BOT)
    rows = ws.upstream_rows(w, read)
    assert [(r.state, r.subject, r.detail) for r in rows] == [
        ("UPSTREAM_DUE", HOME, f"ROUTE_DUE {HOME}#1; ANSWERED {API}#3; CLOSE_DUE {SDK}#5"),
        ("UPSTREAM_ASKED", HOME, f"{HOME}#2 {SDK}#7"),
        ("UPSTREAM_CHILD_UNREADABLE", HOME, f"{SDK}#8"),
        ("UPSTREAM_UNTRUSTED", HOME, f"{SDK}#6"),
    ]
    assert [r.json()["agent"] for r in rows] == [True, False, False, False]
    assert "UPSTREAM_DUE" in ws.AGENT and "UPSTREAM_ASKED" in ws.ACTION and "UPSTREAM_ASKED" not in ws.AGENT
    assert "UPSTREAM_CHILD_UNREADABLE" in ws.ACTION and "UPSTREAM_CHILD_UNREADABLE" not in ws.AGENT
    assert "UPSTREAM_UNTRUSTED" not in ws.ACTION and "UPSTREAM_UNTRUSTED" not in ws.AGENT
    assert all("a note" not in (r.detail + (r.fix or "")) for r in rows)  # refs only, never a report's text (D-16)
    # one read, of the checkout, with the --bot-login
    assert calls == [(HOME, tmp_path, BOT)]


def test_s038_21_the_gate_starts_a_session_for_due_reports_only(ws: ModuleType, tmp_path: Path) -> None:
    def decision(*lines: dict[str, str]) -> Action:
        w = ws.configured(CONFIG, tmp_path, repo=HOME, bot_login=BOT)
        rows = ws.upstream_rows(w, answering(reports(*lines))[0])
        printed = "\n".join(json.dumps(r.json(), sort_keys=True) for r in rows)
        return decide(parse_findings(printed), [], None, NOW, dt.timedelta(hours=1)).action

    assert decision(upstream_row(f"{API}#3", "ROUTE_DUE")) == Action.LAUNCH
    assert decision(upstream_row(f"{API}#3", "CLOSE_DUE")) == Action.LAUNCH
    assert decision(upstream_row(f"{API}#3", "ASKED"), upstream_row(f"{API}#4", "UNTRUSTED")) == Action.QUIET
    assert decision(upstream_row(f"{API}#4", "ROUTED")) == Action.QUIET
    assert decision(upstream_row(f"{API}#4", "CHILD_UNREADABLE")) == Action.QUIET


@pytest.mark.parametrize(
    "message",
    [
        "reading the upstream reports of acme/api: Resource not accessible by integration",
        "gh --product acme/api needs [agents] app_id\nsomething",
    ],
)
def test_s038_21_a_failing_read_is_one_unreadable_row(ws: ModuleType, tmp_path: Path, message: str) -> None:
    w = ws.configured(CONFIG, tmp_path, repo=HOME)
    (row,) = ws.upstream_rows(w, answering(ShipmillError(message))[0])
    assert (row.state, row.subject) == ("UPSTREAM_UNREADABLE", HOME)
    assert row.detail == f"error: {message}".splitlines()[0]
    assert row.fix == f"see why: uv run --directory {tmp_path} --no-project python {ws.UPSTREAM_STATE} {HOME}"
    assert row.json()["agent"] is False and "UPSTREAM_UNREADABLE" in ws.ACTION


@pytest.mark.parametrize(
    "config",
    [
        None,  # no config at all
        "[agents]\napp_id = 7\n",  # in no product
        '[product]\nhome = "acme/product"\n',  # a component
    ],
)
def test_s038_21_without_product_repos_no_upstream_read_is_made(
    ws: ModuleType, tmp_path: Path, config: str | None
) -> None:
    read, calls = answering(reports(upstream_row(f"{API}#3", "ROUTE_DUE")))
    w = ws.watch(tmp_path) if config is None else ws.configured(ws.whole(config), tmp_path)
    assert ws.upstream_rows(w, read) == [] and calls == []


@pytest.mark.parametrize(
    "text",
    [
        CONFIG,
        f"[product]\nrepos = [\"{API}\", '{SDK}',]\n",
        f'[product]\nrepos = ["{API}"] # one\n[agents]\napp_id = 7\n',
    ],
)
def test_s038_21_product_repos_is_read(ws: ModuleType, tmp_path: Path, text: str) -> None:
    policy = tmp_path / "shipmill.toml"
    assert product_repos(text, policy) is not None


@pytest.mark.parametrize(
    "text",
    [
        "[product]\nrepos = []\n",
        '[product]\nrepos = ["acme"]\n',
        '[product]\nrepos = "acme/api"\n',
        f'[product]\nrepos = ["{API}", "Acme/API"]\n',
        "[product]\nrepos = [7]\n",
    ],
)
def test_s038_21_a_malformed_repos_is_refused(ws: ModuleType, tmp_path: Path, text: str) -> None:
    with pytest.raises(Refused):  # the reader of the other scripts
        product_repos(text, tmp_path / "shipmill.toml")


# -- S-042-7 -------------------------------------------------------------------------------

CHECKED = "The index warns on a new key.\n\n## Check\n\n`curl https://api.acme.dev/health` returns no warning\n"
FAILED = threads.check_failed("The check still returns the warning.")
EARLY, LATE = "2026-10-18T10:00:00Z", "2026-10-20T10:00:00Z"  # the children's closes
BETWEEN, AFTER = "2026-10-19T10:00:00Z", "2026-10-21T10:00:00Z"  # comments around the newest close


def read_check(by: str = BOT) -> dict[str, Any]:
    """The readings comment by by that reads the report's body as check=yes and its Depends on
    line (spec 160): its `## Check` alone counts for nothing"""
    return read_by(by, depends=(f"{SDK}#9",), check="yes")


def checked_forge(*comments: dict[str, Any], body: str = CHECKED, reason: str = "COMPLETED", by: str = BOT) -> Forge:
    """A report with a sub-issue closed early and a Depends on pull request merged late, its body
    read by by (read_check)"""
    forge = Forge()
    read = (read_check(by),) if "## Check" in body else (read_by(by, depends=(f"{SDK}#9",)),)
    forge.add(f"{HOME}#1", *read, *comments, body=body + f"\nDepends on {SDK}#9\n", subs=(f"{API}#40",))
    forge.add(f"{API}#40", labels=(), state="CLOSED", reason=reason, closed_at=EARLY)
    forge.add(f"{SDK}#9", labels=(), state="MERGED", kind="PullRequest", closed_at=LATE)
    return forge


CHILDREN = f"children 2/2 closed {API}#40:closed {SDK}#9:merged"


def test_s042_7_a_report_with_a_check_whose_children_landed_reads_verify_due(tmp_path: Path) -> None:
    forge = checked_forge()
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert (code, states(rows)) == (1, {f"{HOME}#1": ("VERIFY_DUE", f"{CHILDREN}: run its ## Check")})
    assert {ReportState.VERIFY_DUE, ReportState.CHECK_FAILED} <= set(ACTION)
    # the same report without a check reads CLOSE_DUE as before
    forge = checked_forge(body="The index warns on a new key.\n\nCheck it in production.\n")
    code, rows = run_state(forge, checkout(tmp_path / "plain"), "--bot-login", BOT)
    assert (code, states(rows)) == (1, {f"{HOME}#1": ("CLOSE_DUE", f"completed, {CHILDREN}")})
    # an open child still reads ROUTED with a check, and nothing is due
    forge = checked_forge()
    forge.issues[("acme", "api", 40)].update(state="OPEN", stateReason=None, closedAt=None)
    code, rows = run_state(forge, checkout(tmp_path / "open"), "--bot-login", BOT)
    assert (code, states(rows)) == (0, {f"{HOME}#1": ("ROUTED", f"children 1/2 closed {API}#40:open {SDK}#9:merged")})


@pytest.mark.parametrize(
    "comment",
    [
        said(FAILED, BOT, "NONE", bot=True, at=AFTER),
        said(FAILED, "amy", "OWNER", at=AFTER),
        said(FAILED, "max", "MEMBER", at=AFTER),
        said(FAILED, "cat", "COLLABORATOR", at=AFTER),
    ],
)
def test_s042_7_a_trusted_check_failed_comment_after_the_newest_close_reads_check_failed(
    tmp_path: Path, comment: dict[str, Any]
) -> None:
    forge = checked_forge(said("looking", at=BETWEEN), comment)
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert (code, states(rows)) == (1, {f"{HOME}#1": ("CHECK_FAILED", f"check failed {AFTER} {CHILDREN}")})


@pytest.mark.parametrize(
    "comment",
    [
        said(FAILED, "eve", "NONE", at=AFTER),  # an outsider's never counts (D-16, D-29)
        said(FAILED, "eve", "CONTRIBUTOR", at=AFTER),
        said(FAILED, "amy", "OWNER", at=BETWEEN),  # before the newest close, the Depends on pull request's
        said("The check failed.\n" + FAILED, "amy", "OWNER", at=AFTER),  # the marker isn't its first line
    ],
)
def test_s042_7_any_other_check_failed_comment_leaves_it_verify_due(tmp_path: Path, comment: dict[str, Any]) -> None:
    forge = checked_forge(comment)
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert (code, states(rows)) == (1, {f"{HOME}#1": ("VERIFY_DUE", f"{CHILDREN}: run its ## Check")})


def test_s042_7_the_bot_s_check_failed_comment_counts_only_with_the_bot_login(tmp_path: Path) -> None:
    # without --bot-login the maintainer's own account reads the body (D-16)
    forge = checked_forge(said(FAILED, BOT, "NONE", bot=True, at=AFTER), body=CHECKED, by="maria")
    forge.issues[("acme", "product", 1)].update(author={"__typename": "User", "login": "amy"})
    code, rows = run_state(forge, checkout(tmp_path))
    assert (code, states(rows)) == (1, {f"{HOME}#1": ("VERIFY_DUE", f"{CHILDREN}: run its ## Check")})


@pytest.mark.parametrize("failed", [False, True])
def test_s042_7_a_child_closed_as_not_planned_reads_close_due_not_planned_over_the_check(
    tmp_path: Path, failed: bool
) -> None:
    comments = [said(FAILED, "amy", "OWNER", at=AFTER)] if failed else []
    forge = checked_forge(*comments, reason="NOT_PLANNED")
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    note = f"not_planned, children 2/2 closed {API}#40:not_planned {SDK}#9:merged"
    assert (code, states(rows)) == (1, {f"{HOME}#1": ("CLOSE_DUE", note)})


def test_s042_7_a_fix_child_closed_after_the_check_failed_makes_it_verify_due_again(tmp_path: Path) -> None:
    forge = checked_forge(said(FAILED, "amy", "OWNER", at=AFTER))
    forge.issues[("acme", "product", 1)]["subs"] = (f"{API}#40", f"{API}#41")
    forge.add(f"{API}#41", labels=())
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert (code, states(rows)[f"{HOME}#1"][0]) == (0, "ROUTED")
    forge.issues[("acme", "api", 41)].update(state="CLOSED", stateReason="COMPLETED", closedAt="2026-10-22T10:00:00Z")
    code, rows = run_state(forge, checkout(tmp_path / "fixed"), "--bot-login", BOT)
    note = f"children 3/3 closed {API}#40:closed {API}#41:closed {SDK}#9:merged: run its ## Check"
    assert (code, states(rows)) == (1, {f"{HOME}#1": ("VERIFY_DUE", note)})


WAITING = threads.check_waiting('`@amy` answered "leave it open": she runs the ## Check and closes this.', who="amy")


@pytest.mark.parametrize(
    "comment",
    [said(WAITING, BOT, "NONE", bot=True, at=AFTER), said(WAITING, "max", "MEMBER", at=AFTER)],
)
def test_s042_14_a_trusted_check_waiting_comment_reads_asked(tmp_path: Path, comment: dict[str, Any]) -> None:
    forge = checked_forge(comment)
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert (code, states(rows)) == (0, {f"{HOME}#1": ("ASKED", f"check waiting on @amy since {AFTER} {CHILDREN}")})


@pytest.mark.parametrize(
    "comment",
    [
        said(WAITING, "eve", "NONE", at=AFTER),  # an outsider's never counts (D-16, D-29)
        said(WAITING, "eve", "CONTRIBUTOR", at=AFTER),
        said(WAITING, "amy", "OWNER", at=BETWEEN),  # before the newest close, the Depends on pull request's
    ],
)
def test_s042_14_any_other_check_waiting_comment_leaves_it_verify_due(tmp_path: Path, comment: dict[str, Any]) -> None:
    forge = checked_forge(comment)
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert (code, states(rows)) == (1, {f"{HOME}#1": ("VERIFY_DUE", f"{CHILDREN}: run its ## Check")})


def test_s042_14_a_check_failed_comment_after_it_reads_check_failed(tmp_path: Path) -> None:
    later = "2026-10-22T10:00:00Z"
    forge = checked_forge(said(WAITING, "amy", "OWNER", at=AFTER), said(FAILED, "amy", "OWNER", at=later))
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert (code, states(rows)) == (1, {f"{HOME}#1": ("CHECK_FAILED", f"check failed {later} {CHILDREN}")})


def test_s042_7_an_untrusted_report_with_a_check_stays_untrusted(tmp_path: Path) -> None:
    forge = checked_forge(said(FAILED, "amy", "OWNER", at=AFTER))
    forge.issues[("acme", "product", 1)].update(author={"__typename": "User", "login": "eve"}, authorAssociation="NONE")
    code, rows = run_state(forge, checkout(tmp_path), "--bot-login", BOT)
    assert (code, states(rows)) == (0, {f"{HOME}#1": ("UNTRUSTED", "opened by @eve (none)")})


def test_s042_7_a_closed_child_without_a_close_time_exits_2(tmp_path: Path) -> None:
    forge = checked_forge(by="maria")  # read by the maintainer's own account: no --bot-login
    forge.issues[("other-org", "sdk", 9)]["closedAt"] = None
    assert f"no close time for its closed children {SDK}#9" in refused(forge, checkout(tmp_path))


def test_s042_7_the_comments_and_children_queries_ask_for_their_times() -> None:
    # parent_check dates a check-failed comment against the newest child close, and the body's
    # createdAt binds its reading (spec 160)
    assert upstream_reads.REPORT.count("createdAt") == 2 and upstream_reads.COMMENTS.count("createdAt") == 1
    assert "closedAt" in upstream_reads.REPORT and upstream_reads.children_query(1).count("closedAt") == 2


# -- S-042-8 -------------------------------------------------------------------------------


def test_s042_8_the_upstream_due_row_names_verify_due_and_check_failed_reports(ws: ModuleType, tmp_path: Path) -> None:
    lines = [
        upstream_row(f"{HOME}#1", "CHECK_FAILED"),
        upstream_row(f"{API}#3", "VERIFY_DUE"),
        upstream_row(f"{SDK}#5", "CLOSE_DUE"),
        upstream_row(f"{SDK}#6", "ROUTED"),
    ]
    w = ws.configured(CONFIG, tmp_path, repo=HOME, bot_login=BOT)
    rows = ws.upstream_rows(w, answering(reports(*lines))[0])
    assert [(r.state, r.detail) for r in rows] == [
        ("UPSTREAM_DUE", f"CLOSE_DUE {SDK}#5; VERIFY_DUE {API}#3; CHECK_FAILED {HOME}#1"),
    ]
    assert rows[0].json()["agent"] is True
    for state in ("VERIFY_DUE", "CHECK_FAILED"):
        # the gate starts the coordinator's session for either alone
        found = ws.upstream_rows(w, answering(reports(upstream_row(f"{API}#3", state)))[0])
        assert [(r.state, r.detail) for r in found] == [("UPSTREAM_DUE", f"{state} {API}#3")]
        printed = "\n".join(json.dumps(r.json(), sort_keys=True) for r in found)
        assert decide(parse_findings(printed), [], None, NOW, dt.timedelta(hours=1)).action == Action.LAUNCH


def test_s042_8_the_watch_counts_check_failed_as_a_triage_action(ws: ModuleType) -> None:
    line = json.dumps({"number": 12, "state": "CHECK_FAILED", "note": "check failed 2026-10-21T10:00:00Z"})
    found = ws.intake("o/r", 1, line + "\n", [], lambda n: [])
    assert [(r.state, r.detail, r.json()["agent"]) for r in found] == [("ISSUES", "CHECK_FAILED #12", True)]
    assert {"VERIFY_DUE", "CHECK_FAILED"} <= ws.TRIAGE_ACTION


# -- S-169-20: the command in commands/ ------------------------------------------------------------


def test_s169_20_state_upstream_refuses_its_arguments_before_any_read(tmp_path: Path) -> None:
    assert "home must be owner/name" in refusal(*WORDS, "acme")
    assert "home must be owner/name" in refusal(*WORDS, "acme/..")
    assert "--bot-login must not be empty" in refusal(*WORDS, HOME, "--bot-login", " ")
    assert "required: owner/name" in refusal(*WORDS)
    shown = help_of(*WORDS)
    assert "Exit 1 when a report needs the coordinator" in shown and all(state in shown for state in ReportState)


def test_s169_20_state_upstream_outside_a_home_checkout_is_refused(tmp_path: Path) -> None:
    inited_checkout(tmp_path)
    said = refusal("--repo", str(tmp_path), *WORDS, HOME)
    assert said.startswith(
        f"no .github/shipmill.toml at origin/HEAD in {tmp_path.resolve()}: run `state upstream` in the home repo's"
    )


def test_s169_20_state_upstream_reads_the_settings_of_the_checkouts_top(tmp_path: Path) -> None:
    forge = Forge()
    forge.add(f"{HOME}#1")
    inside = checkout(tmp_path) / "src" / "deep"
    inside.mkdir(parents=True)
    assert run_state(forge, inside) == (1, [{"ref": f"{HOME}#1", "state": "ROUTE_DUE", "note": "no children"}])


def test_s169_20_state_upstream_reads_the_settings_strictly(tmp_path: Path) -> None:
    """A changed case: the whole config is read, not [product] alone, so a key it doesn't know refuses"""
    done = ran_state(product_forge(), checkout(tmp_path, f"no_such_key = 1\n{CONFIG}"))
    (found,) = json.loads(done.out)["refusals"]
    assert (done.code, "no_such_key" in found["message"]) == (2, True), found
