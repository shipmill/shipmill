"""Spec 046: a gate tick checks for change first, then walks the work tiers to the next
untaken item. A fake source logs every read the tick makes; the change check runs against a
fake GraphQL and REST reader"""

import datetime as dt
import json
import os
import re
import tomllib
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes, Marker, Pull
from shipmill.domain.gate.gate_records import Hand, Handed, WaitedItem
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.hands import handing
from shipmill.domain.gate.item_identity import item_key
from shipmill.domain.gate.launch import Launch, Process
from shipmill.domain.gate.session_state import Deaths
from shipmill.domain.gate.walk_records import CURSOR_OVERLAP, SweepFailed, Swept, sweep_due
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.domain.reference import ItemRef
from shipmill.forge.change_check import check
from shipmill.host.git import Git, state_dir
from shipmill.policy.agents import AgentsConfig, Mode, read_agents
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy
from shipmill.policy.land_window import LandWindow, window_change
from shipmill.policy.land_window import read as read_window
from shipmill.policy.table import Table
from shipmill.reconcile.state_read import StateRead
from shipmill.store.gate_records import HANDED, save_handed
from shipmill.store.launches import RECORD, save_launch
from shipmill.store.walk_records import (
    SWEEP_FAILED,
    load_sweep_failed,
)

from .test_gate import checkout
from .test_gate_headless import PID, STARTED, log_of
from .tick_parts import walk, watch_state

__all__ = ["checkout"]  # the fixture, imported for the tests below

NOW = dt.datetime(2026, 10, 27, 12, 0, tzinfo=dt.UTC)
LATER = NOW + dt.timedelta(minutes=15)
REPO = "romamo/demo"
INCIDENT = Finding("INCIDENT_OPEN", "#9", "staging is down; open 10 min, no PR links it", True, (), "resolve #9")
BOT_FAILED = Finding("BOT_FAILED", "release.yml", "failure: https://x.test/runs/5", True, (), "gh run rerun 5")
PRS = Finding("PRS_OPEN", REPO, "#3", False, ((3, "a" * 40),), None)
DECIDED = Finding("ISSUES", REPO, "DECIDED #4", True, (), "triage")
NEW = Finding("ISSUES", REPO, "NEW #5 #6", True, (), "triage")
NEEDS_PR = Finding("ISSUES", REPO, "NEEDS_PR #7", True, (), "triage")
PLANS = Finding("PLANS", REPO, "PLAN_DUE G-1", True, (), "intake")
WAITING = Finding("NEEDS_DECISION", REPO, "#8", False, (), "answer")
UPDATED = "2026-10-27T12:10:00Z"  # an updated issue's updatedAt, as the change check reads it (S-117-16)
ONE = uuid.UUID("11111111-1111-4111-8111-111111111111")


@dataclass
class Source:
    """A state read that logs each read: the change check answers with the signature, the
    updated items and the tag given; each tier and the sweep with their rows"""

    tiers: dict[int, list[Finding]] = field(default_factory=dict)
    swept: list[Finding] = field(default_factory=list)
    signature: str = "sig"
    updated: tuple[int, ...] = ()
    asked: bool = False
    tag: str | None = None
    reads: list[str] = field(default_factory=list)
    window: bool = False  # spec 056: the land window opened, or its spacing passed, with a queue
    pulls: dict[int, Pull] = field(default_factory=dict)  # spec 061: the open pull requests the change check read
    issued: dict[int, dt.datetime] = field(default_factory=dict)  # spec 061: each issue's updatedAt on GitHub
    waits: dict[int, dt.datetime] = field(default_factory=dict)  # spec 089: the waited item's updatedAt per subject
    named: dict[int, ItemRef] = field(default_factory=dict)  # spec 092: the item a subject's marker names
    items: dict[ItemRef, WaitedItem] = field(default_factory=dict)  # spec 092: the waited items on GitHub

    def changes(self, since: dt.datetime | None) -> Changes:
        self.reads.append("changes")
        return Changes(self.signature, self.updated, self.asked, self.tag, window=self.window, pulls=dict(self.pulls))

    def issues(self, numbers: Sequence[int]) -> Mapping[int, dt.datetime]:
        self.reads.append(f"issues {' '.join(f'#{n}' for n in numbers)}")
        return {n: self.issued[n] for n in numbers if n in self.issued}

    def waited(self, numbers: Sequence[int]) -> Mapping[int, Marker]:
        """A subject in waits or named has a marker, naming named's item (else #99 of the repo),
        read as items holds it, else open and updated as waits says, else null"""
        self.reads.append(f"waited {' '.join(f'#{n}' for n in numbers)}")
        found = {}
        for n in (n for n in numbers if n in self.waits or n in self.named):
            item = self.named.get(n, ItemRef(REPO, 99))
            at = self.waits.get(n)
            found[n] = Marker(item, self.items.get(item, None if at is None else WaitedItem(at, False)))
        return found

    def waited_items(self, items: Sequence[ItemRef]) -> Mapping[ItemRef, WaitedItem]:
        self.reads.append(f"waited items {' '.join(str(w) for w in items)}")
        return {w: self.items[w] for w in items if w in self.items}

    def tier(self, number: int, changes: Changes) -> list[Finding]:
        self.reads.append(f"tier {number}")
        return list(self.tiers.get(number, []))

    def sweep(self, changes: Changes) -> list[Finding]:
        self.reads.append("sweep")
        return list(self.swept)


def cfg(mode: Mode = Mode.INTERACTIVE, land: Autonomy = Autonomy.PROPOSE, **keys: Any) -> AgentsConfig:
    return AgentsConfig(prompt="/t", retry_hours=24, mode=mode, autonomy=AutonomyPolicy(land=land), **keys)


# -- the change check


def graphql_answer(
    head: str = "h1",
    tag: str | None = "v1.0.0",
    pulls: Sequence[dict[str, Any]] = (),
    incidents: Sequence[int] = (),
    updated: Sequence[int] = (),
    more: bool = False,
    landed: Sequence[tuple[int, str | None]] = (),
    base: str | None = "SUCCESS",
    closed: Sequence[int] = (),
) -> dict[str, Any]:
    """closed: the repo's issues closed, or touched while closed, since the cursor (S-092-19);
    landed: the default branch's last commits' pull requests, each its number and mergedAt
    (None for one not merged), as the change check's history reads them (spec 048); base: the
    default head's check rollup state, None for a head with no checks (spec 079)"""

    def page(nodes: list[dict[str, Any]], has: bool = False) -> dict[str, Any]:
        return {"pageInfo": {"hasNextPage": has, "endCursor": "c1" if has else None}, "nodes": nodes}

    issue = {
        "title": "down",
        "createdAt": "2026-10-27T10:00:00Z",
        "author": {"login": "amy"},
        "labels": {"nodes": [{"name": "incident"}]},
        "closedByPullRequestsReferences": {"nodes": []},
    }
    commits = [{"associatedPullRequests": {"nodes": [{"number": n, "mergedAt": at}]}} for n, at in landed]
    rollup = None if base is None else {"state": base}
    target = {"oid": head, "statusCheckRollup": rollup, "history": {"nodes": commits}}
    return {
        "data": {
            "repository": {
                "defaultBranchRef": {"name": "main", "target": target},
                "latestRelease": None if tag is None else {"tagName": tag},
                "updated": page([{"number": n, "updatedAt": UPDATED, "labels": {"nodes": []}} for n in updated]),
                "pulls": page(list(pulls), more),
                "incidents": page([{"number": n, **issue} for n in incidents]),
                "closed": page([{"number": n} for n in closed]),
            }
        }
    }


def pull(
    number: int,
    head: str = "a" * 40,
    rollup: str = "SUCCESS",
    updated: str = "2026-10-27T09:00:00Z",
    mergeable: str = "MERGEABLE",
) -> Any:
    """An open pull request as the change check's query reads it; mergeable, GitHub's
    MergeableState (#2131)"""
    return {
        "number": number,
        "updatedAt": updated,
        "isDraft": False,
        "isCrossRepository": False,
        "mergeable": mergeable,
        "headRefOid": head,
        "labels": {"nodes": []},
        "assignees": {"nodes": []},
        "author": {"__typename": "User", "login": "amy"},
        "authorAssociation": "NONE",
        "body": "",  # depends on nothing (S-160-23)
        "createdAt": updated,
        "lastEditedAt": None,
        "comments": {"nodes": []},
        "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": rollup}}}]},
    }


def runs(*found: tuple[int, str, str | None]) -> dict[str, Any]:
    return {
        "workflow_runs": [
            {
                "id": run_id,
                "path": f".github/workflows/{name}",
                "status": "completed" if conclusion else "in_progress",
                "conclusion": conclusion,
                "created_at": "2026-10-27T11:00:00Z",
                "html_url": f"https://github.com/{REPO}/actions/runs/{run_id}",
            }
            for run_id, name, conclusion in found
        ]
    }


def prs_of(changes: Changes) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = json.loads(json.dumps(changes.known))["prs"]
    return found


@dataclass
class Gh:
    answers: list[dict[str, Any]]
    rest: dict[str, Any]
    queries: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)

    def graphql(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        self.queries.append(query)
        return self.answers.pop(0)

    def read(self, path: str) -> Any:
        """GitHub's runs reads: the newest per_page runs of one workflow's file, or of every
        workflow for the repo-wide read"""
        self.paths.append(path)
        found = re.fullmatch(rf"repos/{REPO}/actions/(?:workflows/(?P<file>[^/]+)/)?runs\?per_page=(?P<n>\d+)", path)
        if found is None:
            raise ShipmillError(f"gh api {path} failed: HTTP 404")
        mine = [r for r in self.rest["workflow_runs"] if found["file"] in (None, r["path"].rsplit("/", 1)[-1])]
        newest = sorted(mine, key=lambda r: r["id"], reverse=True)[: int(found["n"])]
        return {"total_count": len(mine), "workflow_runs": newest}


def changed(answer: dict[str, Any], found: dict[str, Any] | None = None) -> Changes:
    gh = Gh([answer], found or runs((1, "release.yml", "success")))
    return check(REPO, NOW, "incident", ("release.yml", "ops.yml"), gh.graphql, gh.read, NOW)


@pytest.mark.parametrize(
    ("what", "answer", "found"),
    [
        ("a new pull request head", graphql_answer(pulls=[pull(3, head="b" * 40)]), None),
        ("a changed check rollup", graphql_answer(pulls=[pull(3, rollup="FAILURE")]), None),
        ("a moved default head", graphql_answer(head="h2", pulls=[pull(3)]), None),
        ("a new release tag", graphql_answer(tag="v1.1.0", pulls=[pull(3)]), None),
        ("a new open incident", graphql_answer(pulls=[pull(3)], incidents=[9]), None),
        ("a failed release run", graphql_answer(pulls=[pull(3)]), runs((2, "release.yml", "failure"))),
        (
            "a running operate run",
            graphql_answer(pulls=[pull(3)]),
            runs((1, "release.yml", "success"), (2, "ops.yml", None)),
        ),
    ],
)
def test_s046_2_each_github_change_moves_the_signature(what: str, answer: dict[str, Any], found: Any) -> None:
    before = changed(graphql_answer(pulls=[pull(3)]))
    assert changed(answer, found).signature != before.signature, what


def test_s046_2_a_success_after_a_success_and_another_workflow_are_no_change() -> None:
    before = changed(graphql_answer(pulls=[pull(3)]), runs((1, "ops.yml", "success")))
    again = changed(graphql_answer(pulls=[pull(3)]), runs((2, "ops.yml", "success"), (3, "ci.yml", "failure")))
    assert again.signature == before.signature


def test_s046_2_an_updated_item_is_a_change_and_one_labelled_needs_decision_is_asked() -> None:
    found = changed(graphql_answer(pulls=[pull(3, updated="2026-10-27T12:30:00Z")], updated=[12]))
    assert (found.updated, found.asked) == ((3, 12), False)
    answer = graphql_answer(updated=[12])
    answer["data"]["repository"]["updated"]["nodes"][0]["labels"]["nodes"] = [{"name": "needs-decision"}]
    assert changed(answer).asked


def test_s046_3_the_change_check_is_one_query_and_one_runs_read_per_watched_workflow() -> None:
    gh = Gh([graphql_answer(pulls=[pull(3)], incidents=[9])], runs((1, "release.yml", "success")))
    found = check(REPO, NOW, "incident", ("release.yml",), gh.graphql, gh.read, NOW)
    assert len(gh.queries) == 1 and gh.paths == [f"repos/{REPO}/actions/workflows/release.yml/runs?per_page=10"]
    assert "pullRequests(states: OPEN, first: 20" in gh.queries[0] and "latestRelease" in gh.queries[0]
    assert [p["number"] for p in prs_of(found)] == [3]
    assert json.loads(json.dumps(found.known))["runs"][0]["workflow"] == "release.yml"


def test_s092_19_the_change_check_lists_the_issues_closed_since_the_cursor_in_its_one_query() -> None:
    gh = Gh([graphql_answer(closed=[40, 12])], runs())
    found = check(REPO, NOW, "incident", (), gh.graphql, gh.read, NOW)
    assert found.closed == (12, 40)
    assert len(gh.queries) == 1
    assert re.search(r"closed: issues\(states: CLOSED, first: \d+, filterBy: \{since: \$since\}\)", gh.queries[0])
    first = Gh([graphql_answer(closed=[40])], runs())
    # no cursor: every item is new, and none is read as closed since
    assert check(REPO, None, "incident", (), first.graphql, first.read, NOW).closed == ()


@pytest.mark.parametrize(
    "watched", [(), ("release.yml",), ("release.yml", "ops.yml"), ("release.yml", "a.yml", "b.yml")]
)
def test_s046_3_each_watched_workflow_is_read_once_with_at_most_10_runs(watched: tuple[str, ...]) -> None:
    # #762: no repo-wide actions/runs read; three or more workflows are read concurrently
    found = runs(*((n, w, "success") for n, w in enumerate(watched, start=1)), (99, "ci.yml", "failure"))
    gh = Gh([graphql_answer()], found)
    changes = check(REPO, NOW, "incident", watched, gh.graphql, gh.read, NOW)
    assert sorted(gh.paths) == sorted(f"repos/{REPO}/actions/workflows/{w}/runs?per_page=10" for w in watched)
    assert not any("/actions/runs" in p for p in gh.paths)
    assert sorted(r["workflow"] for r in json.loads(json.dumps(changes.known))["runs"]) == sorted(watched)


def test_s046_2_a_release_run_behind_100_newer_ci_runs_is_still_a_change() -> None:
    # #762: the repo-wide read of the newest 100 runs never saw the release run finish
    ci = [(n, "ci.yml", "success") for n in range(3, 103)]
    going = changed(graphql_answer(), runs((2, "release.yml", None), *ci))
    failed = changed(graphql_answer(), runs((2, "release.yml", "failure"), *ci))
    assert failed.signature != going.signature


def test_s046_3_a_watched_workflow_github_doesnt_know_fails_the_check() -> None:
    gh = Gh([graphql_answer()], runs())

    def read(path: str) -> Any:
        if "/workflows/gone.yml/" in path:
            raise ShipmillError(f"gh api {path} failed: gh: Not Found (HTTP 404)")
        return gh.read(path)

    with pytest.raises(ShipmillError, match=r"workflows/gone\.yml/runs.*HTTP 404"):
        check(REPO, NOW, "incident", ("release.yml", "gone.yml", "ops.yml"), gh.graphql, read, NOW)


def test_s046_3_more_than_100_pull_requests_are_paged() -> None:
    second = graphql_answer(pulls=[pull(4)])
    del second["data"]["repository"]["defaultBranchRef"]
    gh = Gh([graphql_answer(pulls=[pull(3)], more=True), second], runs())
    found = check(REPO, NOW, "incident", (), gh.graphql, gh.read, NOW)
    assert len(gh.queries) == 2 and 'after: "c1"' in gh.queries[1] and "latestRelease" not in gh.queries[1]
    assert [p["number"] for p in prs_of(found)] == [3, 4]


def worst_case_nodes(query: str) -> int:
    """GitHub's node count for a query: each connection's first or last times the sizes of the
    connections it sits in, summed; the rate limit charges a query for this worst case"""
    total, stack, size = 0, [1], None
    for token in re.finditer(r"\([^()]*\)|\{|\}", query):
        if token[0] == "}":
            stack.pop()
        elif token[0] == "{":
            nested = stack[-1] * (size or 1)
            total += nested if size else 0
            stack.append(nested)
            size = None
        else:
            found = re.search(r"\b(?:first|last): (\d+)", token[0])
            size = int(found[1]) if found else None
    return total


def test_s046_3_the_change_check_costs_under_100_by_100_nodes() -> None:
    # #1458: pages of 100 with their nested labels, assignees, and links cost 18,420 nodes, 6
    # points a tick, even on a repo with 3 open pull requests
    from shipmill.forge.change_check import CONNECTIONS, change_query

    assert worst_case_nodes("a(first: 2) { nodes { b(last: 3) { n } c(first: 4) { n } } }") == 2 + 2 * 3 + 2 * 4
    assert worst_case_nodes(change_query(tuple(CONNECTIONS))) < 100 * 100


def worst_case_points(query: str) -> int:
    """GitHub's rate-limit points for a query: each connection costs one request per node of
    the connections it sits in, and the points are the requests over 100, rounded, at least 1"""
    requests, stack, size = 0, [1], None
    for token in re.finditer(r"\([^()]*\)|\{|\}", query):
        if token[0] == "}":
            stack.pop()
        elif token[0] == "{":
            requests += stack[-1] if size else 0
            stack.append(stack[-1] * (size or 1))
            size = None
        else:
            found = re.search(r"\b(?:first|last): (\d+)", token[0])
            size = int(found[1]) if found else None
    return max(1, round(requests / 100))


def test_s046_3_the_change_check_costs_2_points() -> None:
    # #1458: GitHub charges a query by its worst-case requests, not its nodes; a page of 50 is
    # 9,220 nodes, under 100 x 100, and still 3 points
    from shipmill.forge.change_check import CHANGE_PAGE, CONNECTIONS, change_query

    sample = " ".join(["a(first: 2) { nodes { b(last: 3) { n } c(first: 4) { n } } }"] * 30)
    assert worst_case_points(sample) == 2  # 30 x (1 + 2 + 2) requests
    query = change_query(tuple(CONNECTIONS))
    # S-160-23 (#2960): each open pull request's comments, for its waits-on pairs and its reading's
    # bind, add 20 requests to 135: 155 is 2 points. #4033: each open incident's comments, for who holds it, add 20
    # more: 175 is still 2 points
    assert worst_case_points(query) == 2
    fifty = re.sub(rf"(\b(?:updated|pulls|incidents): \w+\([^()]*first: ){CHANGE_PAGE}\b", r"\g<1>50", query)
    assert fifty.count("first: 50") == 3 + 3 and worst_case_points(fifty) == 5


def test_s046_3_more_than_20_open_pull_requests_are_read_over_pages() -> None:
    # #1458: the change check's smaller page still reads every open pull request
    queries: list[str] = []

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        queries.append(query)
        head = re.search(r"pullRequests\([^()]*first: (\d+)[^()]*\)", query)
        assert head is not None
        size = int(head[1])
        after = re.search(r'after: "(\d+)"', head[0])
        start = 0 if after is None else int(after[1])
        served = [pull(n) for n in range(start + 1, min(start + size, 45) + 1)]
        answer = graphql_answer(pulls=served, more=start + size < 45)
        answer["data"]["repository"]["pulls"]["pageInfo"]["endCursor"] = str(start + size)
        if after is not None:
            answer["data"]["repository"] = {"pulls": answer["data"]["repository"]["pulls"]}
        return answer

    found = check(REPO, NOW, "incident", (), graphql, Gh([], runs()).read, NOW)
    assert [p["number"] for p in prs_of(found)] == list(range(1, 46))
    assert len(queries) == 3 and all("latestRelease" not in q and "issues(" not in q for q in queries[1:])


# -- the walk


def test_s046_6_tiers_1_and_3_get_the_change_checks_data(checkout: Git) -> None:
    # WatchState hands a tier the change check's data as a value (S-148-10), so the watch reads
    # none of it again (tests/test_watch_tiers.py runs tiers 1 and 3 against a gh that logs);
    # known.json is still written, for the next tick's pre-check
    from shipmill.domain.gate.watch_row import GateRead
    from shipmill.reconcile.state_read import StateRead

    from .tick_parts import watch_state

    seen: list[tuple[list[str], Any]] = []

    def read(words: list[str], env: Any, given: Any) -> GateRead:
        seen.append((words, given))
        return GateRead([], "")

    known = {"default_branch": "main", "held": False, "prs": [], "incidents": [], "runs": []}
    source = watch_state(REPO, checkout.root, StateRead(), state_dir(checkout), NOW, reader=read)
    for number in (1, 3):
        assert source.tier(number, Changes("sig", known=known)) == []
    assert all(w[-2:] == ["--tier", str(n)] and g == known for (w, g), n in zip(seen, (1, 3), strict=True))
    assert not any("--known" in w for w, _ in seen)
    assert json.loads((state_dir(checkout) / "known.json").read_text()) == known


def test_s046_10_sweep_hours_defaults_to_6_and_is_refused_outside_1_to_168() -> None:
    def read(text: str) -> AgentsConfig:
        return read_agents(Table({"prompt": "/t", **json.loads(text)}, "[agents]"))

    assert read("{}").sweep_hours == 6
    assert read('{"sweep_hours": 168}').sweep_hours == 168
    for bad in ('{"sweep_hours": 0}', '{"sweep_hours": 169}', '{"sweep_hours": "6"}', '{"sweep_hours": 1.5}'):
        with pytest.raises(ShipmillError, match="sweep_hours"):
            read(bad)


def dead_launch(git: Git, item: Finding, deaths: Deaths | None) -> None:
    """A headless launch of item at NOW whose session died 5 s later"""
    save_launch(state_dir(git) / RECORD, Launch(item_key(item), str(ONE), NOW, Process(PID, STARTED), deaths))
    save_handed(state_dir(git) / HANDED, Handed({item_key(item): Hand(GateSession(str(ONE)), NOW)}))
    log = log_of(git, ONE)
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("", encoding="utf-8")
    os.utime(log, (NOW.timestamp() + 5, NOW.timestamp() + 5))


# review findings: each a regression test


def test_s046_3_a_later_page_declares_only_the_variables_it_uses() -> None:
    from shipmill.forge.change_check import change_query

    page = change_query(("pulls",), {"pulls": "c1"}, first=False)
    assert "$since" not in page and "$label" not in page  # GitHub refuses a variable declared and unused
    second = graphql_answer(pulls=[pull(4)])
    gh = Gh([graphql_answer(pulls=[pull(3)], more=True), second], runs())
    sent: list[Mapping[str, str]] = []

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        sent.append(variables)
        return gh.graphql(query, variables)

    check(REPO, NOW, "incident", (), graphql, gh.read, NOW)
    assert set(sent[1]) == {"owner", "name"}


def test_s046_2_a_run_still_going_is_no_change() -> None:
    done = changed(graphql_answer(pulls=[pull(3)]), runs((1, "ops.yml", "success")))
    going = changed(graphql_answer(pulls=[pull(3)]), runs((2, "ops.yml", None), (1, "ops.yml", "success")))
    assert going.signature == done.signature


def test_s046_12_subjects_order_by_number() -> None:
    from shipmill.domain.gate.walk_order import order

    ten, nine = (Finding("INCIDENT_OPEN", f"#{n}", "", True) for n in (10, 9))
    assert order([ten, nine]) == [nine, ten]


def test_914_an_agent_draft_is_an_item_only_when_land_isnt_observe() -> None:
    """Marking the App's own draft ready is a land-stage write: like PRS_OPEN, AGENT_DRAFT is
    handed only when land is propose or act, though watch_state.py marks it an agent's row"""
    from shipmill.reconcile.walk import Rows

    draft = Finding("AGENT_DRAFT", REPO, "#20", True, (), "mark each ready, then land it: ...")
    rows = Rows((draft,))
    swept = Swept(NOW, (), None)
    for lands, item in ((False, None), (True, draft)):
        found = walk(rows, rows.changes(None), swept, Handed(), NOW, dt.timedelta(hours=6), lands)
        assert (found.item, found.tier) == (item, None if item is None else 3)
        assert draft in found.rows  # read and reported either way


# -- spec 056: the land window's queue drains when the window opens

LAND_DUE = Finding("LAND_DUE", "#5", "Deploy: the land window is open; queued since 2026-11-16 07:00 UTC", False)
WINDOW = """
[land.window]
timezone = "Asia/Nicosia"
open = ["Mon-Thu 10:00-18:00", "Fri 10:00-14:00"]
closed = ["12:00-12:30"]
labels = ["rollout:normal", "rollout:high"]
queued_label = "rollout:queued"
spacing_minutes = 30
"""
MONDAY = dt.datetime(2026, 11, 16, 0, 0, tzinfo=dt.UTC)  # Nicosia is UTC+2 in November: it opens at 08:00 UTC


def utc(hour: int, minute: int = 0) -> dt.datetime:
    return MONDAY.replace(hour=hour, minute=minute)


def land_window(text: str = WINDOW) -> LandWindow:
    found = read_window(Table(tomllib.loads(text), ".github/shipmill.toml"))
    assert found is not None
    return found


def never_read() -> dt.datetime | None:
    raise AssertionError("the last held merge was read")


@pytest.mark.parametrize(
    ("since", "now", "why"),
    [
        (utc(7, 50), utc(8, 5), "closed at since, open now: the window opened"),
        (utc(9, 55), utc(10, 31), "closed for 12:00-12:30 local and open again since"),
    ],
)
def test_s056_11_the_window_opening_since_the_cursor_is_a_change(
    since: dt.datetime, now: dt.datetime, why: str
) -> None:
    assert window_change(land_window(), True, since, now, never_read), why


@pytest.mark.parametrize(
    ("queued", "since", "now", "why"),
    [
        (False, utc(7, 50), utc(8, 5), "no queued pull request: the opening counts for nothing"),
        (True, utc(7, 0), utc(7, 50), "closed then and now"),
        (True, utc(8, 50), utc(10, 5), "closed between: it is closed now"),
        (True, None, utc(8, 5), "no cursor: the tick walks anyway"),
    ],
)
def test_s056_11_no_opening_with_a_queue_is_no_change(
    queued: bool, since: dt.datetime | None, now: dt.datetime, why: str
) -> None:
    assert not window_change(land_window(), queued, since, now, never_read), why


@pytest.mark.parametrize(
    ("last", "change"),
    [
        (utc(8, 45), True),  # its spacing passes at 09:15 UTC, after the cursor at 09:10
        (utc(8, 30), False),  # passed at 09:00 UTC, before the cursor: the last walk saw it
        (utc(9, 0), False),  # passes at 09:30 UTC, after now
        (None, False),  # no held merge: nothing holds the next one
    ],
)
def test_s056_11_next_merge_passing_since_the_cursor_while_open_is_a_change(
    last: dt.datetime | None, change: bool
) -> None:
    reads: list[str] = []

    def held() -> dt.datetime | None:
        reads.append("last held merge")
        return last

    assert window_change(land_window(), True, utc(9, 10), utc(9, 20), held) is change
    assert reads == ["last held merge"]
    unspaced = land_window(WINDOW.replace("spacing_minutes = 30", "spacing_minutes = 0"))
    assert not window_change(unspaced, True, utc(9, 10), utc(9, 20), never_read)  # open throughout, no spacing


def queued_pull(number: int, *labels: str, draft: bool = False) -> Any:
    return {**pull(number), "labels": {"nodes": [{"name": n} for n in labels]}, "isDraft": draft}


@pytest.mark.parametrize(
    ("pulls", "change"),
    [
        ([queued_pull(5, "rollout:queued")], True),
        ([queued_pull(5, "rollout:high"), queued_pull(6, "rollout:queued", draft=True)], False),
    ],
)
def test_s056_11_the_gates_change_check_reads_the_window_and_the_queue(
    tmp_path: Any, pulls: list[Any], change: bool
) -> None:
    """WatchState's change check: the queue from the labels its one query read, the window from
    the checkout's config; with the cursor before the opening, a queue makes it a change"""
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "shipmill.toml").write_text(f'mode = "off"\n{WINDOW}', encoding="utf-8")
    queries: list[str] = []

    def gh(cmd: list[str], cwd: Any) -> str:
        query = next(a for a in cmd if a.startswith("query="))
        queries.append(query)
        return json.dumps(graphql_answer(pulls=pulls))

    source = watch_state(REPO, tmp_path, StateRead(), tmp_path / "state", utc(8, 5), gh=gh)
    found = source.changes(utc(7, 50) - CURSOR_OVERLAP)
    assert found.window is change
    assert len(queries) == 1  # the opening reads no last held merge
    assert source.changes(None).window is False  # no cursor: the tick walks anyway


def test_s056_12_land_due_comes_before_prs_open_and_only_when_land_isnt_observe() -> None:
    from shipmill.domain.gate.walk_order import KINDS as TIERS
    from shipmill.reconcile.walk import Rows

    assert TIERS[3][:2] == ("LAND_DUE", "PRS_OPEN")
    rows = Rows((PRS, LAND_DUE))
    swept = Swept(NOW, (), None)
    for lands, item in ((False, None), (True, LAND_DUE)):
        found = walk(rows, rows.changes(None), swept, Handed(), NOW, dt.timedelta(hours=6), lands)
        assert (found.item, found.tier) == (item, None if item is None else 3)
        assert LAND_DUE in found.rows  # read and reported either way
    handed_due = handing(Handed(), LAND_DUE, GateSession("s1"), NOW)
    found = walk(rows, rows.changes(None), swept, handed_due, NOW, dt.timedelta(hours=6), True)
    assert found.item == PRS  # the queue's head handed: the walk goes on to PRS_OPEN


# -- spec 112: sweeps at the repo's phase points, and a failed sweep's back-off

# romamo/demo's phase points with sweep_hours = 6: 03:42:12, 09:42:12, 15:42:12, 21:42:12 UTC
PHASE = dt.datetime(2026, 10, 27, 15, 42, 12, tzinfo=dt.UTC)


def failed(git: Git) -> SweepFailed | None:
    return load_sweep_failed(state_dir(git) / SWEEP_FAILED)


def test_s112_14_a_failed_sweep_backs_off_and_only_on_the_phase_rule() -> None:
    def waits(count: int, hours: int = 168) -> dt.timedelta:
        return SweepFailed(NOW, count, "e").until(hours) - NOW

    minutes = [waits(n) // dt.timedelta(minutes=1) for n in range(1, 7)]
    assert minutes == [0, 30, 60, 120, 240, 480]
    # at most sweep_hours
    assert waits(5, hours=1) == dt.timedelta(hours=1) and waits(60, hours=6) == dt.timedelta(hours=6)
    known = Swept(NOW, (), None)  # the last good sweep, at 12:00
    second = SweepFailed(PHASE, 2, "e")  # due at PHASE, failed twice: 30 minutes on
    assert sweep_due(known.at, second, PHASE + dt.timedelta(minutes=29), 6, REPO)[0] is False
    assert sweep_due(known.at, second, PHASE + dt.timedelta(minutes=30), 6, REPO) == (True, None)
    assert sweep_due(None, second, PHASE + dt.timedelta(minutes=29), 6, REPO)[0] is False  # no sweep.json yet
    # the wait passed, but the phase rule doesn't hold: a sweep after the latest phase point
    assert sweep_due(PHASE, SweepFailed(PHASE, 1, "e"), PHASE + dt.timedelta(hours=1), 6, REPO) == (
        False,
        None,
    )
