"""Spec 137's readers: a pull request that depends on an open pull request (S-160-23) is
parked by watch_state.py (S-137-5), and the change
check's waited_query reads each named item's closedAt with its updatedAt (S-137-6)"""

import datetime as dt
import json
import re
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import WaitedItem
from shipmill.domain.reference import ItemRef
from shipmill.forge.change_check import PAGE, waited_items, waited_query
from shipmill.forge.triage_reads import read_states
from shipmill.host.git import Git, state_dir
from shipmill.reconcile.state_read import StateRead

from .test_gate import checkout
from .test_shipmill_link import no_comments, pr
from .test_status_comment_readers import BOT
from .test_status_comment_readers import ws as ws  # noqa: F401  (the fixture)
from .test_status_picture import REPO
from .tick_parts import watch_state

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
        states: dict[Any, str] = read_states(data, ordered)[0]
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
    with pytest.raises(ShipmillError, match="o/r#1 closed with no closedAt"):
        waited_items([ItemRef("o/r", 1)], graphql)


def test_s137_6_an_open_item_carries_no_closed_at() -> None:
    with pytest.raises(ValueError, match="an open waited item has no closedAt"):
        WaitedItem(NOW, False, NOW)


def test_s137_6_the_gates_read_stays_one_gh_api_graphql_call(checkout: Git) -> None:
    calls: list[list[str]] = []

    def gh(cmd: list[str], workspace: Path) -> str:
        calls.append(cmd)
        return json.dumps({"data": {"w0": {"updatedAt": UPDATED, "closed": True, "closedAt": CLOSED}}})

    read = watch_state(REPO, checkout.root, StateRead(), state_dir(checkout), NOW, gh).waited_items([ItemRef("o/r", 1)])
    assert read[ItemRef("o/r", 1)].closed_at == dt.datetime(2026, 12, 10, 10, tzinfo=dt.UTC)
    assert len(calls) == 1 and calls[0][:3] == ["gh", "api", "graphql"]


# proves: S-137-17
def test_s137_17_the_skill_and_the_gate_walk_name_a_pull_requests_wait() -> None:
    """The command that records it, as S-147 amends it, and the two ends of a pull request's hand"""
    root = Path(__file__).resolve().parents[1]
    triage = root / "skills" / "github-pr-triage"
    for path in (triage / "SKILL.md", triage / "references" / "landing.md"):
        text = path.read_text(encoding="utf-8")
        assert '`shipmill wait <pr> --on <owner/repo#N> --why "<what it waits for>"`' in text, path
        assert "--outcome" not in text, path
    assert "`shipmill link #<pr> --blocked-by <owner/repo#N>` for each" in text
    walk = (root / "docs" / "gate-walk.md").read_text(encoding="utf-8")
    [row] = [line for line in walk.splitlines() if line.startswith("| handed recently |")]
    assert "every item it waits on" in row and "merged or closed, the latest after the hand" in row
    assert "its session ended `ok` and a new head's checks finished" in row
