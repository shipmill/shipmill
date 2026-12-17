"""Spec 137's readers: a pull request that depends on an open pull request (S-160-23) is
parked by watch_state.py and named by `shipmill status --item` (S-137-5, S-137-16), and the change
check's waited_query reads each named item's closedAt with its updatedAt (S-137-6)"""

import datetime as dt
import json
import re
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.errors import ReleaseError
from shipmill.gate import StateRead, WatchState, state_dir
from shipmill.gitrepo import Git
from shipmill.item_status import Ref, explain
from shipmill.model import ItemRef, Kind
from shipmill.status import Pull, Row
from shipmill.walk import PAGE, WaitedItem, waited_items, waited_query

from .test_gate import checkout
from .test_shipmill_link import no_comments, pr
from .test_status_comment_readers import BOT
from .test_status_comment_readers import ws as ws  # noqa: F401  (the fixture)
from .test_status_item import NONE
from .test_status_picture import REPO, facts

__all__ = ["checkout"]  # the fixture, imported for the tests below

NOW = dt.datetime(2026, 12, 10, 12, tzinfo=dt.UTC)
OWNER, NAME = REPO.split("/")
BLOCKER = (OWNER, NAME, 116)  # the pull request #115's line names


def graphql_states(ws: ModuleType, state: str) -> Any:
    """triage_state.py's state read, with GitHub's answer for #116 as a pull request in state
    (OPEN, MERGED or CLOSED), so the readers parse a pull request's node as on GitHub"""

    def read(refs: set[Any]) -> dict[Any, str]:
        ordered = sorted(refs)
        closed = None if state == "OPEN" else "2026-12-10T10:00:00Z"
        node = {"__typename": "PullRequest", "state": state, "closedAt": closed}
        data = {f"r{i}": {"issueOrPullRequest": node} for i, ref in enumerate(ordered) if ref == BLOCKER}
        states: dict[Any, str] = ws.TRIAGE.read_states(data, ordered)[0]
        return states

    return read


def rows(ws: ModuleType, state: str) -> dict[str, str]:
    """watch_state.py's tier 3 rows for #115, which waits on #116, and #116 itself"""
    held = pr(115, (f"{REPO}#116",))  # S-160-23: what it depends on, its reading's or its waits-on pair
    prs = [held, pr(116)] if state == "OPEN" else [held]
    found = ws.intake(REPO, 0, "", prs, no_comments, BOT, hold_states=graphql_states(ws, state))
    return {r.state: r.detail for r in found}


# -- S-137-5: watch_state.py parks a pull request waiting on an open pull request


def test_s137_5_a_pull_request_waiting_on_an_open_pull_request_is_parked_as_waits_on(ws: ModuleType) -> None:
    found = rows(ws, "OPEN")
    assert found["PRS_PARKED"] == f"WAITS_ON #115 ({REPO}#116)"
    assert found["PRS_OPEN"] == "#116"  # #115 is not listed to land
    assert "LAND_DUE" not in found


@pytest.mark.parametrize("state", ["MERGED", "CLOSED"])
def test_s137_5_once_that_pull_request_merges_or_closes_it_is_in_prs_open(ws: ModuleType, state: str) -> None:
    found = rows(ws, state)
    assert "PRS_PARKED" not in found
    assert found["PRS_OPEN"] == "#115"


# -- S-137-16: shipmill status --item names the open pull request it waits on


def explained_waits(ws: ModuleType, state: str) -> list[tuple[str, str]]:
    """`shipmill status --item 115`'s waits, from watch_state.py's rows as status reads them"""
    read = [Row(s, REPO, detail, False) for s, detail in rows(ws, state).items()]
    pulls = [Pull(115, False, "CLEAN", "main")] + ([Pull(116, False, "CLEAN", "main")] if state == "OPEN" else [])
    explanation = explain(facts(*read, pulls=pulls), Ref("115", 115, Kind.PULL), lambda _: NONE, None)
    return [(c.reason, c.clears) for c in explanation.conditions if c.reason.startswith("waits on")]


def test_s137_16_status_item_reads_waits_on_the_open_pull_request(ws: ModuleType) -> None:
    assert explained_waits(ws, "OPEN") == [(f"waits on {REPO}#116 (open)", f"{REPO}#116 closing or merging")]


@pytest.mark.parametrize("state", ["MERGED", "CLOSED"])
def test_s137_16_its_merge_or_close_clears_the_wait(ws: ModuleType, state: str) -> None:
    assert explained_waits(ws, state) == []


# -- S-137-6: waited_query reads closedAt in the same query per 100 items


class Answers:
    """Answers each resource() alias from items, by owner/name#N; one not there is null"""

    def __init__(self, items: Mapping[str, dict[str, Any]]) -> None:
        self.items = items
        self.queries: list[str] = []

    def __call__(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        self.queries.append(query)
        found = re.findall(r'(w\d+): resource\(url: "https://github\.com/([^/"]+/[^/"]+)/issues/(\d+)"\)', query)
        return {"data": {alias: self.items.get(f"{repo}#{n}") for alias, repo, n in found}}


UPDATED = "2026-12-10T10:00:05Z"
CLOSED = "2026-12-10T10:00:00Z"


def test_s137_6_the_query_reads_closed_at_beside_updated_at_for_an_issue_and_a_pull_request() -> None:
    query = waited_query([ItemRef("o/r", 1)])
    assert "... on Issue { updatedAt closed closedAt }" in query
    assert "... on PullRequest { updatedAt closed closedAt }" in query


def test_s137_6_each_items_closed_at_is_read_with_no_query_added() -> None:
    answers = {f"o/r#{n}": {"updatedAt": UPDATED, "closed": False, "closedAt": None} for n in range(1, PAGE + 1)}
    answers["o/r#1"] = {"updatedAt": UPDATED, "closed": True, "closedAt": CLOSED}  # a merged pull request
    answers["o/r#2"] = {"updatedAt": UPDATED, "closed": False, "closedAt": CLOSED}  # reopened: open
    graphql = Answers(answers)
    found = waited_items([ItemRef("o/r", n) for n in range(1, PAGE + 1)], graphql)
    assert len(graphql.queries) == 1  # 100 items, one query, as S-092-17
    at = dt.datetime(2026, 12, 10, 10, tzinfo=dt.UTC)
    assert found[ItemRef("o/r", 1)] == WaitedItem(at + dt.timedelta(seconds=5), True, at)
    assert found[ItemRef("o/r", 2)].closed_at is None and found[ItemRef("o/r", 3)].closed_at is None
    waited_items([ItemRef("o/r", n) for n in range(1, PAGE + 2)], graphql)
    assert len(graphql.queries) == 3  # 101 items, two queries


def test_s137_6_a_closed_item_without_its_closed_at_is_refused() -> None:
    graphql = Answers({"o/r#1": {"updatedAt": UPDATED, "closed": True, "closedAt": None}})
    with pytest.raises(ReleaseError, match="o/r#1 closed with no closedAt"):
        waited_items([ItemRef("o/r", 1)], graphql)


def test_s137_6_an_open_item_carries_no_closed_at() -> None:
    with pytest.raises(ValueError, match="an open waited item has no closedAt"):
        WaitedItem(NOW, False, NOW)


def test_s137_6_the_gates_read_stays_one_gh_api_graphql_call(checkout: Git) -> None:
    calls: list[list[str]] = []

    def gh(cmd: list[str], workspace: Path) -> str:
        calls.append(cmd)
        return json.dumps({"data": {"w0": {"updatedAt": UPDATED, "closed": True, "closedAt": CLOSED}}})

    read = WatchState(REPO, checkout.root, StateRead(), state_dir(checkout), NOW, gh).waited_items([ItemRef("o/r", 1)])
    assert read[ItemRef("o/r", 1)].closed_at == dt.datetime(2026, 12, 10, 10, tzinfo=dt.UTC)
    assert len(calls) == 1 and calls[0][:3] == ["gh", "api", "graphql"]
