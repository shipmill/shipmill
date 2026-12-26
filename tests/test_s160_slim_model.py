"""Spec 160 part 3e-4 (#2960): the slimmed model (S-160-18), the reads that leave no comment out
of an item's thread, the item cache's read judging the App's own texts by its login (D-62), and
the REST binding of a reading (#3033 review F-3)"""

from __future__ import annotations

import ast
import dataclasses
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from shipmill import label_waits, model
from shipmill.domain.items import item_text
from shipmill.errors import ReleaseError
from shipmill.forge import item_facts, watch_reads
from shipmill.forge.reads import GitHubReads
from shipmill.state import triage

from . import test_s160_issue_depends as waits
from . import test_s160_pr_depends as pulls
from . import threads
from . import watch_out as watch
from .test_s158_triage_facts import BOT, QUESTION, REPO, T0, issue, said
from .text_rules import label_kept

MODEL = Path(__file__).resolve().parents[1] / "src" / "shipmill" / "model.py"
GONE = (
    "CommentMark",
    "TriageVerdict",
    "RevisitLine",
    "CheckMark",
    "DecisionNote",
    "HandOff",
    "RelayMark",
    "RevertMark",
    "DependsLines",
)
# A comment's native facts, whether it is shipmill's own (the texts table's `shipmill` column,
# D-62), its markers and malformed lines, and the asks a question names (#3514)
REMARK_FIELDS = ("author", "at", "agent", "id", "edited", "marks", "malformed", "asks")
PAYLOADS = ("goal", "upgrade", "depends", "check", "builds", "evidence")


# -- S-160-18: the model holds markers, never a kind's payload -------------------------------------


def test_s160_18_remark_has_its_native_fields_and_its_markers_alone() -> None:
    assert tuple(f.name for f in dataclasses.fields(model.Remark)) == REMARK_FIELDS


def test_s160_18_item_facts_has_its_body_and_no_payload_of_a_kind() -> None:
    names = {f.name for f in dataclasses.fields(model.ItemFacts)}
    assert "body" in names and not names & set(PAYLOADS)


def test_s160_18_the_payload_types_are_gone_from_the_model() -> None:
    for name in GONE:
        assert not hasattr(model, name), name
    tree = ast.parse(MODEL.read_text(encoding="utf-8"))
    defined = {node.name for node in ast.walk(tree) if isinstance(node, (ast.ClassDef, ast.FunctionDef))}
    assigned = {
        target.id
        for node in ast.walk(tree)
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
        if isinstance(target, ast.Name)
    }
    assert not (defined | assigned) & set(GONE)


def test_s160_18_a_remark_reads_its_kind_from_its_opening_marker() -> None:
    app = model.Author(BOT, model.Association.NONE, True)
    remark = threads.remark(threads.waits_on("o/r#5", repo="o/r"), app, T0, repo="o/r")
    found = remark.opening
    assert found is not None and found.kind == "waits-on" and found.spot is not None and found.spot.head
    assert model.Remark(model.Author("amy", model.Association.OWNER), T0).opening is None


# -- #2960: no item's state is read from part of its thread ----------------------------------------


def capped(node: dict[str, Any], more: bool) -> dict[str, Any]:
    """node as a read of its newest comments gives it, with whether it left older ones out"""
    return {**node, "comments": {**node["comments"], "pageInfo": {"hasPreviousPage": more}}}


def test_2960_the_guard_fails_a_reader_handed_a_thread_no_read_completed() -> None:
    node = capped(issue(said("Looks right")), True)
    reads: list[Callable[[], object]] = [
        lambda: item_facts.issue_facts(node, REPO, bot_login=BOT),
        lambda: triage.pull_depends(node, REPO, BOT),
        lambda: item_facts.own_waits(node, REPO, BOT),
        lambda: item_text.body_depends(node, REPO, BOT),
    ]
    for read in reads:
        with pytest.raises(ReleaseError, match="o/r#7: its read holds only its newest comments"):
            read()
    whole = capped(issue(said("Looks right")), False)
    assert item_facts.issue_facts(whole, REPO, bot_login=BOT).ref == model.ItemRef("o/r", 7)


def test_2960_the_reads_of_an_items_thread_ask_whether_it_holds_more() -> None:
    assert "pageInfo { hasPreviousPage startCursor }" in triage.PULL_DEPENDS
    assert "pageInfo { hasPreviousPage startCursor }" in item_facts.PULL_FACTS


class Forge:
    """A stand-in GraphQL runner for GitHubReads: an issue whose read gives its newest comments
    and their pageInfo, and the older page its cursor names"""

    def __init__(self, node: dict[str, Any], split: int) -> None:
        nodes = node["comments"]["nodes"]
        newest = {"pageInfo": {"hasPreviousPage": True, "startCursor": "c2"}, "nodes": nodes[split:]}
        self.first = {**node, "__typename": "Issue", "state": "OPEN", "stateReason": None, "comments": newest}
        self.older = {"pageInfo": {"hasPreviousPage": False, "startCursor": "c1"}, "nodes": nodes[:split]}
        self.queries: list[str] = []

    def __call__(self, query: str, variables: Any) -> dict[str, Any]:
        self.queries.append(query)
        found = {"comments": self.older} if 'before: "c2"' in query else self.first
        return {"data": {"repository": {"issueOrPullRequest": found}}}


def pasted(login: Callable[[], str | None]) -> model.ItemFacts:
    """An issue's facts as the item cache's read gives them: the App's comment among the older
    comments it pages back to, and a person's comment pasting the agent marker among the newest"""
    node = issue(said(threads.waits_on("o/r#5", repo="o/r")), said(threads.waits_on("o/r#6", repo="o/r"), "amy"))
    forge = Forge(node, 1)
    facts = GitHubReads(forge, bot_login=login).item(model.ItemRef("o/r", 7))
    assert len(forge.queries) == 2 and "pageInfo { hasPreviousPage startCursor }" in forge.queries[0]
    return facts


def test_2960_the_item_caches_read_pages_an_items_comments_back() -> None:
    facts = pasted(lambda: BOT)
    assert [r.author.login for r in facts.comments] == [BOT, "amy", BOT]  # the App's, amy's, the readings


def test_2960_the_item_caches_read_judges_the_apps_texts_by_its_login() -> None:
    """D-62: where the App is set only its text is shipmill's own; with no login a text carrying
    the agent marker is, whoever wrote it"""
    assert [r.agent for r in pasted(lambda: BOT).comments[:2]] == [True, False]
    assert [r.agent for r in pasted(lambda: None).comments[:2]] == [True, True]


# -- #3033 review F-3: a REST read binds a reading by its update time alone ------------------------


def rest_row(login: str, body: str, number: int, created: str, updated: str) -> str:
    association, kind = ("NONE", "Bot") if login == BOT else ("OWNER", "User")
    return json.dumps([login, association, body, number, created, updated, kind])


def test_f3_a_rest_comment_updated_since_its_reading_reads_unread_and_answers_nothing() -> None:
    """REST's updated_at moves on any edit of a comment: a reading bound to an earlier edit time
    (GraphQL's lastEditedAt, as `readings record` writes it) binds no more, so the reply reads
    unread and the question still waits (fails closed); bound at the update time, it answers"""
    asked, replied, edited, updated = (f"2026-12-15T09:0{m}:00Z" for m in (0, 5, 6, 9))

    def rows(stamp: str) -> str:
        reading = threads.reading(2, stamp, repo="o/r", own=True)
        return "\n".join(
            [
                rest_row(BOT, QUESTION, 1, asked, asked),
                rest_row("amy", "Go with the first", 2, replied, updated),
                rest_row(BOT, reading, 3, replied, replied),
            ]
        )

    stale = watch_reads.rest_comments(rows(edited), BOT)
    assert stale[1].read is None and "nothing answers it" in str(label_kept(stale, BOT))
    bound = watch_reads.rest_comments(rows(updated), BOT)
    assert bound[1].read is not None and label_kept(bound, BOT) is None


# -- #2960: a long thread in a bulk read is paged back, the other items read as before ------------


def noise(count: int) -> list[dict[str, Any]]:
    """count comments of a person's chatter, newer than any record"""
    return [
        {
            "databaseId": 900 + i,
            "body": f"+1 ({i})",
            "createdAt": "2026-01-03T00:00:00Z",
            "lastEditedAt": None,
            "author": {"__typename": "User", "login": "eve"},
            "authorAssociation": "NONE",
        }
        for i in range(count)
    ]


def windowed(item: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """item as a bulk read gives it when THREAD_WINDOW+1 newer comments bury its own, and the
    older page complete_thread reads back"""
    newest = {"pageInfo": {"hasPreviousPage": True, "startCursor": "c2"}, "nodes": noise(item_facts.THREAD_WINDOW + 1)}
    older = {"pageInfo": {"hasPreviousPage": False, "startCursor": "c1"}, "nodes": item["comments"]["nodes"]}
    return {**item, "comments": newest}, older


def older_answer(older: dict[str, Any]) -> dict[str, Any]:
    return {"data": {"repository": {"issueOrPullRequest": {"comments": older}}}}


def test_2960_the_watchs_pull_request_read_pages_a_long_thread_back() -> None:
    long, older = windowed(pulls.read(pulls.node(8, body="Adds it."), "#12"))
    nodes = {"n7": pulls.node(7), "n8": long}
    asked: list[list[str]] = []

    def run(cmd: list[str]) -> str:
        asked.append(cmd)
        if cmd[1:3] == ["pr", "list"]:
            return json.dumps([pulls.watch_pr(7), pulls.watch_pr(8)])
        query = next(a for a in cmd if a.startswith("query="))
        if 'before: "c2"' in query:
            assert "number: 8)" in query
            return json.dumps(older_answer(older))
        return json.dumps({"data": {"repository": nodes}})

    prs = watch.listed_prs("o/r", pulls.BOT, False, run)
    assert {p["number"]: p["depends"] for p in prs} == {7: [], 8: ["o/r#12"]}
    assert len(asked) == 3  # the list, the chunk, #8's older page alone


def test_2960_the_doctors_text_wait_read_pages_a_long_thread_back() -> None:
    long, older = windowed(waits.issue("Needs it.", comments=(waits.refused_wait("x/y#8"),)))
    answer: dict[str, Any] = {
        "data": {
            "repository": {
                "nameWithOwner": "o/r",
                "waits": {
                    "totalCount": 2,
                    "nodes": [
                        {**long, "number": 4, "blockedBy": {"nodes": []}},
                        {**waits.issue("Needs that."), "number": 5, "blockedBy": {"nodes": []}},
                    ],
                },
                "blockedIssues": {"totalCount": 0, "nodes": []},
                "blockedPulls": {"totalCount": 0, "nodes": []},
            }
        }
    }
    queries: list[str] = []

    def graphql(query: str, variables: Any) -> dict[str, Any]:
        queries.append(query)
        assert "number: 4)" in query and variables == {"owner": "o", "name": "r"}
        return older_answer(older)

    label_waits.complete(answer, graphql)
    found = label_waits.parse(answer)
    assert [(w.number, w.named) for w in found.waits] == [(4, (model.ItemRef("x/y", 8),)), (5, ())]
    assert len(queries) == 1
