"""Spec 061: the gate hands an item of tier 3, 4, or 6 by its subjects, the issues and pull
requests its detail names, and a subject whose last session wrote nothing on it waits until it
changes. The fake source of test_gate_walk.py logs every read, issue updatedAt reads included"""

import datetime as dt
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import Hand, Handed, Head
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.item_identity import item_key, subjects
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.forge.change_check import PAGE, change_query, issue_query, issue_updates
from shipmill.host.git import Git, state_dir
from shipmill.store.gate_records import HANDED, load_handed, save_handed

from .test_gate import checkout
from .test_gate_walk import (
    INCIDENT,
    NOW,
    REPO,
    changed,
    graphql_answer,
    pull,
)

__all__ = ["checkout"]  # the fixture, imported for the tests below

VERIFY = Finding("ISSUES", REPO, "VERIFY_DUE #842 #900", True, (), "triage")
SHA = "a" * 40
PRS = Finding("PRS_OPEN", REPO, "#3", False, ((3, SHA),), "land")
BEFORE = NOW - dt.timedelta(hours=25)  # a hand past retry_hours (24)


def seed(git: Git, hands: Mapping[str, Hand]) -> None:
    save_handed(state_dir(git) / HANDED, Handed(hands))


def hand(at: dt.datetime = BEFORE, session: str = "s0", head: Head | None = None, idle: bool = False) -> Hand:
    return Hand(GateSession(session), at, head, idle)


# -- handing by subject


def test_s061_1_subjects_are_digits_the_gate_parsed() -> None:
    assert subjects(VERIFY) == (842, 900)
    assert subjects(PRS) == (3,)
    assert subjects(Finding("VETOED", REPO, "#2 #7", True)) == (2, 7)
    assert subjects(INCIDENT) is None  # tier 1: its fingerprint
    # a detail with any other word names no subjects: SPEC_UNSPLIT names a spec
    assert subjects(Finding("ISSUES", "docs/specs/001-a.md", "SPEC_UNSPLIT S-001 Fix #9 (docs)", True)) is None
    assert subjects(Finding("LAND_DUE", "#5", "Deploy: the land window is open", False)) is None


def test_s061_1_handed_json_round_trips_and_refuses_a_malformed_hand(checkout: Git) -> None:
    path = state_dir(checkout) / HANDED
    hands = {
        "PRS_OPEN #3": hand(head=Head(SHA, None), idle=True),
        "ISSUES VERIFY_DUE #842": hand(),
        item_key(INCIDENT): hand(NOW),
    }
    seed(checkout, hands)
    assert load_handed(path) == Handed(hands)
    assert json.loads(path.read_text())["PRS_OPEN #3"] == {
        "session": "s0",
        "at": BEFORE.isoformat(),
        "head": SHA,
        "rollup": None,
        "idle": True,
    }
    for bad in (
        {"PRS_OPEN #3": {"session": "s0", "at": NOW.isoformat(), "head": SHA}},  # a head without its rollup
        {"PRS_OPEN #3": {"session": "s0", "at": NOW.isoformat(), "idle": "yes"}},
        {"0123456789abcdef": {"session": "s0", "at": NOW.isoformat(), "idle": True}},  # a fingerprint is never idle
        {"PRS_OPEN #3": {"session": "s0", "at": NOW.isoformat(), "seen": 1}},
    ):
        path.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(ShipmillError, match="malformed"):
            load_handed(path)


# -- where it is read


@dataclass
class GraphQL:
    queries: list[str] = field(default_factory=list)

    def __call__(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        self.queries.append(query)
        assert dict(variables) == {"owner": "romamo", "name": "demo"}
        numbers = [int(n) for n in re.findall(r"i(\d+): issueOrPullRequest", query)]
        # #7 is a number GitHub no longer has
        nodes = {f"i{n}": None if n == 7 else {"updatedAt": "2026-10-01T10:00:00Z"} for n in numbers}
        return {"data": {"repository": nodes}}


def test_s061_7_issue_updated_at_is_one_graphql_query_per_100() -> None:
    graphql = GraphQL()
    found = issue_updates(REPO, range(1, 151), graphql)
    assert len(graphql.queries) == 2 and graphql.queries[0].count("issueOrPullRequest") == PAGE
    assert graphql.queries[1].count("issueOrPullRequest") == 50
    assert found[1] == dt.datetime(2026, 10, 1, 10, 0, tzinfo=dt.UTC) and 7 not in found
    assert issue_updates(REPO, [], graphql) == {} and len(graphql.queries) == 2
    assert "... on Issue { updatedAt }" in issue_query([842])


# -- dropping a hand


def test_1447_the_change_check_reads_when_needs_decision_last_came_off() -> None:
    def off(name: str, at: str) -> dict[str, Any]:
        return {"createdAt": at, "label": {"name": name}}

    events = [
        off("needs-decision", "2026-10-27T08:00:00Z"),
        off("needs-decision", "2026-10-27T08:30:00Z"),
        off("other", "2026-10-27T08:45:00Z"),
    ]
    found = changed(graphql_answer(pulls=[pull(3), {**pull(4), "unlabelled": {"nodes": events}}]))
    at = dt.datetime(2026, 10, 27, 8, 30, tzinfo=dt.UTC)
    assert {n: p.answered for n, p in found.pulls.items()} == {3: None, 4: at}
    assert "unlabelled: timelineItems(itemTypes: [UNLABELED_EVENT]" in change_query(["pulls"])


def test_1447_the_change_check_reads_which_open_pull_requests_are_labelled_needs_decision() -> None:
    labelled = {**pull(4), "labels": {"nodes": [{"name": "needs-decision"}]}}
    found = changed(graphql_answer(pulls=[pull(3), labelled]))
    assert {n: p.asked for n, p in found.pulls.items()} == {3: False, 4: True}
