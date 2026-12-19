"""#2455: a closed issue labelled needs-decision reads NEEDS_DECISION or DECIDED, as an open one
does, not VERIFY_CLOSED: its question about a check the session couldn't run waits on the
maintainer, so no session takes it up every tick"""

from __future__ import annotations

import datetime as dt
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from . import questions, threads

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
BOT = "shipmill-o[bot]"
CHECK = "## Problem\n\nIt breaks.\n\n## Check\n\n`tool run` prints ok on production"
OPENED = "2026-12-01T09:00:00Z"
CLOSED_AT = "2026-12-07T10:00:00Z"
DECIDED = questions.decided("triage-verdict", dt.datetime(2026, 12, 1, 10, 0, tzinfo=dt.UTC), "close this", to="amy")


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    spec = importlib.util.spec_from_file_location("closed_needs_decision_triage_state", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


def author(login: str) -> dict[str, str]:
    """GraphQL's author: a Bot's login comes without "[bot]" """
    if login.endswith("[bot]"):
        return {"__typename": "Bot", "login": login.removesuffix("[bot]")}
    return {"__typename": "User", "login": login}


def comment(body: str, by: str = "amy", association: str = "OWNER", at: str = "2026-12-08T08:00:00Z") -> dict[str, Any]:
    return {"body": body, "createdAt": at, "author": author(by), "authorAssociation": association}


def asked(ts: ModuleType) -> dict[str, Any]:
    """The bot's needs-decision question about the check, posted after the close"""
    body = questions.question(
        "The check needs production.", ("Leave it open", "Close it unchecked"), to="amy", zone="triage-verdict"
    )
    return comment(body, by=BOT, association="NONE", at="2026-12-08T07:31:00Z")


def closed(
    *comments: dict[str, Any],
    labels: tuple[str, ...] = ("needs-decision",),
    by: str = "amy",
    association: str = "OWNER",
    number: int = 2349,
) -> dict[str, Any]:
    """A closed issue with a ## Check that a merged pull request closed (D-76), as the closed
    issues' read returns it: the App's readings comment reads its body check=yes, the ## Check
    section alone counting for nothing (has_check, spec 160), and each person's comment as a
    session reads it (threads.read_typed, spec 160 section 3)"""
    node = {
        "number": number,
        "title": f"issue {number}",
        "stateReason": "COMPLETED",
        "body": CHECK,
        "createdAt": OPENED,
        "lastEditedAt": None,
        "author": author(by),
        "authorAssociation": association,
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": n} for n in labels]},
        "comments": {"nodes": list(comments)},
        "refs": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []},
        "timelineItems": {
            "nodes": [
                {
                    "createdAt": CLOSED_AT,
                    "actor": author("amy"),
                    "closer": {"__typename": "PullRequest", "number": 2364, "merged": True},
                }
            ]
        },
    }
    read = threads.read_body(threads.read_typed(node, BOT), BOT, check="yes")
    read["comments"]["nodes"][0]["databaseId"] = 9007  # the body's readings comment, apart from the comments'
    return read


def rows(ts: ModuleType, *issues: dict[str, Any], vetoable: tuple[dict[str, Any], ...] = (), **kw: Any) -> list[Any]:
    data = {"vetoable": {"nodes": list(vetoable)}, "closed": {"nodes": list(issues)}}
    found: list[Any] = ts.closed_rows(data, 20, "release-blocker", "incident", BOT, **kw)
    return found


def line(state: str, note: str, number: int = 2349) -> dict[str, Any]:
    return {"number": number, "state": state, "title": f"issue {number}", "note": note, "closed": True}


def test_2455_a_closed_issue_whose_question_waits_reads_needs_decision(ts: ModuleType) -> None:
    assert rows(ts, closed(asked(ts))) == [line("NEEDS_DECISION", "waits on a reply")]


def test_2455_a_closed_issue_labelled_with_no_question_reads_needs_decision(ts: ModuleType) -> None:
    assert rows(ts, closed()) == [line("NEEDS_DECISION", "labelled, no question")]


def test_2455_a_closed_issue_s_label_reads_case_blind(ts: ModuleType) -> None:
    """Spec 151: a label compares case-blind, as GitHub compares it and as the open path's gated
    and reading_due read it, so Needs-Decision on a closed issue reads as needs-decision does"""
    assert rows(ts, closed(asked(ts), labels=("Needs-Decision",))) == [line("NEEDS_DECISION", "waits on a reply")]
    upstream = closed(asked(ts), labels=("Upstream", "needs-decision"))
    upstream["timelineItems"]["nodes"][0]["closer"] = None
    assert rows(ts, upstream) == []


def test_2455_a_trusted_reply_to_a_closed_issue_s_question_reads_decided(ts: ModuleType) -> None:
    reply = comment("leave it open: I check it and close it by hand")
    assert rows(ts, closed(asked(ts), reply)) == [line("DECIDED", "answered by @amy")]


def test_2455_a_trusted_reply_no_reading_covers_yet_reads_unread_on_a_closed_issue(ts: ModuleType) -> None:
    """S-160-21 on the closed path: the maintainer's reply to the question that no session has
    read yet may be the answer, so the closed issue reads UNREAD, an agent's row, as an open one
    does, not NEEDS_DECISION, which waits on the maintainer who already answered; once the
    reading is recorded it reads DECIDED"""
    reply = comment("close it unchecked") | {"databaseId": 4242}  # one no reading covers yet
    found = rows(ts, closed(asked(ts), reply), repo=("acme", "web"))
    assert [(r["number"], r["state"], r.get("closed")) for r in found] == [(2349, "UNREAD", True)]
    read = comment("close it unchecked")
    assert rows(ts, closed(asked(ts), read), repo=("acme", "web")) == [line("DECIDED", "answered by @amy")]


def test_2455_a_closed_issue_labelled_needs_decision_reads_its_comments_back_to_its_readings(
    ts: ModuleType,
) -> None:
    """A closed issue labelled needs-decision is read back to its readings comment whatever its
    close reason or body, so the reading of the reply to its question is read: else its last
    comments, full and without it, leave the read reply unread or unanswered every tick"""
    later = [comment(f"note {i}", at=f"2026-12-0{i + 1}T08:00:00Z") for i in range(ts.CLOSED_COMMENTS_CAP)]
    for reason in ("NOT_PLANNED", "COMPLETED"):
        issue = {
            "stateReason": reason,
            "body": "a body\n<!-- shipmill:agent -->",  # shipmill's body: no `read check=yes` to read back to
            "labels": {"nodes": [{"name": "needs-decision"}]},
            "comments": {"nodes": later},
        }
        assert ts.reading_due(issue)
        assert not ts.reading_due({**issue, "labels": {"nodes": [{"name": "needs-decision"}, {"name": "upstream"}]}})
    plain = {"stateReason": "NOT_PLANNED", "body": "a body", "labels": {"nodes": []}, "comments": {"nodes": later}}
    assert not ts.reading_due(plain)


def test_2455_an_outsider_s_or_an_agent_s_reply_never_decides_a_closed_issue(ts: ModuleType) -> None:
    outsider = comment("close it unchecked", by="eve", association="CONTRIBUTOR")
    agent = comment("close it unchecked\n<!-- shipmill:agent -->")
    for reply in (outsider, agent):
        assert rows(ts, closed(asked(ts), reply)) == [line("NEEDS_DECISION", "waits on a reply")]


def test_2455_a_closed_issue_without_the_label_still_reads_verify_closed(ts: ModuleType) -> None:
    assert rows(ts, closed(asked(ts), labels=())) == [
        {"number": 2349, "state": "VERIFY_CLOSED", "title": "issue 2349", "note": "closed by #2364: run its ## Check"}
    ]


def test_2455_an_untrusted_author_s_closed_issue_gains_no_decision_row_with_trusted_only(ts: ModuleType) -> None:
    issue = closed(asked(ts), by="eve", association="CONTRIBUTOR")
    assert rows(ts, issue, trusted_only=True) == [
        {"number": 2349, "state": "VERIFY_CLOSED", "title": "issue 2349", "note": "closed by #2364: run its ## Check"}
    ]
    assert rows(ts, issue) == [line("NEEDS_DECISION", "waits on a reply")]
    # the closed issues' query asks for each one's author, so --trusted-only can read it
    fields = ts.QUERY.split("closed: issues(states: CLOSED, first: $closed")[1].split("comments(")[0]
    assert "author { __typename login } authorAssociation" in fields


def test_2455_a_closed_upstream_report_never_reads_a_decision(ts: ModuleType) -> None:
    """As gated reads UPSTREAM before the needs-decision label (spec 038), a closed upstream
    report reads as before, never DECIDED, a tier 4 hand of the coordinator's report"""
    reply = comment("1")
    for comments in ((asked(ts),), (asked(ts), reply)):
        issue = closed(*comments, labels=("upstream", "needs-decision"))
        issue["timelineItems"]["nodes"][0]["closer"] = None
        assert rows(ts, issue) == []


def test_2455_a_closed_issue_both_vetoed_and_asked_gets_one_row(ts: ModuleType) -> None:
    veto = comment("Veto: keep it open")
    issue = closed(asked(ts), labels=("needs-decision", "decided"))
    # the session read amy's comment as a veto (spec 160 section 1), so it reads VETOED, not unread
    vetoable = {"number": 2349, "title": "issue 2349", "comments": {"nodes": [comment(DECIDED, by=BOT), veto]}}
    vetoable = threads.read_typed(vetoable, BOT)
    assert rows(ts, issue, vetoable=(vetoable,)) == [line("NEEDS_DECISION", "waits on a reply")]
    # a vetoed one without the needs-decision label still reads VETOED alone
    plain = closed(labels=("decided",))
    assert rows(ts, plain, vetoable=(vetoable,)) == [line("VETOED", "closed, vetoed by @amy")]
