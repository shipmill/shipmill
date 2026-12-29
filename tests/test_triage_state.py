"""The github-issue-triage skill's classification, without gh or the network"""

import datetime as dt
import functools
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import item_rules
from shipmill.commands import state_triage
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import closed_rules, item_text, triage_patch, triage_rows, triage_text
from shipmill.domain.marks import verdicts as verdict_marks
from shipmill.forge import graphql_pages, item_facts, repo_reads, triage_facts, triage_queries
from shipmill.model import ItemRef
from shipmill.state import triage as triage_state
from shipmill.store import triage_snapshot

from . import items, questions, threads, triage_rules, verdicts
from .given import some
from .in_process import gh_answering, triage_run
from .moved_commands import help_of
from .triage_out import as_lines

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
REPO = ("o", "r")
MAINTAINER = {"author": {"__typename": "User", "login": "ana"}, "authorAssociation": "MEMBER"}
APP = {"author": {"__typename": "Bot", "login": "shipmill-app"}, "authorAssociation": "NONE"}


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    return triage_state


def waits(ref: str) -> str:
    """The hold `shipmill wait` posts: its waits-on pair naming ref (owner/repo#N), the one hold
    source of a comment (S-160-23)"""
    return threads.waits_on(ref, "it waits there", repo="o/r")


def issue(*comments: tuple[str, str], labels: tuple[str, ...] = (), body: str = "") -> dict[str, Any]:
    """Comments as (createdAt, body), oldest first, as GitHub returns them, by a member: a
    postpone counts only from a trusted author (D-16, #1766)"""
    return {
        "number": 7,
        "body": body,
        "labels": {"nodes": [{"name": n} for n in labels]},
        "comments": {"nodes": [{"createdAt": at, "body": body, **MAINTAINER} for at, body in comments]},
        "timelineItems": {"nodes": []},
    }


def tag(name: str, date: str) -> dict[str, Any]:
    return {"name": name, "target": {"tagger": {"date": date}}}


def classify(item: dict[str, Any], stable: tuple[Any, str] | None = None) -> str:
    state: str = triage_rules.classify_open(item, "Triage:", "postponed", {}, stable, REPO)[0]
    return state


def test_the_latest_triage_verdict_wins() -> None:
    item = issue(
        ("2026-09-01T10:00:00Z", verdicts.verdict("clarify", ", which flag?")),
        ("2026-09-02T10:00:00Z", verdicts.verdict("implement")),
    )
    assert classify(item) == "NEEDS_PR"


def test_an_old_implement_verdict_does_not_outlive_a_newer_one() -> None:
    item = issue(
        ("2026-09-01T10:00:00Z", verdicts.verdict("implement")),
        ("2026-09-02T10:00:00Z", verdicts.verdict("clarify", ", the reporter's repro fails on main")),
    )
    assert classify(item) == "TRIAGED"


def test_postponed_before_the_stable_tag_is_revisited() -> None:
    item = issue(("2026-09-01T10:00:00Z", verdicts.verdict("postponed")), labels=("postponed",))
    stable = triage_rules.latest_stable([tag("v1.2.0", "2026-09-10T10:00:00Z")])
    assert classify(item, stable) == "REVISIT"


def test_a_re_decision_after_the_stable_tag_clears_revisit() -> None:
    item = issue(
        ("2026-09-01T10:00:00Z", verdicts.verdict("postponed")),
        ("2026-09-20T10:00:00Z", verdicts.verdict("postponed", " again, still out of scope")),
        labels=("postponed",),
    )
    stable = triage_rules.latest_stable([tag("v1.2.0", "2026-09-10T10:00:00Z")])
    assert classify(item, stable) == "POSTPONED"


def test_a_tag_with_an_offset_compares_by_instant_not_by_text() -> None:
    # 12:00+03:00 is 09:00Z, before the 10:00Z verdict; as text "12:00" sorts after "10:00"
    item = issue(("2026-09-10T10:00:00Z", verdicts.verdict("postponed")), labels=("postponed",))
    stable = triage_rules.latest_stable([tag("v1.2.0", "2026-09-10T12:00:00+03:00")])
    assert classify(item, stable) == "POSTPONED"


def test_the_latest_stable_tag_is_picked_by_instant() -> None:
    tags = [tag("v1.2.0", "2026-09-10T12:00:00+03:00"), tag("v1.1.0", "2026-09-10T10:00:00Z")]
    assert some(triage_rules.latest_stable(tags))[1] == "v1.1.0"


def test_a_time_without_a_timezone_fails() -> None:
    with pytest.raises(ShipmillError, match="without a timezone"):
        item_facts.timestamp("2026-09-10T10:00:00")


# Paging (#19): the fetch takes its GraphQL runner as a parameter, so these serve recorded
# pages by query and cursor instead of calling gh


class FakeGitHub:
    """A runner serving canned ``repository`` pages, keyed by (query name, issue, cursor)"""

    def __init__(self, ts: ModuleType, pages: dict[tuple[str, int | None, str | None], dict[str, Any]]) -> None:
        names = ("QUERY", "OPEN_PAGE", "COMMENTS_PAGE", "TIMELINE_PAGE", "REFS_PAGE", "TAGS_PAGE")
        self.names = {getattr(triage_queries, n): n for n in names}
        self.pages = pages
        self.calls: list[tuple[str, int | None, str | None]] = []

    def __call__(self, query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        number, cursor = variables.get("number"), variables.get("cursor")
        assert number is None or isinstance(number, int)
        assert cursor is None or isinstance(cursor, str)
        key = (self.names[query], number, cursor)
        self.calls.append(key)
        return {"data": {"repository": self.pages[key]}}


def forward(nodes: list[dict[str, Any]], cursor: str | None = None) -> dict[str, Any]:
    return {"pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor}, "nodes": nodes}


def backward(nodes: list[dict[str, Any]], cursor: str | None = None) -> dict[str, Any]:
    return {"pageInfo": {"hasPreviousPage": cursor is not None, "startCursor": cursor}, "nodes": nodes}


def open_issue(
    number: int,
    comments: list[dict[str, Any]] | None = None,
    labels: tuple[str, ...] = (),
    timeline: dict[str, Any] | None = None,
    more_labels: bool = False,
) -> dict[str, Any]:
    # a verdict given with no author is a maintainer's, as comment() writes it
    comments = [{**comment(c["body"]), **c} for c in comments or []]
    return {
        "number": number,
        "title": f"issue {number}",
        "body": "",
        "labels": {"pageInfo": {"hasNextPage": more_labels}, "nodes": [{"name": n} for n in labels]},
        "comments": {"nodes": comments or []},
        "timelineItems": timeline or forward([]),
    }


def comment(body: str, at: str = "2026-09-01T10:00:00Z") -> dict[str, Any]:
    """A comment with no author, save a triage comment, a maintainer's: a verdict counts by its author"""
    return {"body": body, "createdAt": at, **(MAINTAINER if verdict_marks.is_verdict(body) else {})}


def chatter(count: int) -> list[dict[str, Any]]:
    return [comment(f"+1 ({i})", f"2026-09-02T{i // 60:02d}:{i % 60:02d}:00Z") for i in range(count)]


def mention(pr: int, state: str = "OPEN") -> dict[str, Any]:
    """A same-repo PR that mentions the issue without closing it"""
    return {
        "willCloseTarget": False,
        "isCrossRepository": False,
        "source": {"number": pr, "state": state, "title": "Refactor", "body": "Touches the same code"},
    }


def first_page(
    open_nodes: list[dict[str, Any]],
    open_next: str | None = None,
    tags: dict[str, Any] | None = None,
    closed_nodes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "open": forward(open_nodes, open_next),
        "tags": tags or backward([]),
        "closed": {"nodes": closed_nodes or []},
        "vetoable": forward([]),  # the closed issues labelled decided (spec 030)
    }


def test_under_the_caps_it_is_one_query(ts: ModuleType) -> None:
    gh = FakeGitHub(ts, {("QUERY", None, None): first_page([open_issue(1, chatter(item_facts.COMMENTS_CAP - 1))])})
    triage_rules.fetch("o/r", 20, run=gh)
    assert gh.calls == [("QUERY", None, None)]


def test_open_issues_past_the_first_100_are_classified(ts: ModuleType) -> None:
    gh = FakeGitHub(
        ts,
        {
            ("QUERY", None, None): first_page(
                [open_issue(200, [comment(verdicts.verdict("clarify"))])], open_next="o1"
            ),
            ("OPEN_PAGE", None, "o1"): {"open": forward([open_issue(1)])},
        },
    )
    data = triage_rules.fetch("o/r", 20, run=gh)
    assert [i["number"] for i in data["open"]["nodes"]] == [200, 1]
    assert classify(data["open"]["nodes"][1]) == "NEW"


def test_a_verdict_and_hold_older_than_50_comments_are_read(ts: ModuleType) -> None:
    held = {
        **comment(waits("other/lib#5"), "2026-08-01T10:00:00Z"),
        **MAINTAINER,
    }
    newest = chatter(item_facts.COMMENTS_CAP)
    gh = FakeGitHub(
        ts,
        {
            ("QUERY", None, None): first_page([open_issue(7, newest)]),
            ("COMMENTS_PAGE", 7, None): {"issue": {"comments": backward(newest[-2:], "c1")}},
            ("COMMENTS_PAGE", 7, "c1"): {"issue": {"comments": backward([held, *newest[:-2]])}},
        },
    )
    item = triage_rules.fetch("o/r", 20, run=gh)["open"]["nodes"][0]
    assert item["comments"]["nodes"] == [held, *newest]
    assert triage_text.upstream_refs(item, REPO, None) == [("other", "lib", 5)]
    states = {("other", "lib", 5): "OPEN"}
    assert triage_rules.classify_open(item, "Triage:", "postponed", states, None, REPO)[0] == "BLOCKED"


def test_a_hold_on_a_spec_pr_lifts_only_when_it_merges() -> None:
    item = issue(
        ("2026-09-01T10:00:00Z", verdicts.verdict("feature", ", the spec is o/r#60")),
        ("2026-09-01T10:01:00Z", waits("o/r#60")),
    )
    ref = ("o", "r", 60)
    assert triage_text.upstream_refs(item, REPO, None) == [ref]
    # issueOrPullRequest answers for a PR's number as for an issue's: they share one sequence
    for node, state in (
        ({"__typename": "PullRequest", "state": "OPEN"}, "BLOCKED"),
        ({"__typename": "PullRequest", "state": "CLOSED"}, "SPEC_REFUSED"),
        ({"__typename": "PullRequest", "state": "MERGED"}, "UNBLOCKED"),
        ({"__typename": "Issue", "state": "CLOSED"}, "UNBLOCKED"),
        ({"__typename": "Issue", "state": "CLOSED", "stateReason": "NOT_PLANNED"}, "UNBLOCKED"),
    ):
        states = {ref: item_rules.ref_state(node)}
        assert triage_rules.classify_open(item, "Triage:", "postponed", states, None, REPO)[0] == state, node


def test_a_plain_hash_number_waited_on_holds_until_it_closes() -> None:
    item = issue(("2026-09-01T10:00:00Z", verdicts.verdict("clarify")), ("2026-09-01T10:01:00Z", waits("o/r#12")))
    assert triage_text.upstream_refs(item, REPO, None) == [("o", "r", 12)]
    for state, expected in (("OPEN", "BLOCKED"), ("CLOSED", "UNBLOCKED")):
        assert (
            triage_rules.classify_open(item, "Triage:", "postponed", {("o", "r", 12): state}, None, REPO)[0] == expected
        )


def test_1005_a_hold_naming_the_issue_itself_holds_nothing() -> None:
    # #125 never waits on itself, in any spelling; prose names nothing
    item = {
        **issue(
            ("2026-09-01T10:00:00Z", verdicts.verdict("feature", ", the spec is #130")),
            ("2026-09-01T10:01:00Z", waits("o/r#130")),
            ("2026-09-02T10:00:00Z", "#126 and #116 keep waiting on #125 either way."),
            ("2026-09-03T10:00:00Z", waits("O/R#125")),
        ),
        "number": 125,
    }
    assert triage_text.upstream_refs(item, REPO, None) == [("o", "r", 130)]
    for state, expected in (("OPEN", "BLOCKED"), ("MERGED", "UNBLOCKED")):
        states = {("o", "r", 130): state, ("o", "r", 125): "OPEN"}
        assert triage_rules.classify_open(item, "Triage:", "postponed", states, None, REPO) == (
            expected,
            f"o/r#130:{state.lower()}",
        )
    # the same number in another repo is another item: it still holds
    other = {**issue(("2026-09-01T10:00:00Z", waits("other/lib#125"))), "number": 125}
    assert triage_text.upstream_refs(other, REPO, None) == [("other", "lib", 125)]


REFUSED_SPEC = {("o", "r", 60): "CLOSED_UNMERGED"}
FEATURE = ("2026-09-01T10:00:00Z", verdicts.verdict("feature", ", the spec is o/r#60"))
FEATURE_HOLD = ("2026-09-01T10:01:00Z", waits("o/r#60"))


def test_a_refused_spec_pr_asks_for_a_new_decision() -> None:
    item = issue(FEATURE, FEATURE_HOLD, ("2026-09-03T10:00:00Z", "The spec PR was closed: wrong layer"))
    state, note = triage_rules.classify_open(item, "Triage:", "postponed", REFUSED_SPEC, None, REPO)
    assert (state, note) == ("SPEC_REFUSED", "o/r#60:closed_unmerged")
    assert "SPEC_REFUSED" in triage_rows.ACTION


def test_a_newer_verdict_settles_a_refused_spec_pr() -> None:
    postponed = issue(FEATURE, ("2026-09-04T10:00:00Z", verdicts.verdict("postponed", " to v2")), labels=("postponed",))
    assert triage_rules.classify_open(postponed, "Triage:", "postponed", REFUSED_SPEC, None, REPO)[0] == "POSTPONED"
    revised = issue(
        FEATURE,
        FEATURE_HOLD,
        ("2026-09-04T10:00:00Z", verdicts.verdict("feature", ", revised")),
        ("2026-09-04T10:01:00Z", waits("o/r#70")),
    )
    for state, expected in (("OPEN", "BLOCKED"), ("MERGED", "UNBLOCKED")):
        states = {**REFUSED_SPEC, ("o", "r", 70): state}
        assert triage_rules.classify_open(revised, "Triage:", "postponed", states, None, REPO) == (
            expected,
            f"o/r#70:{state.lower()}",
        )


def test_a_pr_linked_after_50_cross_references_is_in_progress(ts: ModuleType) -> None:
    timeline = forward([mention(100 + i) for i in range(50)], "t1")
    closing = {"willCloseTarget": True, "isCrossRepository": False, "source": {"number": 99, "state": "OPEN"}}
    gh = FakeGitHub(
        ts,
        {
            ("QUERY", None, None): first_page(
                [open_issue(7, [comment(verdicts.verdict("implement"))], timeline=timeline)]
            ),
            ("TIMELINE_PAGE", 7, "t1"): {"issue": {"timelineItems": forward([closing])}},
        },
    )
    item = triage_rules.fetch("o/r", 20, run=gh)["open"]["nodes"][0]
    assert classify(item) == "IN_PROGRESS"


def test_a_merged_pr_past_50_references_clears_a_hand_close(ts: ModuleType) -> None:
    closed = {
        "number": 8,
        "title": "issue 8",
        "stateReason": "COMPLETED",
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": []},
        "comments": {"nodes": []},
        "refs": forward([mention(100 + i) for i in range(50)], "r1"),
        "timelineItems": {"nodes": [{"closer": None}]},
    }
    gh = FakeGitHub(
        ts,
        {
            ("QUERY", None, None): first_page([], closed_nodes=[closed]),
            ("REFS_PAGE", 8, "r1"): {"issue": {"refs": forward([mention(99, "MERGED")])}},
        },
    )
    item = triage_rules.fetch("o/r", 20, run=gh)["closed"]["nodes"][0]
    assert closed_rules.classify_closed(item, "release-blocker") is None


def hand_closed(*labels: str, reason: str = "COMPLETED") -> dict[str, Any]:
    """A closed issue with no closer and no merged PR mentioning it, like #81's rollback drill"""
    return {
        "number": 81,
        "title": "Rollback drill",
        "stateReason": reason,
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": n} for n in labels]},
        "comments": {"nodes": []},
        "refs": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []},
        "timelineItems": {"nodes": [{"closer": None}]},
    }


def test_an_incident_closed_by_hand_is_not_a_suspect_close() -> None:
    assert closed_rules.classify_closed(hand_closed("incident"), "release-blocker") is None
    assert closed_rules.classify_closed(hand_closed("bug", "incident"), "release-blocker", "incident") is None
    verdict = closed_rules.classify_closed(hand_closed("bug"), "release-blocker")
    assert verdict == ("SUSPECT_CLOSE", "closed as completed by hand, and no merged PR mentions it")


def test_s175_28_a_proposal_the_release_workflow_closed_is_no_suspect_close() -> None:
    """S-175-28, #3057: #2969, closed by the land run's close-proposal step"""
    workflow = {"__typename": "Bot", "login": "github-actions"}  # as GraphQL spells it

    def read(label: str, actor: dict[str, str] | None) -> tuple[str, str] | None:
        event = {"closer": None, "createdAt": "2026-12-16T10:00:00Z", "actor": actor}
        issue = hand_closed(label) | {"timelineItems": {"nodes": [event]}}
        return closed_rules.classify_closed(issue, "release-blocker")

    assert read("shipmill-proposal", workflow) is None
    for label, actor in (
        ("bug", workflow),
        ("shipmill-proposal", {"__typename": "User", "login": "github-actions"}),
        ("shipmill-proposal", {"__typename": "User", "login": "amy"}),
        ("shipmill-proposal", None),
    ):
        assert some(read(label, actor))[0] == "SUSPECT_CLOSE", (label, actor)


def test_the_incident_label_comes_from_the_flag() -> None:
    assert closed_rules.classify_closed(hand_closed("outage"), "release-blocker", "outage") is None
    assert (
        some(closed_rules.classify_closed(hand_closed("incident"), "release-blocker", "outage"))[0] == "SUSPECT_CLOSE"
    )


def commit_closed(*refs: dict[str, Any]) -> dict[str, Any]:
    """#424 closed by a commit naming it mid-line, like romamo/treaty#424's b3e999f (#363)"""
    closer = {"__typename": "Commit", "abbreviatedOid": "b3e999f", "message": "Recorded as D-14. Closes #424."}
    return {
        "number": 424,
        "title": "A confirmation",
        "stateReason": "COMPLETED",
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": []},
        "refs": forward(list(refs)),
        "timelineItems": {"nodes": [{"closer": closer}]},
    }


def pr_ref(state: str, body: str, will_close: bool = False, cross: bool = False) -> dict[str, Any]:
    return {
        "willCloseTarget": will_close,
        "isCrossRepository": cross,
        "source": {"number": 425, "state": state, "title": "Record D-14", "body": body},
    }


def test_a_merged_pr_closing_the_issue_clears_a_mid_line_commit_closer() -> None:
    # spec 160 (#2960): GitHub's closing reference clears it, a keyword's text in the body does not
    assert closed_rules.classify_closed(commit_closed(pr_ref("MERGED", "", will_close=True)), "release-blocker") is None
    assert (
        closed_rules.classify_closed(commit_closed(pr_ref("MERGED", "Why.\n\nCloses #424")), "release-blocker")
        is not None
    )


def test_a_mid_line_commit_closer_without_a_merged_closing_pr_stays_suspect() -> None:
    suspect = ("SUSPECT_CLOSE", "commit b3e999f names #424 only mid-line")
    for refs in (
        (),
        (pr_ref("MERGED", "Touches the same code, see #424"),),  # mentions, doesn't close
        (pr_ref("OPEN", "Closes #424"),),  # not merged
        (pr_ref("CLOSED", "Closes #424", will_close=True),),  # closed unmerged
        (pr_ref("MERGED", "Closes #424", cross=True),),  # another repo's #424
    ):
        assert closed_rules.classify_closed(commit_closed(*refs), "release-blocker") == suspect, refs


@pytest.mark.parametrize(
    "body",
    [
        'It quotes the bug ("... Closes #12.") mid-line',
        "`Closes #12` in backticks at the start of a line",
        "Notes:\n```\nFixes #12\n```",
        "~~~\nresolves #12\n~~~",
    ],
)
def test_416_a_quoted_closing_keyword_links_nothing(body: str) -> None:
    pr = {"number": 8, "state": "MERGED", "title": "a change (not `fixes #12`)", "body": body}
    assert not item_text.covers_part(pr, 12, None)
    item = issue(("2026-09-01T10:00:00Z", verdicts.verdict("implement")))
    item["number"] = 12
    item["timelineItems"] = {"nodes": [{"willCloseTarget": False, "isCrossRepository": False, "source": pr}]}
    assert item_rules.linked_prs(item, None) == []
    assert classify(item) == "NEEDS_PR"  # never DONE_NOT_CLOSED over a PR that only quotes it


@pytest.mark.parametrize(
    ("title", "body"),
    [
        ("a change", "Why.\n\nFixes #12"),
        ("a change", "- Closes #12"),
        ("a change", "  * resolves: #12"),
        ("Fix the thing (fixes #12)", ""),
        ("a change", "```\nnot this\n```\nFixes #12"),  # after the fence closes
    ],
)
def test_s160_a_closing_keywords_text_links_nothing_githubs_reference_does(title: str, body: str) -> None:
    pr = {"number": 8, "state": "MERGED", "title": title, "body": body}
    item = issue(("2026-09-01T10:00:00Z", verdicts.verdict("implement")))
    item["number"] = 12
    item["timelineItems"] = {"nodes": [{"willCloseTarget": False, "isCrossRepository": False, "source": pr}]}
    assert item_rules.linked_prs(item, None) == []  # spec 160: GitHub's closing reference alone links it
    assert classify(item) == "NEEDS_PR"
    item["timelineItems"]["nodes"][0]["willCloseTarget"] = True
    assert item_rules.linked_prs(item, None) == [(8, "MERGED", True)]
    assert classify(item) == "DONE_NOT_CLOSED"


BOT = "shipmill-app[bot]"
REVERTED = threads.reverted(8, 30, "Reopened: #8, which closed this, is being reverted in #30.")


def reopened(author: dict[str, Any] | None, verdict: str = verdicts.verdict("implement")) -> dict[str, Any]:
    """#12, which merged #8 closed and `shipmill revert open` reopened, with its marker comment"""
    item = issue(("2026-09-01T10:00:00Z", verdict))
    item["number"] = 12
    item["comments"]["nodes"].append({"createdAt": "2026-09-05T10:00:00Z", "body": REVERTED, "author": author})
    pr = {"number": 8, "state": "MERGED", "title": "a change", "body": "Fixes #12"}
    item["timelineItems"] = {"nodes": [{"willCloseTarget": True, "isCrossRepository": False, "source": pr}]}
    return item


def read_reopened(item: dict[str, Any], revert: str | None) -> tuple[str, str]:
    states = {} if revert is None else {("o", "r", 30): revert}
    found: tuple[str, str] = triage_rules.classify_open(item, "Triage:", "postponed", states, None, REPO, BOT)
    return found


# proves: S-079-13
@pytest.mark.parametrize(
    ("revert", "expected"),
    [
        ("OPEN", ("BLOCKED", "revert #30 of #8 open")),
        ("MERGED", ("NEEDS_PR", "#8:reverted")),
        ("CLOSED_UNMERGED", ("DONE_NOT_CLOSED", "#8:merged")),
    ],
)
def test_s079_13_an_issue_a_revert_reopened_reads_as_work_again(revert: str, expected: tuple[str, str]) -> None:
    bot = {"login": "shipmill-app", "__typename": "Bot"}  # GraphQL spells a Bot's login without [bot]
    item = reopened(bot)
    assert item_rules.reverts(item, BOT) == {8: 30}
    assert read_reopened(item, revert) == expected


# proves: S-079-13
@pytest.mark.parametrize(
    ("revert", "expected"),
    [("OPEN", ("BLOCKED", "revert #30 of #8 open")), ("MERGED", ("NEEDS_PR", "#8:reverted"))],
)
def test_s079_13_a_revert_titled_after_a_closing_title_is_no_work_on_the_issue(
    revert: str, expected: tuple[str, str]
) -> None:
    # #8 linked by "Fix #12" in its title, so its revert, titled Revert "<title>", links too
    item = reopened({"login": "shipmill-app", "__typename": "Bot"})
    item["timelineItems"]["nodes"][0]["source"].update(title="Fix #12 flag", body="")
    pr = {"number": 30, "state": revert, "title": 'Revert "Fix #12 flag"', "body": "Reverts #8"}
    item["timelineItems"]["nodes"].append({"willCloseTarget": False, "isCrossRepository": False, "source": pr})
    assert read_reopened(item, revert) == expected


def test_s079_13_a_merged_revert_leaves_a_triaged_issue_s_other_state() -> None:
    item = reopened({"login": "shipmill-app", "__typename": "Bot"}, verdicts.verdict("clarify", ", which flag?"))
    assert read_reopened(item, "MERGED") == ("TRIAGED", "#8:reverted")


# proves: S-079-13
@pytest.mark.parametrize(
    "author",
    [{"login": "mallory", "__typename": "User"}, {"login": "octocat", "__typename": "User"}, None],
)
@pytest.mark.parametrize("revert", ["OPEN", "MERGED", None])
def test_s079_13_the_marker_by_anyone_else_changes_nothing(author: dict[str, Any] | None, revert: str | None) -> None:
    item = reopened(author)
    assert item_rules.reverts(item, BOT) == {}
    assert read_reopened(item, revert) == ("DONE_NOT_CLOSED", "#8:merged")


# proves: S-079-13
def test_s079_13_without_bot_login_the_marker_counts_for_nothing() -> None:
    item = reopened({"login": "shipmill-app", "__typename": "Bot"})
    assert item_rules.reverts(item, None) == {}
    states = {("o", "r", 30): "OPEN"}
    assert triage_rules.classify_open(item, "Triage:", "postponed", states, None, REPO) == (
        "DONE_NOT_CLOSED",
        "#8:merged",
    )


def test_s079_13_a_marker_quoted_below_the_first_line_counts_for_nothing() -> None:
    item = reopened({"login": "shipmill-app", "__typename": "Bot"})
    item["comments"]["nodes"][-1]["body"] = f"As the bot said:\n{REVERTED}"
    assert read_reopened(item, "OPEN") == ("DONE_NOT_CLOSED", "#8:merged")


CHECKED = "Mention the maintainer only when they have to act.\n\nDepends on o/r#13\n\n## Check\n\nRun it.\n"
CHECK_FAILED = threads.check_failed("The check still mentions the maintainer.")


def merged_parent(child: str, closed: str | None = None) -> dict[str, Any]:
    """#771's shape (#1492): merged #8 closes #12, which has a ## Check, a Depends on line
    naming its child #13, the App's check-failed comment after the merge, and #13 itself"""
    item = issue(("2026-11-01T10:00:00Z", verdicts.verdict("implement")), body=CHECKED)
    item["number"] = 12
    item["comments"]["nodes"].append(
        {"createdAt": "2026-11-23T09:00:00Z", "body": CHECK_FAILED, "author": {"login": "shipmill-app"}}
    )
    pr = {"number": 8, "state": "MERGED", "title": "a change", "body": "Fixes #12"}
    item["timelineItems"] = {"nodes": [{"willCloseTarget": True, "isCrossRepository": False, "source": pr}]}
    node = {"number": 13, "state": child, "closedAt": closed, "repository": {"nameWithOwner": "o/r"}}
    item["subIssues"] = {"nodes": [node]}
    return threads.read_body(item, BOT, check="yes")  # its ## Check read (spec 160)


def test_1492_a_merged_closer_leaves_an_issue_with_an_open_child_blocked() -> None:
    states = {("o", "r", 13): "OPEN"}
    found = triage_rules.classify_open(merged_parent("OPEN"), "Triage:", "postponed", states, None, REPO, BOT)
    assert found == ("BLOCKED", "children 0/1 closed o/r#13:open(child)")


def test_1492_its_check_is_due_once_the_child_closes() -> None:
    item = merged_parent("CLOSED", "2026-11-23T12:00:00Z")
    found = triage_rules.classify_open(item, "Triage:", "postponed", {("o", "r", 13): "CLOSED"}, None, REPO, BOT)
    assert found == ("VERIFY_DUE", "children 1/1 closed o/r#13:closed(child): run its ## Check")


def test_1492_a_merged_closer_with_every_hold_closed_still_reads_done_not_closed() -> None:
    item = issue(("2026-11-01T10:00:00Z", verdicts.verdict("implement")), body="Depends on o/r#13\n")
    item["number"] = 12
    pr = {"number": 8, "state": "MERGED", "title": "a change", "body": "Fixes #12"}
    item["timelineItems"] = {"nodes": [{"willCloseTarget": True, "isCrossRepository": False, "source": pr}]}
    for hold in ("CLOSED", "NOT_PLANNED"):
        states = {("o", "r", 13): hold}
        found = triage_rules.classify_open(item, "Triage:", "postponed", states, None, REPO, BOT)
        assert found == ("DONE_NOT_CLOSED", "#8:merged")


HELD = ("2026-10-19T10:00:00Z", waits("o/r#337"))
REDECIDED = ("2026-11-23T10:19:00Z", verdicts.verdict("postponed", ". Keep it on hold, waiting on the maintainer."))
CLOSED_337 = {("o", "r", 337): "2026-11-19T10:00:00Z"}


def by_app(item: dict[str, Any]) -> dict[str, Any]:
    """D-62: each agent-signed comment of item written by the App the --bot-login names, as a
    waits-on pair counts only from it"""
    for c in item["comments"]["nodes"]:
        if "<!-- shipmill:agent -->" in c["body"]:
            c.update(APP)
    return item


def read_held(item: dict[str, Any], closes: dict[Any, str]) -> tuple[str, str]:
    item = by_app(item)
    states = {("o", "r", 337): "CLOSED"}
    found: tuple[str, str] = triage_rules.classify_open(item, "Triage:", "postponed", states, None, REPO, BOT, closes)
    return found


@pytest.mark.parametrize(
    ("labels", "expected"),
    [
        (("blocked",), ("BLOCKED", "labelled blocked")),
        (("postponed",), ("POSTPONED", "")),
        ((), ("TRIAGED", "")),
    ],
)
def test_1493_a_hold_closed_before_the_newest_triage_comment_holds_nothing(
    labels: tuple[str, ...], expected: tuple[str, str]
) -> None:
    # #338's shape: its hold on #337 closed, then a newer triage comment decided it again
    assert read_held(issue(HELD, REDECIDED, labels=labels), CLOSED_337) == expected


def test_1493_a_hold_closed_after_the_newest_triage_comment_still_unblocks() -> None:
    assert read_held(issue(HELD, labels=("blocked",)), CLOSED_337) == ("UNBLOCKED", "o/r#337:closed")
    # a close time nobody read keeps today's reading
    assert read_held(issue(HELD, REDECIDED, labels=("blocked",)), {}) == ("UNBLOCKED", "o/r#337:closed")


def test_1493_a_spec_merged_after_the_triage_comment_unblocks_its_feature_issue() -> None:
    item = by_app(
        issue(("2026-11-01T10:00:00Z", verdicts.verdict("feature")), ("2026-11-01T10:00:00Z", waits("o/r#40")))
    )
    states, closes = {("o", "r", 40): "MERGED"}, {("o", "r", 40): "2026-11-05T10:00:00Z"}
    found = triage_rules.classify_open(item, "Triage:", "postponed", states, None, REPO, BOT, closes)
    assert found == ("UNBLOCKED", "o/r#40:merged")


def test_1493_a_hold_the_newest_triage_comment_names_still_unblocks() -> None:
    # the spec PR merged a minute before the comment naming it was posted: that comment took
    # nothing up, it put the hold on, so the issue still reads UNBLOCKED
    item = by_app(
        issue(("2026-11-01T10:00:00Z", verdicts.verdict("feature")), ("2026-11-01T10:00:00Z", waits("o/r#40")))
    )
    states, closes = {("o", "r", 40): "MERGED"}, {("o", "r", 40): "2026-11-01T09:59:00Z"}
    found = triage_rules.classify_open(item, "Triage:", "postponed", states, None, REPO, BOT, closes)
    assert found == ("UNBLOCKED", "o/r#40:merged")


def test_1493_children_closed_before_the_newest_triage_comment_still_count() -> None:
    item = issue(("2026-11-01T10:00:00Z", verdicts.verdict("implement")), REDECIDED)
    node = {"number": 13, "state": "CLOSED", "closedAt": "2026-11-05T10:00:00Z", "repository": {"nameWithOwner": "o/r"}}
    item["subIssues"] = {"nodes": [node]}
    found = triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT, {})
    assert found == ("UNBLOCKED", "children 1/1 closed o/r#13:closed(child)")


SPEC_HELD = ("2026-11-01T10:00:00Z", verdicts.verdict("feature", ". On hold: the build waits on #21, the spec PR."))
BUILD_DUE = ("2026-11-03T10:00:00Z", verdicts.verdict("implement", ". The spec merged, so the build is what's left."))
SPEC_MERGED = {("o", "r", 21): "MERGED"}, {("o", "r", 21): "2026-11-02T10:00:00Z"}


def spec_built(spec: str, *builds: int, author: dict[str, Any] = MAINTAINER) -> dict[str, Any]:
    """#2127's shape (#2248): #12 has a ## Check, a feature verdict held it on its spec PR #21
    (body ``spec``, which also builds part of #12), #21 merged, a newer implement verdict, and
    each of ``builds`` a merged build PR shipmill opened with the `item part_of=#12` pair (spec
    160 E1: a `Part of` line links nothing)"""
    item = issue(SPEC_HELD, BUILD_DUE, body="Serve it.\n\n## Check\n\nRun it.\n")
    item["number"] = 12
    item = threads.read_body(item, BOT, check="yes")  # its ## Check read (spec 160)
    spec_pull = {"number": 21, "state": "MERGED", "title": "Spec 099", "body": spec, "mergedAt": "2026-11-02T10:00:00Z"}
    pulls = [{**spec_pull, **author}]
    pulls += [
        {
            "number": n,
            "state": "MERGED",
            "title": "Build",
            "body": items.part("#12"),
            "mergedAt": "2026-11-05T10:00:00Z",
        }
        for n in builds
    ]
    item["timelineItems"] = {
        "nodes": [{"willCloseTarget": False, "isCrossRepository": False, "source": p} for p in pulls]
    }
    return item


@pytest.mark.parametrize(
    "spec",
    [
        pytest.param(items.body("Spec for #12", spec_for="#12", part_of="#12"), id="spec-for"),
        pytest.param(items.body("Spec for o/r#12", spec_for="o/r#12", part_of="#12"), id="own-repo"),
    ],
)
def test_2248_a_merged_spec_pr_is_no_build_of_an_issue_with_a_check(spec: str) -> None:
    states, closes = SPEC_MERGED
    found = triage_rules.classify_open(
        spec_built(spec, author=APP), "Triage:", "postponed", states, None, REPO, BOT, closes
    )
    assert found == ("NEEDS_PR", "#21:merged(part)")
    built = triage_rules.classify_open(
        spec_built(spec, 22, author=APP), "Triage:", "postponed", states, None, REPO, BOT, closes
    )
    assert built == ("VERIFY_DUE", "#21:merged(part) #22:merged(part): run its ## Check")
    # a member's spec pull request: its `Part of` line is a person's, and links nothing (spec 160)
    found = triage_rules.classify_open(spec_built(spec, 22), "Triage:", "postponed", states, None, REPO, BOT, closes)
    assert found == ("VERIFY_DUE", "#22:merged(part): run its ## Check")


@pytest.mark.parametrize(
    "spec",
    [
        pytest.param(items.body("Spec for #13", spec_for="#13", part_of="#12"), id="another-issue"),
        pytest.param(items.body("Spec for other/repo#12", spec_for="other/repo#12", part_of="#12"), id="another-repo"),
    ],
)
def test_2248_a_spec_line_elsewhere_keeps_the_pr_the_issue_s_own_work(spec: str) -> None:
    states, closes = SPEC_MERGED
    found = triage_rules.classify_open(
        spec_built(spec, author=APP), "Triage:", "postponed", states, None, REPO, BOT, closes
    )
    assert found == ("VERIFY_DUE", "#21:merged(part): run its ## Check")


def test_s160_23_a_persons_spec_and_part_of_lines_link_nothing() -> None:
    states, closes = SPEC_MERGED
    found = triage_rules.classify_open(
        spec_built("Spec for #12\n\nPart of #12"), "Triage:", "postponed", states, None, REPO, BOT, closes
    )
    assert found == ("NEEDS_PR", "")


FEATURED = ("2026-11-01T10:00:00Z", verdicts.verdict("feature", " The spec comes first.", serves=("G-1",)))


def spec_pr_item(*prs: dict[str, Any], comments: tuple[tuple[str, str], ...] = (FEATURED,)) -> dict[str, Any]:
    """Issue #7 with ``comments`` and no hold sentence, cross-referenced by each of ``prs``"""
    item = issue(*comments)
    item["timelineItems"] = {
        "nodes": [
            {
                "willCloseTarget": False,
                "isCrossRepository": pr.get("cross", False),
                "source": {k: v for k, v in pr.items() if k != "cross"},
            }
            for pr in prs
        ]
    }
    return item


def spec_pr(
    number: int,
    state: str,
    body: str = items.spec_pull("#7"),
    closed: str | None = None,
    author: dict[str, Any] = MAINTAINER,
) -> dict[str, Any]:
    return {"number": number, "state": state, "title": "Spec 099", "body": body, "closedAt": closed, **author}


OUTSIDER = {"author": {"__typename": "User", "login": "mallory"}, "authorAssociation": "NONE"}
IMPLEMENT = ("2026-11-01T10:00:00Z", verdicts.verdict("implement"))


# #2478: an outsider's item moves no trusted issue's state, save a fixing PR (decided at notify)
@pytest.mark.parametrize(
    "pr",
    [
        pytest.param(spec_pr(21, "OPEN", author=OUTSIDER), id="open"),
        pytest.param(spec_pr(21, "CLOSED", closed="2026-11-02T10:00:00Z", author=OUTSIDER), id="closed-unmerged"),
    ],
)
def test_2478_an_outsider_s_spec_pr_holds_nothing(pr: dict[str, Any]) -> None:
    item = spec_pr_item(pr, comments=(IMPLEMENT,))
    assert triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT) == ("NEEDS_PR", "")


def test_2478_the_bot_login_s_spec_pr_holds_its_issue() -> None:
    app = {"author": {"__typename": "Bot", "login": "shipmill-app"}, "authorAssociation": "NONE"}
    item = spec_pr_item(spec_pr(21, "OPEN", author=app), comments=(IMPLEMENT,))
    assert triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT) == ("BLOCKED", "o/r#21:open")
    assert triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO) == ("NEEDS_PR", "")


@pytest.mark.parametrize(
    ("author", "expected"),
    [
        pytest.param(OUTSIDER, ("NEEDS_PR", ""), id="outsider"),
        pytest.param(MAINTAINER, ("NEEDS_PR", ""), id="member"),  # D-62: a person's pasted pair holds nothing
        pytest.param(APP, ("BLOCKED", "o/r#50:open"), id="the App"),
    ],
)
def test_2478_a_hold_sentence_counts_only_from_a_trusted_author(
    author: dict[str, Any], expected: tuple[str, str]
) -> None:
    item = issue(IMPLEMENT)
    item["comments"]["nodes"].append({"createdAt": "2026-11-02T10:00:00Z", "body": waits("o/r#50"), **author})
    states = {("o", "r", 50): "OPEN"}
    assert triage_rules.classify_open(item, "Triage:", "postponed", states, None, REPO, BOT) == expected


@pytest.mark.parametrize(
    ("author", "expected"),
    [
        pytest.param(OUTSIDER, ("NEEDS_PR", ""), id="outsider"),
        pytest.param(MAINTAINER, ("NEEDS_PR", ""), id="member"),  # D-62: a person's pasted pair holds nothing
        pytest.param(APP, ("BLOCKED", "o/r#50:open"), id="the App"),
    ],
)
def test_2478_an_agent_marked_hold_counts_only_from_a_trusted_author(
    author: dict[str, Any], expected: tuple[str, str]
) -> None:
    item = issue(IMPLEMENT)
    said = waits("o/r#50")
    item["comments"]["nodes"].append({"createdAt": "2026-11-02T10:00:00Z", "body": said, **author})
    states = {("o", "r", 50): "OPEN"}
    found = triage_rules.classify_open(item, "Triage:", "postponed", states, None, REPO, BOT, issues=frozenset(states))
    assert found == expected


def test_2478_an_outsider_s_fixing_pr_still_reads_in_progress() -> None:
    pr = {"number": 31, "state": "OPEN", "title": "A fix", "body": "Fixes #7", "isDraft": False, **OUTSIDER}
    item = issue(IMPLEMENT)
    item["timelineItems"] = {"nodes": [{"willCloseTarget": True, "isCrossRepository": False, "source": pr}]}
    assert triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT) == ("IN_PROGRESS", "#31:open")


def test_2478_the_timeline_reads_each_cross_referenced_pr_s_author_association() -> None:
    assert "source { ... on PullRequest { number state title body mergedAt closedAt authorAssociation" in (
        item_facts.OPEN_TIMELINE
    )


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(items.spec_pull("#7"), id="plain"),
        pytest.param(items.spec_pull("o/r#7", "Part of #7"), id="own-repo-and-part-of"),
    ],
)
def test_s126_13_an_open_spec_pr_holds_its_triaged_issue_with_no_hold_sentence(body: str) -> None:
    found = triage_rules.classify_open(
        spec_pr_item(spec_pr(21, "OPEN", body)), "Triage:", "postponed", {}, None, REPO, BOT
    )
    assert found == ("BLOCKED", "o/r#21:open")


def test_s126_13_every_open_spec_pr_of_the_issue_holds_it() -> None:
    item = spec_pr_item(spec_pr(21, "OPEN"), spec_pr(23, "OPEN"))
    found = triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT)
    assert found == ("BLOCKED", "o/r#21:open o/r#23:open")


@pytest.mark.parametrize(
    "pr",
    [
        pytest.param({**spec_pr(21, "OPEN"), "cross": True}, id="another-repo-s-pr"),
        pytest.param(spec_pr(21, "OPEN", items.spec_pull("#8")), id="names-another-issue"),
        pytest.param(spec_pr(21, "OPEN", items.spec_pull("other/repo#7")), id="names-another-repo-s-issue"),
        pytest.param(spec_pr(21, "OPEN", "Spec for #7"), id="a-persons-line"),
    ],
)
def test_s126_13_a_pr_that_is_not_the_issue_s_spec_holds_nothing(pr: dict[str, Any]) -> None:
    found = triage_rules.classify_open(spec_pr_item(pr), "Triage:", "postponed", {}, None, REPO, BOT)
    assert found == ("TRIAGED", "")


def test_s126_13_an_untriaged_issue_is_not_held_by_its_spec_pr() -> None:
    item = spec_pr_item(spec_pr(21, "OPEN"), comments=())
    assert triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT) == ("NEW", "")


def test_s126_13_a_hold_sentence_naming_the_spec_pr_spells_the_same_hold() -> None:
    said = ("2026-11-01T10:00:00Z", verdicts.verdict("feature", ". On hold: the build waits on #21, the spec PR."))
    item = spec_pr_item(spec_pr(21, "OPEN"), comments=(said,))
    assert triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT) == ("BLOCKED", "o/r#21:open")


def test_s126_13_a_spec_pr_merged_after_the_newest_verdict_unblocks_the_build() -> None:
    item = spec_pr_item(spec_pr(21, "MERGED", closed="2026-11-02T10:00:00Z"))
    found = triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT)
    assert found == ("UNBLOCKED", "o/r#21:merged")
    built = ("2026-11-03T10:00:00Z", verdicts.verdict("implement", ". The spec merged."))
    redecided = spec_pr_item(spec_pr(21, "MERGED", closed="2026-11-02T10:00:00Z"), comments=(FEATURED, built))
    assert triage_rules.classify_open(redecided, "Triage:", "postponed", {}, None, REPO, BOT) == ("NEEDS_PR", "")


def test_s126_14_a_spec_pr_closed_unmerged_reads_spec_refused_until_a_newer_verdict() -> None:
    refused = spec_pr(21, "CLOSED", closed="2026-11-02T10:00:00Z")
    found = triage_rules.classify_open(spec_pr_item(dict(refused)), "Triage:", "postponed", {}, None, REPO, BOT)
    assert found == ("SPEC_REFUSED", "o/r#21:closed_unmerged")
    # a note that is no triage comment decides nothing
    noted = (FEATURED, ("2026-11-03T10:00:00Z", "The spec PR was closed: wrong layer"))
    item = spec_pr_item(dict(refused), comments=noted)
    assert triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT)[0] == "SPEC_REFUSED"
    # a triage comment after its close decides again: the issue reads by that verdict
    redecided = (FEATURED, ("2026-11-03T10:00:00Z", verdicts.verdict("implement", ". Build it without a spec.")))
    item = spec_pr_item(dict(refused), comments=redecided)
    assert triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT) == ("NEEDS_PR", "")


def test_s126_14_a_verdict_naming_a_spec_pr_refused_before_it_decides_again() -> None:
    # the hold sentence is display: the newest verdict came after the close, so it holds nothing
    said = ("2026-11-03T10:00:00Z", verdicts.verdict("implement", ". The spec PR #21 was refused; build it as is."))
    item = spec_pr_item(spec_pr(21, "CLOSED", closed="2026-11-02T10:00:00Z"), comments=(FEATURED, said))
    assert triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT) == ("NEEDS_PR", "")


def test_416_github_s_link_still_links_and_a_mid_line_part_of_does_not() -> None:
    # a cross-repo or full-URL closer reaches triage as GitHub's willCloseTarget; "part of #12"
    # quoted mid-line links nothing since #1678, as a mid-line closing keyword doesn't
    linked = {"number": 8, "state": "MERGED", "title": "x", "body": "Fixes https://github.com/o/r/issues/12"}
    part = {"number": 9, "state": "OPEN", "title": "x", "body": "This is part of #12, the parser"}
    item = issue()
    item["number"] = 12
    item["timelineItems"] = {
        "nodes": [
            {"willCloseTarget": True, "isCrossRepository": False, "source": linked},
            {"willCloseTarget": False, "isCrossRepository": False, "source": part},
        ]
    }
    assert item_rules.linked_prs(item, None) == [(8, "MERGED", True)]


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("Part of #12", id="own line"),
        pytest.param("Serves it\n\n- Part of #12\n- Kind: fix", id="bullet"),
        pytest.param("  * part of: #12", id="star bullet with colon"),
    ],
)
def test_1678_part_of_links_by_the_item_pair_alone(body: str) -> None:
    # spec 160 E1: shipmill's own body by its `item part_of=` pair, never a line, nor its title
    assert item_text.covers_part({"title": "Part of #12", "body": items.body(body)}, 12, None) is False
    assert item_text.covers_part({"title": "x", "body": body}, 12, None) is False
    assert item_text.covers_part({"title": "x", "body": items.part("#12", body)}, 12, None) is True
    assert item_text.covers_part({"title": "x", "body": items.part("#120", body)}, 12, None) is False


def test_416_a_pr_body_quoting_the_closer_leaves_a_mid_line_commit_close_suspect() -> None:
    suspect = ("SUSPECT_CLOSE", "commit b3e999f names #424 only mid-line")
    refs = pr_ref("MERGED", 'Quotes the commit ("Recorded as D-14. Closes #424.")')
    assert closed_rules.classify_closed(commit_closed(refs), "release-blocker") == suspect


def test_more_than_100_labels_is_bad_input(ts: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    gh = FakeGitHub(ts, {("QUERY", None, None): first_page([open_issue(7, more_labels=True)])})
    with pytest.raises(ShipmillError) as exc:
        triage_rules.fetch("o/r", 20, run=gh)
    assert "#7 has more than 100 labels" in str(exc.value)


def test_tags_are_paged_back_to_the_newest_stable_tag_and_no_further(ts: ModuleType) -> None:
    dev = [tag(f"v1.3.0.dev{i}", f"2026-09-2{i}T10:00:00Z") for i in range(5)]
    postponed = open_issue(7, [{**comment(verdicts.verdict("postponed")), **MAINTAINER}], labels=("postponed",))
    gh = FakeGitHub(
        ts,
        {
            ("QUERY", None, None): first_page([postponed], tags=backward(dev, "g1")),
            ("TAGS_PAGE", None, "g1"): {"tags": backward([tag("v1.2.0", "2026-09-10T10:00:00Z")], "g2")},
        },
    )
    data = triage_rules.fetch("o/r", 20, run=gh)
    assert gh.calls[-1] == ("TAGS_PAGE", None, "g1")
    stable = triage_rules.latest_stable(data["tags"]["nodes"])
    assert some(stable)[1] == "v1.2.0"
    assert classify(data["open"]["nodes"][0], stable) == "REVISIT"


def test_a_cursor_that_does_not_advance_fails(ts: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    gh = FakeGitHub(
        ts,
        {
            ("QUERY", None, None): first_page([open_issue(2)], open_next="o1"),
            ("OPEN_PAGE", None, "o1"): {"open": forward([open_issue(1)], "o1")},
        },
    )
    with pytest.raises(ShipmillError) as exc:
        triage_rules.fetch("o/r", 20, run=gh)
    assert "did not advance" in str(exc.value)


def test_graphql_errors_fail(capsys: pytest.CaptureFixture[str]) -> None:
    def run(query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        return {"data": None, "errors": [{"message": "Resource limits for this query exceeded."}]}

    with pytest.raises(ShipmillError) as exc:
        triage_rules.fetch("o/r", 20, run=run)
    assert "Resource limits" in str(exc.value)


# Back-off (#24): GitHub rejects a costly page with one RESOURCE_LIMITS_EXCEEDED error per
# node it dropped; the fetch asks again at half the size, down to MIN_PAGE


def rejected(nodes: int) -> dict[str, Any]:
    error = {"type": "RESOURCE_LIMITS_EXCEEDED", "message": "Resource limits for this query exceeded."}
    return {"data": {"repository": None}, "errors": [dict(error) for _ in range(nodes)]}


class HeavyGitHub:
    """A repo with ``count`` open issues that rejects any open-issue page bigger than
    ``limit`` (``first_limit`` for the first query). A cursor is the index of the next
    issue, so it holds across page sizes, as GitHub's do"""

    def __init__(self, ts: ModuleType, count: int, limit: int, first_limit: int | None = None) -> None:
        self.names = {triage_queries.QUERY: "QUERY", triage_queries.OPEN_PAGE: "OPEN_PAGE"}
        self.issues = [open_issue(n) for n in range(count, 0, -1)]
        self.limits = {"QUERY": limit if first_limit is None else first_limit, "OPEN_PAGE": limit}
        self.calls: list[tuple[str, int]] = []

    def __call__(self, query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        name, size = self.names[query], variables["size"]
        assert isinstance(size, int)
        self.calls.append((name, size))
        if size > self.limits[name]:
            return rejected(size)
        start = int(variables.get("cursor", 0))
        end = start + size
        page = forward(self.issues[start:end], str(end) if end < len(self.issues) else None)
        if name == "QUERY":
            first = {"open": page, "tags": backward([]), "closed": {"nodes": []}, "vetoable": forward([])}
            return {"data": {"repository": first}}
        return {"data": {"repository": {"open": page}}}


def test_a_rejected_first_query_is_asked_again_at_half_the_size(ts: ModuleType) -> None:
    gh = HeavyGitHub(ts, count=120, limit=15)
    data = triage_rules.fetch("o/r", 20, run=gh)
    assert [i["number"] for i in data["open"]["nodes"]] == list(range(120, 0, -1))
    assert {classify(i) for i in data["open"]["nodes"]} == {"NEW"}
    # 20, then 10 fits; later pages start at 10 instead of being rejected at 20 first
    assert gh.calls == [("QUERY", 20), ("QUERY", 10)] + [("OPEN_PAGE", 10)] * 11


def test_a_rejected_later_page_backs_off_from_its_cursor(ts: ModuleType) -> None:
    gh = HeavyGitHub(ts, count=50, limit=15, first_limit=100)
    data = triage_rules.fetch("o/r", 20, run=gh)
    assert [i["number"] for i in data["open"]["nodes"]] == list(range(50, 0, -1))
    assert gh.calls == [("QUERY", 20), ("OPEN_PAGE", 20)] + [("OPEN_PAGE", 10)] * 3


def test_a_page_rejected_at_the_floor_fails_with_one_line(ts: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    gh = HeavyGitHub(ts, count=120, limit=graphql_pages.MIN_PAGE - 1)
    with pytest.raises(ShipmillError) as exc:
        triage_rules.fetch("o/r", 20, run=gh)
    assert gh.calls == [("QUERY", 20), ("QUERY", 10)]
    assert str(exc.value).splitlines() == [
        "o/r: GitHub's resource limits rejected the first query (open issues, tags, recent closes) even at 10 per page"
    ]


def test_an_error_besides_resource_limits_is_not_retried(capsys: pytest.CaptureFixture[str]) -> None:
    calls: list[str] = []

    def run(query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        calls.append(query)
        response = rejected(2)
        response["errors"].append({"type": "NOT_FOUND", "message": "Could not resolve to a Repository"})
        return response

    with pytest.raises(ShipmillError) as exc:
        triage_rules.fetch("o/r", 20, run=run)
    assert len(calls) == 1
    assert "NOT_FOUND" in str(exc.value)


class BackwardGitHub:
    """Issue #7's comments and the repo's tags, both paged backwards by a cursor that is the
    index of the oldest item served, so it holds across sizes (as checked live on pypa/pip).
    A page asked with a cursor at more than ``limit`` is rejected, so the size shrinks
    mid-pagination"""

    def __init__(self, ts: ModuleType, comments: int, tags: int, limit: int) -> None:
        self.names = {
            triage_queries.QUERY: "QUERY",
            triage_queries.COMMENTS_PAGE: "COMMENTS_PAGE",
            repo_reads.TAGS_PAGE: "TAGS_PAGE",
        }
        self.comments = chatter(comments)
        # Only the oldest tag is stable, so the fetch pages back through all of them
        self.tags = [tag("v1.0.0", "2026-01-01T00:00:00Z")] + [
            tag(f"v1.0.1rc{i}", f"2026-02-{1 + i // 24:02d}T{i % 24:02d}:00:00Z") for i in range(tags - 1)
        ]
        self.cap, self.limit = item_facts.COMMENTS_CAP, limit
        self.calls: list[tuple[str, int]] = []

    def __call__(self, query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        name, cursor = self.names[query], variables.get("cursor")
        size = variables["size"]
        assert isinstance(size, int)
        self.calls.append((name, size))
        if name == "QUERY":
            # The first query holds the newest 50 comments and the newest 50 tags
            newest = backward(self.tags[-50:], str(len(self.tags) - 50))
            return {"data": {"repository": first_page([open_issue(7, self.comments[-self.cap :])], tags=newest)}}
        if cursor is not None and size > self.limit:
            return rejected(size)
        items = self.comments if name == "COMMENTS_PAGE" else self.tags
        end = len(items) if cursor is None else int(cursor)
        start = max(end - size, 0)
        page = backward(items[start:end], str(start) if start else None)
        if name == "COMMENTS_PAGE":
            return {"data": {"repository": {"issue": {"comments": page}}}}
        return {"data": {"repository": {"tags": page}}}


def test_backward_pages_back_off_mid_pagination(ts: ModuleType) -> None:
    gh = BackwardGitHub(ts, comments=180, tags=160, limit=30)
    data = triage_rules.fetch("o/r", 20, run=gh)
    assert data["open"]["nodes"][0]["comments"]["nodes"] == gh.comments
    assert data["tags"]["nodes"] == gh.tags
    assert some(triage_rules.latest_stable(data["tags"]["nodes"]))[1] == "v1.0.0"
    # Comments: the newest 100 fit; the 80 older are rejected at 100 and 50, then read at 25.
    # Tags: the first query held 50; the 110 older are read at 25 after the same back-off
    comments = [("COMMENTS_PAGE", 100), ("COMMENTS_PAGE", 100), ("COMMENTS_PAGE", 50)] + [("COMMENTS_PAGE", 25)] * 4
    tags = [("TAGS_PAGE", 100), ("TAGS_PAGE", 50)] + [("TAGS_PAGE", 25)] * 5
    assert gh.calls == [("QUERY", 20), *comments, *tags]


# Build issues split from a spec (#71): their holds are readings and pairs, never a "Depends on" line


def test_a_hold_comments_plain_number_holds_nothing() -> None:
    # #68, narrowed by spec 160 (#2960): no line of prose holds, a body's or a comment's
    comment = issue(("2026-09-01T10:00:00Z", "On hold: depends on the parser (#3)"))
    assert triage_text.upstream_refs(comment, ("o", "r"), None) == []


def test_s160_23_an_unfilled_dependency_line_holds_nothing() -> None:
    # spec 160 (#2960): specs.py split writes no Depends on line, and a person's line is prose:
    # a placeholder on it reads as nothing, never UNFILLED
    triaged = ("2026-09-01T10:00:00Z", verdicts.verdict("implement", ", a build issue of S-007"))
    item = issue(triaged, body="Depends on o/r#{B1}\nDepends on #3, #{B2}\n")
    states = {("o", "r", 3): "CLOSED"}
    assert triage_rules.classify_open(item, "Triage:", "postponed", states, None, ("o", "r"))[0] == "NEEDS_PR"


def depends_read(item: dict[str, Any], *refs: str) -> dict[str, Any]:
    """The issue with its body read (spec 160): the `read depends=` reading of a person's
    `Depends on` line, by the App"""
    return threads.read_body(item, BOT, repo="o/r", depends=tuple(ItemRef.parse(r, home="o/r") for r in refs))


def test_a_build_issue_is_blocked_until_its_dependency_closes() -> None:
    built = ("2026-09-01T10:00:00Z", verdicts.verdict("implement", ", a build issue of S-007"))
    item = depends_read(issue(built, body="Depends on #3\n"), "#3")
    for state, expected in (("OPEN", "BLOCKED"), ("CLOSED", "UNBLOCKED")):
        states = {("o", "r", 3): state}
        verdict = triage_rules.classify_open(item, "Triage:", "postponed", states, None, ("o", "r"), BOT)
        assert verdict == (expected, f"o/r#3:{state.lower()}")
        # spec 160 (#2960): the line alone holds nothing
        alone = issue(built, body="Depends on #3\n")
        assert triage_rules.classify_open(alone, "Triage:", "postponed", states, None, ("o", "r"), BOT)[0] == "NEEDS_PR"
    both = depends_read(
        issue(("2026-09-01T10:00:00Z", verdicts.verdict("implement")), body="Depends on #3\nDepends on other/lib#4\n"),
        "#3",
        "other/lib#4",
    )
    states = {("o", "r", 3): "CLOSED", ("other", "lib", 4): "OPEN"}
    assert triage_rules.classify_open(both, "Triage:", "postponed", states, None, ("o", "r"), BOT)[0] == "BLOCKED"


def test_an_untriaged_issue_reads_new_whatever_its_body_depends_on() -> None:
    # romamo/shipmill#49 says "Depends on #48." in its body and was never triaged: once #48
    # merged it read UNBLOCKED ("resume"), skipping the triage it is still owed
    item = issue(body="Depends on #48. The other session takes it once #48 lands.\n")
    for state in ("OPEN", "CLOSED", "MERGED"):
        verdict = triage_rules.classify_open(item, "Triage:", "postponed", {("o", "r", 48): state}, None, ("o", "r"))
        assert verdict[0] == "NEW", state


def test_a_dependency_closed_as_not_planned_unblocks_but_says_so() -> None:
    # Its code never landed: the issue is UNBLOCKED (decide again), and the note says why
    node = {"__typename": "Issue", "state": "CLOSED", "stateReason": "NOT_PLANNED"}
    assert item_rules.ref_state(node) == "NOT_PLANNED"
    assert item_rules.ref_state({**node, "stateReason": "COMPLETED"}) == "CLOSED"
    item = depends_read(
        issue(
            ("2026-09-01T10:00:00Z", verdicts.verdict("implement", ", a build issue of S-007")), body="Depends on #3\n"
        ),
        "#3",
    )
    states = {("o", "r", 3): item_rules.ref_state(node)}
    verdict = triage_rules.classify_open(item, "Triage:", "postponed", states, None, ("o", "r"), BOT)
    assert verdict == ("UNBLOCKED", "o/r#3:not_planned")


def test_a_stacked_pr_on_an_open_dependency_reads_in_progress() -> None:
    item = issue(body="Depends on #3\n")
    item["timelineItems"] = {"nodes": [{"willCloseTarget": True, "source": {"number": 8, "state": "OPEN"}}]}
    states = {("o", "r", 3): "OPEN"}
    assert triage_rules.classify_open(item, "Triage:", "postponed", states, None, ("o", "r"))[0] == "IN_PROGRESS"


def test_the_wip_limit_leaves_room_for_the_oldest_ready_issues() -> None:
    rows = [
        {"number": n, "state": s}
        for n, s in ((9, "NEEDS_PR"), (4, "UNBLOCKED"), (5, "IN_PROGRESS"), (6, "IN_PROGRESS"), (7, "BLOCKED"))
    ]
    assert triage_rows.wip_room(rows, 3) == {"wip": 3, "in_progress": 2, "room": 1, "ready": [4, 9]}
    assert triage_rows.wip_room(rows, 2)["room"] == 0
    assert triage_rows.wip_room(rows, 1)["room"] == 0


# -- #914 (D-67): the App's own draft is named, not read as IN_PROGRESS

BOT = "shipmill-app[bot]"


def linked(
    number: int, *, draft: bool = True, login: str = "shipmill-app", bot: bool = True, labels: tuple[str, ...] = ()
) -> Any:
    """A closing cross-reference from an open PR, as the query reads it: GraphQL gives a Bot's
    login without "[bot]" """
    pr = {
        "number": number,
        "state": "OPEN",
        "title": "",
        "body": "",
        "isDraft": draft,
        "author": {"__typename": "Bot" if bot else "User", "login": login},
        "labels": {"nodes": [{"name": n} for n in labels]},
    }
    return {"willCloseTarget": True, "isCrossRepository": False, "source": pr}


def drafted(*prs: Any) -> dict[str, Any]:
    item = issue(("2026-09-01T10:00:00Z", verdicts.verdict("implement")))
    item["timelineItems"] = {"nodes": list(prs)}
    return item


def test_914_an_issue_whose_only_open_pr_is_the_apps_draft_reads_agent_draft() -> None:
    """The issue's repro: the App parked its pull request as a draft, its questions answered;
    triage read IN_PROGRESS, so nothing ever resumed it"""
    verdict = triage_rules.classify_open(drafted(linked(20)), "Triage:", "postponed", {}, None, REPO, BOT)
    assert verdict == ("AGENT_DRAFT", "#20:draft")
    assert "AGENT_DRAFT" in triage_rows.ACTION  # an action: a session marks it ready


def test_914_a_labelled_app_draft_is_held() -> None:
    item = drafted(linked(20, labels=("needs-decision",)))
    verdict = triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT)
    assert verdict == ("AGENT_DRAFT_HELD", "#20:draft(needs-decision)")
    assert "AGENT_DRAFT_HELD" not in triage_rows.ACTION  # its question may still wait: report only


@pytest.mark.parametrize(
    "prs",
    [
        (linked(20, login="amy", bot=False),),  # a person's draft
        (linked(20, login="other-app"),),  # another bot's
        (linked(20), linked(21, draft=False)),  # a ready pull request beside the App's draft
    ],
    ids=["person", "other bot", "ready beside"],
)
def test_914_any_other_open_pr_still_reads_in_progress(prs: tuple[Any, ...]) -> None:
    assert triage_rules.classify_open(drafted(*prs), "Triage:", "postponed", {}, None, REPO, BOT)[0] == "IN_PROGRESS"


def test_914_without_bot_login_the_apps_draft_reads_in_progress() -> None:
    assert classify(drafted(linked(20))) == "IN_PROGRESS"


def test_914_an_app_draft_counts_as_in_progress_under_wip() -> None:
    rows = [{"number": n, "state": s} for n, s in ((4, "AGENT_DRAFT"), (5, "AGENT_DRAFT_HELD"), (9, "NEEDS_PR"))]
    assert triage_rows.wip_room(rows, 3) == {"wip": 3, "in_progress": 2, "room": 1, "ready": [9]}


def test_914_the_query_reads_each_open_prs_draft_author_and_labels() -> None:
    assert item_facts.OPEN_TIMELINE.count("isDraft author { __typename login } labels(first: 10)") == 2


COMMENTS = SCRIPT.parents[1] / "references" / "comments.md"


def template(section: str, index: int = 0) -> str:
    """The ``index``-th markdown template under a ``## section`` heading of comments.md,
    with its placeholders filled in as an agent would"""
    text = COMMENTS.read_text(encoding="utf-8").split(f"\n## {section}\n", 1)[1].split("\n## ", 1)[0]
    body = verdicts.from_template(text.split("```markdown\n")[index + 1].split("\n```", 1)[0])
    filled = body.replace("{owner/repo}", "o/r").replace("{opportunity}", "40").replace("{spec PR}", "41")
    return filled.replace("{open opportunity}", "40")


def test_a_request_handed_to_intake_reads_triaged() -> None:
    item = issue(("2026-09-01T10:00:00Z", template("Opportunity")))
    assert triage_text.upstream_refs(item, REPO, None) == []
    assert classify(item) == "TRIAGED"


def test_a_request_an_accepted_opportunity_covers_holds_on_it() -> None:
    # the template's hold line is prose (S-160-23): the link or the wait holds it
    assert triage_text.upstream_refs(issue(("2026-09-01T10:00:00Z", template("Feature", 1))), REPO, None) == []
    item = issue(("2026-09-01T10:00:00Z", template("Feature", 1)), ("2026-09-01T10:01:00Z", waits("o/r#40")))
    ref = ("o", "r", 40)
    assert triage_text.upstream_refs(item, REPO, None) == [ref]
    for state, expected in (("OPEN", "BLOCKED"), ("CLOSED", "UNBLOCKED")):
        assert triage_rules.classify_open(item, "Triage:", "postponed", {ref: state}, None, REPO)[0] == expected


# #309: a triage comment paragraph whose one sentence says "depends on" in passing, and whose
# later sentence names an open issue as context, held the issue on that issue
PARAGRAPH = (
    "What the spec settled: a `TIMEOUT` error's `retryable` equals the declared entry. A new"
    " criterion: a command whose run length depends on its input declares `retryable: false`,"
    " naming a larger `--timeout`. No schema change, and the long-run problem itself moved to"
    " spec/spec#83."
)


def test_309_a_hold_word_in_another_sentence_of_the_line_holds_nothing() -> None:
    item = issue(("2026-10-08T10:00:00Z", verdicts.verdict("implement", f", unblocked.\n\n{PARAGRAPH}\n")))
    assert triage_text.upstream_refs(item, REPO, None) == []
    states = {("spec", "spec", 83): "OPEN"}
    assert triage_rules.classify_open(item, "Triage:", "postponed", states, None, REPO)[0] == "NEEDS_PR"
    # a closing sentence about the decision doesn't hold on the refs of the sentence before
    verdict = verdicts.verdict(
        "implement", ", unblocked: o/up#82 closed with o/up#85 merged. Waits on your decision below."
    )
    assert triage_text.upstream_refs(issue(("2026-10-08T10:00:00Z", verdict)), REPO, None) == []


# #1868: a check-result comment on #1828 quoted a label's description ("... put on hold") in
# the sentence that linked another item's relay comment, and #1828 read as waiting on that item
REPORTED_HOLD = (
    "- `shipmill project hold 618 --by romamo` exited 0. After it: the `held` label exists"
    ' ("A project head the maintainer put on hold (spec 108)"), #618 carries `project` and `held`,'
    " and the head has exactly one relay comment"
    " (https://github.com/cloudfall-dev/cloudfall/issues/618#issuecomment-7237629974)"
)


@pytest.mark.parametrize(
    "line",
    [
        REPORTED_HOLD,
        # a hold phrase in quotes or in a code span is quoted text, not this issue's hold
        'The label reads "blocked by upstream", see o/up#5.',
        "The label reads “on hold”, see o/up#5.",
        "Its `waits on` line names o/up#5.",
        # a reference before the hold phrase is what the sentence reports on, not what it waits on
        "Head: cloudfall-dev/cloudfall#618, a project already on hold while its plan #187 is overdue.",
        "o/up#5 waits on o/up#4, so nothing here changes.",
    ],
)
def test_1868_a_report_on_another_items_hold_holds_nothing(line: str) -> None:
    item = issue(("2026-11-28T10:00:00Z", line))
    assert triage_text.upstream_refs(item, REPO, None) == []
    states = {("cloudfall-dev", "cloudfall", 618): "OPEN", ("o", "up", 5): "OPEN", ("o", "up", 4): "OPEN"}
    assert triage_rules.classify_open(item, "Triage:", "postponed", states, None, REPO)[0] != "BLOCKED"


# #772: the Feature hold line ended mid-phrase ("..., the spec"), so an agent finished it with
# the issue the spec is for, and the part held on its own parent
HOLD_LINE = re.compile(r"^On hold: .*$", re.MULTILINE)


def test_772_the_feature_hold_lines_end_after_naming_what_they_wait_on() -> None:
    lines = [HOLD_LINE.findall(template("Feature", i)) for i in (0, 1)]
    assert lines == [
        ["On hold: the build waits on o/r#41, the spec PR."],
        ["On hold: built under o/r#40, the accepted opportunity."],
    ]


def test_s160_23_the_feature_templates_hold_line_holds_nothing() -> None:
    """A hold line is prose: the spec pull request holds the issue through its `item spec_for=`
    pair"""
    body = f"{template('Feature')} It is the spec for o/home#10."
    assert triage_text.upstream_refs(issue(("2026-10-28T10:00:00Z", body)), REPO, None) == []


# A right close says so (#332, D-29): a trusted comment after the last close whose first
# line is the close-confirmed marker ends SUSPECT_CLOSE

CONFIRMED = threads.close_confirmed()
CLOSED_AT = "2026-10-08T10:00:00Z"


def said(body: str, at: str, who: str = "maria", association: str = "OWNER", bot: bool = False) -> dict[str, Any]:
    author = {"__typename": "Bot" if bot else "User", "login": who}
    return {"body": body, "createdAt": at, "author": author, "authorAssociation": association}


def confirmed_close(*comments: dict[str, Any], closed: str = CLOSED_AT) -> dict[str, Any]:
    """#81 closed by hand, last at ``closed``, with its comments oldest first"""
    item = hand_closed("bug")
    item["comments"] = {"nodes": list(comments)}
    item["timelineItems"] = {"nodes": [{"createdAt": closed, "actor": None, "closer": None}]}
    return item


SUSPECT = ("SUSPECT_CLOSE", "closed as completed by hand, and no merged PR mentions it")


def test_a_trusted_close_confirmed_comment_after_the_close_ends_suspect_close() -> None:
    for association in ("OWNER", "MEMBER", "COLLABORATOR"):
        item = confirmed_close(
            said(f"{CONFIRMED}\nDone by hand: the drill ran", "2026-10-09T10:00:00Z", "ann", association)
        )
        assert closed_rules.classify_closed(item, "release-blocker") is None, association
    # leading blank lines are not a first line, as with every other marker
    item = confirmed_close(said(f"\n\n{CONFIRMED}\nDone", "2026-10-09T10:00:00Z"))
    assert closed_rules.classify_closed(item, "release-blocker") is None


def test_the_bot_logins_close_confirmed_comment_ends_suspect_close() -> None:
    item = confirmed_close(said(f"{CONFIRMED}\nRight close", "2026-10-09T10:00:00Z", "shipmill-app", "NONE", bot=True))
    assert closed_rules.classify_closed(item, "release-blocker", bot_login="shipmill-app[bot]") is None
    # without --bot-login the App is just another author with no association
    assert closed_rules.classify_closed(item, "release-blocker") == SUSPECT


def test_an_outsiders_close_confirmed_comment_never_counts() -> None:
    for association in ("CONTRIBUTOR", "FIRST_TIMER", "NONE"):
        item = confirmed_close(said(f"{CONFIRMED}\nTrust me", "2026-10-09T10:00:00Z", "eve", association))
        assert closed_rules.classify_closed(item, "release-blocker", bot_login="shipmill-app[bot]") == SUSPECT, (
            association
        )


def test_a_close_confirmed_comment_before_the_last_close_is_rearmed() -> None:
    # confirmed, then reopened and closed again on 2026-10-10: the old marker is stale
    item = confirmed_close(said(f"{CONFIRMED}\nRight close", "2026-10-09T10:00:00Z"), closed="2026-10-10T10:00:00Z")
    assert closed_rules.classify_closed(item, "release-blocker") == SUSPECT


def test_a_close_confirmed_marker_off_the_first_line_never_counts() -> None:
    item = confirmed_close(said(f"The close was right\n{CONFIRMED}", "2026-10-09T10:00:00Z"))
    assert closed_rules.classify_closed(item, "release-blocker") == SUSPECT
    item = confirmed_close(said(f"Confirmed: {CONFIRMED}", "2026-10-09T10:00:00Z"))
    assert closed_rules.classify_closed(item, "release-blocker") == SUSPECT


def test_a_close_confirmed_comment_ends_a_commit_closers_suspect_close() -> None:
    item = confirmed_close(said(f"{CONFIRMED}\nThe fix is on main", "2026-10-09T10:00:00Z"))
    item["timelineItems"]["nodes"][0]["closer"] = {
        "__typename": "Commit",
        "abbreviatedOid": "abc1234",
        "message": 'Test the quote --body="Fixes #81"',
    }
    assert closed_rules.classify_closed(item, "release-blocker") is None
    item["comments"]["nodes"] = []
    assert some(closed_rules.classify_closed(item, "release-blocker"))[0] == "SUSPECT_CLOSE"


def test_a_closed_issues_comments_page_back_only_when_all_came_after_the_close(ts: ModuleType) -> None:
    def closed(comments: list[dict[str, Any]]) -> dict[str, Any]:
        item = confirmed_close(*comments)
        item["refs"] = forward([])
        return item

    marker = said(f"{CONFIRMED}\nRight close", "2026-10-09T09:00:00Z")
    after = [
        said(f"+1 ({i})", f"2026-10-09T1{i}:00:00Z", "eve", "NONE") for i in range(triage_facts.CLOSED_COMMENTS_CAP)
    ]
    # five comments, all after the close: the marker may be older, so read back to the close
    gh = FakeGitHub(
        ts,
        {
            ("QUERY", None, None): first_page([], closed_nodes=[closed(after)]),
            ("COMMENTS_PAGE", 81, None): {"issue": {"comments": backward([marker, *after])}},
        },
    )
    item = triage_rules.fetch("o/r", 20, run=gh)["closed"]["nodes"][0]
    assert gh.calls == [("QUERY", None, None), ("COMMENTS_PAGE", 81, None)]
    assert closed_rules.classify_closed(item, "release-blocker") is None
    # one older than the close, the readings comment triage's first read left: the first
    # query's page already reaches both (spec 160)
    before = said(
        threads.reading(None, "2026-10-01T10:00:00Z", repo="o/r"), "2026-10-07T10:00:00Z", "shipmill-app", "NONE", True
    )
    gh = FakeGitHub(ts, {("QUERY", None, None): first_page([], closed_nodes=[closed([before, *after[1:]])])})
    triage_rules.fetch("o/r", 20, run=gh)
    assert gh.calls == [("QUERY", None, None)]


# The rate limit (#1459): GitHub charges a query by its worst case, not by what it returns


def worst_case(query: str, variables: dict[str, int]) -> tuple[int, int]:
    """GitHub's node count and rate-limit points for a query with its page sizes: each connection
    asks for its first or last times the nodes of the connections it sits in, and costs one
    request per node of those; the points are the requests over 100, rounded, at least 1. A
    connection under an inline fragment (``... on PullRequest``) counts for neither, as GitHub's
    rateLimit reports for triage_state.py's queries"""
    for name, value in variables.items():
        query = re.sub(rf"\${name}\b", str(value), query)
    nodes, requests, stack, size = 0, 0, [(1, False)], None
    for token in re.finditer(r"\([^()]*\)|\{|\}", query):
        if token[0] == "}":
            stack.pop()
        elif token[0] == "{":
            outer, fragment = stack[-1]
            fragment = fragment or re.search(r"\.\.\.\s*on\s+\w+\s*$", query[: token.start()]) is not None
            if size and not fragment:
                nodes += outer * size
                requests += outer
            stack.append((outer * (size or 1), fragment))
            size = None
        else:
            found = re.search(r"\b(?:first|last): (\d+)", token[0])
            size = int(found[1]) if found else None
    return nodes, max(1, round(requests / 100))


def test_worst_case_counts_nested_connections_but_not_those_under_a_fragment() -> None:
    sample = "a(first: 2) { nodes { b(last: 3) { n } c(first: $c) { n } ... on X { d(first: 9) { n } } } }"
    assert worst_case(sample, {"c": 4}) == (2 + 2 * 3 + 2 * 4, 1)
    assert worst_case(" ".join([sample] * 40), {"c": 4}) == (40 * 16, 2)  # 40 x (1 + 2 + 2) requests


def test_1459_the_first_query_costs_2_points_not_8() -> None:
    # GitHub's rateLimit on shipmill/shipmill (64 open issues) before #1459, pages of 100 open
    # issues and 50 closed decided ones: cost 8, nodeCount 36,860; the count here reproduces it
    vetoable = f'labels: ["{item_rules.DECIDED_LABEL}"], first: {triage_queries.VETOABLE_FIRST},'
    assert triage_queries.QUERY.count(vetoable) == 1
    before = triage_queries.QUERY.replace(vetoable, f'labels: ["{item_rules.DECIDED_LABEL}"], first: 50,')
    assert worst_case(before, {"size": 100, "closed": 20}) == (36860, 8)
    # and after, as GitHub reported it: cost 2, nodeCount 10,450 for the first query, then 1 a page
    assert worst_case(triage_queries.QUERY, {"size": triage_queries.SIZES[triage_queries.QUERY], "closed": 20}) == (
        10450,
        2,
    )
    assert worst_case(triage_queries.OPEN_PAGE, {"size": triage_queries.SIZES[triage_queries.OPEN_PAGE]}) == (6220, 1)
    assert (
        worst_case(triage_queries.TEXT_QUERY, {"size": triage_queries.SIZES[triage_queries.TEXT_QUERY], "closed": 20})[
            1
        ]
        == 2
    )
    assert (
        worst_case(triage_queries.TEXT_OPEN_PAGE, {"size": triage_queries.SIZES[triage_queries.TEXT_OPEN_PAGE]})[1] == 1
    )
    assert (
        worst_case(triage_queries.VETOABLE_PAGE, {"size": triage_queries.SIZES[triage_queries.VETOABLE_PAGE]})[1] == 1
    )


def test_1459_open_issues_past_a_page_of_20_are_all_read(ts: ModuleType) -> None:
    gh = HeavyGitHub(ts, count=45, limit=100)
    data = triage_rules.fetch("o/r", 20, run=gh)
    assert [i["number"] for i in data["open"]["nodes"]] == list(range(45, 0, -1))
    assert gh.calls == [("QUERY", 20), ("OPEN_PAGE", 20), ("OPEN_PAGE", 20)]


# -- #1487: an upstream report nobody linked or took waits on the maintainer -----------------

UNOWNED = "no coordinator: waits for the maintainer to report it where it belongs"


def run_script(tmp_path: Path, nodes: list[dict[str, Any]], *args: str) -> subprocess.CompletedProcess[str]:
    """triage_state.py --json over a stand-in gh that answers every query with one first page, as
    FAKE_GH printed it, in this process (#3141)"""
    page = json.dumps({"data": {"repository": first_page(nodes)}})
    # a checkout without docs/product.md: spec 111's reads stay off
    return triage_run(tmp_path, gh_answering(lambda args: page), "o/r", "--json", *args)


def ref_node(ref: str) -> dict[str, Any]:
    repo, _, number = ref.partition("#")
    return {"number": int(number), "state": "OPEN", "stateReason": None, "repository": {"nameWithOwner": repo}}


def upstream_report(
    body: str = "", people: tuple[str, ...] = (), blocked_by: tuple[str, ...] = (), children: tuple[str, ...] = ()
) -> dict[str, Any]:
    """#5, labelled upstream by its owner, with what links it and who has it"""
    item = open_issue(5, labels=("upstream",))
    item["author"] = {"__typename": "User", "login": "amy"}
    item["authorAssociation"] = "OWNER"
    item["body"] = body
    item["assignees"] = {"nodes": [{"login": p} for p in people]}
    item["blockedBy"] = forward([ref_node(r) for r in blocked_by])
    item["subIssues"] = forward([ref_node(r) for r in children])
    return item


def read_rows(proc: subprocess.CompletedProcess[str]) -> list[tuple[int, str, str]]:
    return [(r["number"], r["state"], r["note"]) for r in map(json.loads, proc.stdout.splitlines())]


# proves: S-038-13, S-038-14
@pytest.mark.parametrize(
    "item",
    [
        upstream_report(),
        upstream_report(body="Depends on #3\n"),  # a link in its own repo routes it nowhere
        upstream_report(blocked_by=("o/r#3",)),
        upstream_report(children=("O/R#4",)),  # the repo in another spelling is still its own
        upstream_report(body="Depends on other/lib#9\n"),  # spec 160: a person's line links nothing
    ],
)
def test_1487_an_unlinked_unassigned_upstream_report_reads_unowned_and_no_action(
    tmp_path: Path, item: dict[str, Any]
) -> None:
    proc = run_script(tmp_path, [item])
    assert proc.returncode == 0, proc.stderr  # not an action: it starts no session
    assert read_rows(proc) == [(5, "UPSTREAM_UNOWNED", UNOWNED)]
    assert "UPSTREAM_UNOWNED" not in triage_rows.ACTION


# proves: S-038-13
@pytest.mark.parametrize(
    "item",
    [
        upstream_report(blocked_by=("other/lib#9",)),
        upstream_report(children=("other/lib#9",)),
        upstream_report(people=("bob",)),
    ],
)
def test_1487_a_linked_or_assigned_upstream_report_reads_upstream(tmp_path: Path, item: dict[str, Any]) -> None:
    proc = run_script(tmp_path, [item])
    assert proc.returncode == 0, proc.stderr
    assert read_rows(proc) == [(5, "UPSTREAM", "no coordinator: waits for the maintainer")]


# proves: S-038-13
def test_1487_with_a_coordinator_an_unlinked_report_stays_upstream(tmp_path: Path) -> None:
    proc = run_script(tmp_path, [upstream_report()], "--home", "acme/product")
    assert proc.returncode == 0, proc.stderr
    assert read_rows(proc) == [(5, "UPSTREAM", "routed by acme/product")]  # its ROUTE_DUE takes it up


# proves: S-038-15
def test_1487_in_the_home_repo_an_unlinked_report_stays_upstream(tmp_path: Path) -> None:
    # the watch and the queue pass a home repo itself as --home: its coordinator routes the report
    proc = run_script(tmp_path, [upstream_report()], "--home", "o/r")
    assert proc.returncode == 0, proc.stderr
    assert read_rows(proc) == [(5, "UPSTREAM", "routed by o/r")]


# proves: S-038-14
def test_1487_an_unowned_reports_open_question_still_asks_the_maintainer(tmp_path: Path) -> None:
    item = upstream_report()
    item["labels"]["nodes"].append({"name": "needs-decision"})
    question = questions.question("which repo owns it?", ("This repo owns it", "Another repo owns it"), to="amy")
    item["comments"]["nodes"] = [
        {**comment(question), "author": {"__typename": "Bot", "login": "app"}, "authorAssociation": "NONE"}
    ]
    proc = run_script(tmp_path, [item], "--bot-login", "app[bot]")
    assert read_rows(proc) == [(5, "UPSTREAM_UNOWNED", f"{UNOWNED}, asks the maintainer")]


def test_1487_the_help_and_docstring_name_the_state() -> None:
    assert "UPSTREAM_UNOWNED" in str(state_triage.__doc__)
    assert "UPSTREAM_UNOWNED" in help_of("state", "triage")


# -- #1871: a person's hand-off whose steps merged pull requests did -------------------------

HANDED = "2026-11-28T10:20:00Z"
STEPS = threads.handoff("@ana it's your turn: the deck, the mockups, the canvas.")
STILL = threads.still_waits("Still waits on `@ana`: the README links.")
MERGED_AFTER = ("STALE_HANDOFF", "#60 #63 #65 merged after the hand-off")


def said_by(body: str, at: str, who: dict[str, Any] = APP) -> dict[str, Any]:
    return {"body": body, "createdAt": at, **who}


OWN_PART = items.part("#47")  # shipmill's own body: its `item part_of=` pair, never a line (spec 160 E1)


def keyword_closes(body: str) -> bool:
    """Whether GitHub reads a closing reference from the body: a keyword opening a line"""
    return re.search(r"(?im)^(close[sd]?|fix(e[sd])?|resolve[sd]?) #\d+", body) is not None


def part_pr(number: int, merged: str | None, body: str = OWN_PART) -> dict[str, Any]:
    """A same-repo pull request cross-referencing #47, merged at ``merged`` (open when None)"""
    state = "MERGED" if merged else "OPEN"
    pr = {"number": number, "state": state, "title": f"Step of #47 ({number})", "body": body, "mergedAt": merged}
    return {"willCloseTarget": keyword_closes(body), "isCrossRepository": False, "source": pr}


def handed_off(*comments: dict[str, Any], prs: tuple[dict[str, Any], ...] | None = None) -> dict[str, Any]:
    """#47, labelled role:design and assigned, handed off at 10:20, then the reported shape:
    three `Part of #47` pull requests merged between 11:29 and 11:33"""
    item = open_issue(47, [said_by(STEPS, HANDED), *comments], labels=("role:design",))
    item["body"] = "## Check\n\nSomeone other than the author finds the deck."
    item["assignees"] = {"nodes": [{"login": "ana"}]}
    item["blockedBy"] = forward([])
    item["subIssues"] = forward([])
    if prs is None:
        prs = (
            part_pr(60, "2026-11-28T11:29:00Z"),
            part_pr(63, "2026-11-28T11:31:00Z"),
            part_pr(65, "2026-11-28T11:33:00Z"),
        )
    item["timelineItems"] = forward(list(prs))
    return item


def read_person(item: dict[str, Any], states: dict[Any, str] | None = None) -> tuple[str, str]:
    found: tuple[str, str] = triage_rules.classify_open(item, "Triage:", "postponed", states or {}, None, REPO, BOT)
    return found


def test_1871_merged_part_of_prs_after_the_hand_off_read_stale_handoff() -> None:
    assert read_person(handed_off()) == MERGED_AFTER
    assert "STALE_HANDOFF" in triage_rows.ACTION
    # a closing keyword links it as well (#416), and an open pull request is no done work
    closer = handed_off(prs=(part_pr(70, "2026-11-28T12:00:00Z", "Fixes #47"), part_pr(71, None)))
    assert read_person(closer) == ("STALE_HANDOFF", "#70 merged after the hand-off")


def test_1871_a_done_report_after_the_merges_reads_verify_due() -> None:
    done = said_by("Done: #60, #63 and #65 did every step.", "2026-11-28T11:40:00Z")
    # the report counts by its reading, done=yes (spec 160 section 3), never its text
    assert read_person(handed_off(done)) == MERGED_AFTER
    read = threads.read_typed(handed_off(done), BOT, repo="o/r")
    assert read_person(read) == ("VERIFY_DUE", "done reported by @shipmill-app[bot]")


@pytest.mark.parametrize("who", [APP, MAINTAINER, {**MAINTAINER, "authorAssociation": "COLLABORATOR"}])
def test_1871_a_trusted_still_waits_after_the_newest_merge_reads_with_person(who: dict[str, Any]) -> None:
    item = handed_off(said_by(STILL, "2026-11-28T11:40:00Z", who))
    assert read_person(item) == ("WITH_PERSON", f"with @ana since {HANDED}")


@pytest.mark.parametrize(
    "still",
    [
        said_by(STILL, "2026-11-28T11:30:00Z"),  # before the newest merge
        said_by(STILL, "2026-11-28T11:40:00Z", {**MAINTAINER, "authorAssociation": "NONE"}),  # an outsider
        # a person's hand-typed line counts for nothing (D18)
        said_by(threads.still_waits("Still waits on `@ana`.", signed=False), "2026-11-28T11:40:00Z", MAINTAINER),
    ],
)
def test_1871_an_earlier_or_untrusted_still_waits_keeps_it(still: dict[str, Any]) -> None:
    assert read_person(handed_off(still)) == MERGED_AFTER


def test_1871_a_merge_after_the_still_waits_re_arms_it() -> None:
    newer = part_pr(66, "2026-11-28T12:00:00Z")
    item = handed_off(said_by(STILL, "2026-11-28T11:40:00Z"))
    item["timelineItems"]["nodes"].append(newer)
    assert read_person(item) == ("STALE_HANDOFF", "#60 #63 #65 #66 merged after the hand-off")


def test_1871_a_merge_before_the_hand_off_changes_nothing() -> None:
    item = handed_off(prs=(part_pr(50, "2026-11-28T09:00:00Z"),))
    assert read_person(item) == ("WITH_PERSON", f"with @ana since {HANDED}")


def test_1871_a_reverted_pr_changes_nothing() -> None:
    marker = threads.reverted(60, 80, "Reopened: #60 is being reverted in #80.")
    reverted = said_by(marker, "2026-11-28T11:35:00Z")
    item = handed_off(reverted, prs=(part_pr(60, "2026-11-28T11:29:00Z"),))
    assert read_person(item, {("o", "r", 80): "MERGED"}) == ("WITH_PERSON", f"with @ana since {HANDED}")
    # the same marker by anyone else counts for nothing (spec 079)
    item = handed_off(said_by(marker, "2026-11-28T11:35:00Z", MAINTAINER), prs=(part_pr(60, "2026-11-28T11:29:00Z"),))
    assert read_person(item) == ("STALE_HANDOFF", "#60 merged after the hand-off")


def test_1871_the_json_line_carries_no_assignees_and_exits_1(tmp_path: Path) -> None:
    proc = run_script(tmp_path, [handed_off()], "--bot-login", BOT)
    assert proc.returncode == 1, proc.stderr  # an action
    rows = [json.loads(r) for r in proc.stdout.splitlines()]
    assert [(r["number"], r["state"], r["note"]) for r in rows] == [(47, *MERGED_AFTER)]
    assert "assignees" not in rows[0]


# #3141: the read in process reads as the script run as a process

FAKE_GH = '#!{python}\nimport os\nprint(open(os.environ["FAKE_GH_DATA"]).read())\n'


def run_as_process(tmp_path: Path, nodes: list[dict[str, Any]], *args: str) -> subprocess.CompletedProcess[str]:
    """run_script's read with triage_state.py as a process and FAKE_GH, which prints the same page
    for every query, on PATH"""
    fakes = tmp_path / "fakes"
    fakes.mkdir(exist_ok=True)
    (fakes / "gh").write_text(FAKE_GH.format(python=sys.executable), encoding="utf-8")
    (fakes / "gh").chmod(0o700)
    data = tmp_path / "gh.json"
    data.write_text(json.dumps({"data": {"repository": first_page(nodes)}}), encoding="utf-8")
    env = {
        "XDG_STATE_HOME": str(tmp_path / "host-state"),  # the test's own host state (spec 155)
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "FAKE_GH_DATA": str(data),
    }
    cmd = [sys.executable, str(SCRIPT), "o/r", "--json", *args]
    return as_lines(subprocess.run(cmd, capture_output=True, text=True, check=False, env=env, cwd=tmp_path))


@pytest.mark.parametrize("case", ["upstream", "handed off", "malformed home"])
def test_3141_the_read_in_process_reads_as_the_script_run_as_a_process(tmp_path: Path, case: str) -> None:
    """run_script calls main in this process with its gh passed in: its exit code, stdout and stderr
    are the script's own, run as a process over the same answers"""
    nodes, args = {
        "upstream": ([upstream_report()], ("--home", "acme/product")),
        "handed off": ([handed_off()], ("--bot-login", BOT)),
        "malformed home": ([], ("--home", "acme/")),
    }[case]
    (tmp_path / "process").mkdir()
    (tmp_path / "in-process").mkdir()
    ran = run_as_process(tmp_path / "process", nodes, *args)
    called = run_script(tmp_path / "in-process", nodes, *args)
    assert (called.returncode, called.stdout, called.stderr) == (ran.returncode, ran.stdout, ran.stderr)


# #2047 (spec 106): the App's goal-proposal issue waits on the maintainer, never on triage


def proposed_goal(author: str, association: str, *labels: str) -> dict[str, Any]:
    item = issue(labels=("goal-proposal", *labels))
    bot = author.lower() == BOT.lower()  # GraphQL spells an App's login without [bot]
    item["author"] = {"__typename": "Bot" if bot else "User", "login": author[: -len("[bot]")] if bot else author}
    item["authorAssociation"] = association
    item["updatedAt"] = "2026-09-01T10:00:00Z"
    return item


def read_proposal(item: dict[str, Any]) -> tuple[str, str]:
    found: tuple[str, str] | None = triage_text.gated(item, BOT, False)
    if found is None:
        found = triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT)
    assert found is not None
    return found


@pytest.mark.parametrize(("author", "association"), [("ana", "MEMBER"), ("ola", "OWNER"), (BOT, "NONE")])
def test_2047_a_trusted_goal_proposal_reads_triaged_from_the_start(author: str, association: str) -> None:
    item = proposed_goal(author, association)
    state, note = read_proposal(item)
    assert (state, note.startswith("goal proposal: waits on the maintainer")) == ("TRIAGED", True)


def test_2047_a_goal_proposal_holding_its_opportunity_reads_triaged_not_blocked() -> None:
    # the App links the accepted opportunity as its sub-issue: the maintainer holds it, not the child
    item = proposed_goal(BOT, "NONE")
    child = {"number": 13, "state": "OPEN", "closedAt": None, "repository": {"nameWithOwner": "o/r"}}
    item["subIssues"] = {"nodes": [child]}
    assert read_proposal(item) == ("TRIAGED", "goal proposal: waits on the maintainer; opened by the App")


def test_2073_the_apps_goal_proposal_is_noted_as_the_apps() -> None:
    # intake_state.py's rule for the App's proposal: its author is the --bot-login
    app = "goal proposal: waits on the maintainer; opened by the App"
    assert read_proposal(proposed_goal(BOT, "NONE")) == ("TRIAGED", app)
    assert read_proposal(proposed_goal(BOT.upper(), "NONE")) == ("TRIAGED", app)  # logins ignore case


@pytest.mark.parametrize(("author", "association"), [("ana", "MEMBER"), ("ola", "OWNER"), ("pat", "COLLABORATOR")])
def test_2073_a_persons_goal_proposal_is_not_the_apps(author: str, association: str) -> None:
    found = read_proposal(proposed_goal(author, association))
    assert found == ("TRIAGED", "goal proposal: waits on the maintainer")


def test_2073_without_bot_login_no_goal_proposal_is_the_apps() -> None:
    item = proposed_goal("ana", "MEMBER")
    found = triage_rules.classify_open(item, "Triage:", "postponed", {}, None, REPO, None)
    assert found == ("TRIAGED", "goal proposal: waits on the maintainer")


def test_2047_an_outsiders_goal_proposal_reads_new() -> None:
    assert read_proposal(proposed_goal("eve", "NONE")) == ("NEW", "")


def test_2047_a_goal_proposal_labelled_needs_decision_still_waits_on_it() -> None:
    item = proposed_goal("ana", "MEMBER", "needs-decision")
    assert read_proposal(item)[0] == "NEEDS_DECISION"


def test_2047_a_goal_proposal_never_reads_parked_due() -> None:
    # even once a triage comment on it is older than --parked-days
    item = proposed_goal("ana", "MEMBER")
    item["comments"]["nodes"].append({"createdAt": "2026-09-01T10:00:00Z", "body": "Triage: noted", **MAINTAINER})
    now = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
    found = read_proposal(item)
    assert found[0] == "TRIAGED"
    assert item_rules.parked_due(item, found, "Triage:", 7, now, BOT) == found


# Spec 130 (#2655): each candidate's start record, the holds the gate's start predicate reads


VERDICT: dict[str, Any] = {**comment(verdicts.verdict("implement")), **MAINTAINER}


def hold(kind: str, on: str, state: str, until: str | None = None, vetoed: str | None = None) -> dict[str, Any]:
    return {"kind": kind, "on": on, "state": state, "until": until, "vetoed": vetoed, "pr": None}


def pull_ref(
    number: int, state: str, body: str, draft: bool = False, author: dict[str, Any] | None = None
) -> dict[str, Any]:
    """A same-repo pull request's cross-reference on an issue's timeline, by author when given"""
    source = {"number": number, "state": state, "title": "Change", "body": body, "isDraft": draft, **(author or {})}
    return {"willCloseTarget": keyword_closes(body), "isCrossRepository": False, "source": source}


def unheld(item: dict[str, Any], states: dict[Any, str], bot: str | None = None) -> Any:
    holds: list[dict[str, Any]] = []
    found = triage_rules.classify_open(item, "Triage:", "postponed", states, None, REPO, bot, holds=holds)
    return found[0], holds


# proves: S-130-11
def test_s130_11_a_blocked_issue_reads_as_today_and_its_read_without_holds_names_each() -> None:
    item = issue(("2026-09-01T10:00:00Z", verdicts.verdict("implement")), body="Depends on #5, other/lib#9\n")
    item = depends_read(item, "#5", "other/lib#9")
    states = {("o", "r", 5): "OPEN", ("other", "lib", 9): "CLOSED"}
    # the state and note stay exactly as without the start record
    assert triage_rules.classify_open(item, "Triage:", "postponed", states, None, REPO, BOT) == (
        "BLOCKED",
        "o/r#5:open other/lib#9:closed",
    )
    state, holds = unheld(item, states, BOT)
    assert state == "UNBLOCKED"  # its closed hold stays: without the open one it reads UNBLOCKED
    assert holds == [hold("blocker", "o/r#5", "open"), hold("blocker", "other/lib#9", "closed")]
    assert item_rules.start_record("BLOCKED", state, holds) == {"unheld": "UNBLOCKED", "holds": holds}
    alone = depends_read(issue(("2026-09-01T10:00:00Z", verdicts.verdict("implement")), body="Depends on #5\n"), "#5")
    # an open hold reads as cleared: once #5 closes, triage reads it UNBLOCKED
    assert unheld(alone, states, BOT) == ("UNBLOCKED", [hold("blocker", "o/r#5", "open")])


SPEC_30 = items.spec_pull("#7", "The spec.")  # as `shipmill spec open` writes it


# proves: S-130-11
def test_s130_11_a_spec_pull_request_and_a_revert_are_holds_of_their_kind() -> None:
    spec = issue()
    spec["comments"]["nodes"] = [VERDICT]
    spec["timelineItems"]["nodes"] = [pull_ref(30, "OPEN", SPEC_30, author=MAINTAINER)]
    assert triage_rules.classify_open(spec, "Triage:", "postponed", {}, None, REPO) == ("BLOCKED", "o/r#30:open")
    assert unheld(spec, {}) == ("UNBLOCKED", [hold("spec", "o/r#30", "open")])
    reverted = issue()
    marker = {**comment(threads.reverted(20, 21)), "author": {"__typename": "Bot", "login": "app"}}
    reverted["comments"]["nodes"] = [VERDICT, marker]
    reverted["timelineItems"]["nodes"] = [{**pull_ref(20, "MERGED", "Fixes #7"), "willCloseTarget": True}]
    states = {("o", "r", 21): "OPEN"}
    found = triage_rules.classify_open(reverted, "Triage:", "postponed", states, None, REPO, "app[bot]")
    assert found == ("BLOCKED", "revert #21 of #20 open")
    assert unheld(reverted, states, "app[bot]") == ("NEEDS_PR", [hold("revert", "o/r#21", "open")])


# proves: S-130-11, S-130-3
def test_s130_11_a_feature_issue_held_by_its_open_spec_pull_request_gets_a_start_record(tmp_path: Path) -> None:
    # without its holds an open spec pull request reads as merged, so the feature issue reads
    # UNBLOCKED, as it does once that pull request merges, never TRIAGED, which has no record
    feature = issue()
    feature["comments"]["nodes"] = [{**comment(verdicts.verdict("feature")), **MAINTAINER}]
    feature["timelineItems"]["nodes"] = [pull_ref(30, "OPEN", SPEC_30, author=MAINTAINER)]
    assert triage_rules.classify_open(feature, "Triage:", "postponed", {}, None, REPO) == ("BLOCKED", "o/r#30:open")
    assert unheld(feature, {}) == ("UNBLOCKED", [hold("spec", "o/r#30", "open")])
    merged = issue()
    merged["comments"]["nodes"] = feature["comments"]["nodes"]
    merged["timelineItems"]["nodes"] = [pull_ref(30, "MERGED", SPEC_30, author=MAINTAINER)]
    assert triage_rules.classify_open(merged, "Triage:", "postponed", {}, None, REPO)[0] == "UNBLOCKED"
    spec = pull_ref(30, "OPEN", SPEC_30, author=MAINTAINER)
    held = open_issue(7, [{**comment(verdicts.verdict("feature")), **MAINTAINER}], timeline=forward([spec]))
    proc = run_script(tmp_path, [held])
    rows = {r["number"]: r for r in map(json.loads, proc.stdout.splitlines())}
    assert (rows[7]["state"], rows[7]["note"]) == ("BLOCKED", "o/r#30:open"), proc.stderr
    assert rows[7]["start"] == {"unheld": "UNBLOCKED", "holds": [hold("spec", "o/r#30", "open")]}


# proves: S-130-11
def test_s130_11_a_veto_window_and_a_veto_are_held_on_the_spec_pull_request(ts: ModuleType) -> None:
    from .test_triage_veto_window import APP, DECIDED, FakeGitHub, app, at, build_issue, decided, note, pull

    def vetoes(now: str, *pulls: dict[str, Any]) -> Any:
        gh = FakeGitHub({("DECIDED_PRS_PAGE", None, None): decided(*pulls)})
        return triage_rules.veto_holds("o/r", [build_issue()], APP, at(now), gh)

    assert vetoes("2026-11-16T11:59:00Z", pull()) == {7: [(50, "2026-11-16T12:00:00Z", None, None)]}
    assert vetoes("2026-11-16T12:00:00Z", pull()) == {}  # the window ended: nothing holds
    veto = note("Veto: keep it in scope", "2026-11-15T15:00:00Z")
    # the veto counts by its reading, veto=yes (spec 160 section 3), never its text: pull reads
    # each comment naming no databaseId, so the one naming its own goes unread
    unread = {**veto, "databaseId": 77}
    # spec 160 section 1: it holds the window open as unread, re-read each run, an hour ahead
    assert vetoes("2026-11-20T00:00:00Z", pull(comments=[app(DECIDED), unread])) == {
        7: [(50, "2026-11-20T01:00:00Z", None, "amy")]
    }
    assert vetoes("2026-11-20T00:00:00Z", pull(comments=[app(DECIDED), veto])) == {7: [(50, None, "amy", None)]}
    # the BLOCKED note reads as before
    assert item_rules.window_notes({7: [(50, "2026-11-16T12:00:00Z", None, None)]}) == {
        7: "veto window of #50 until 2026-11-16T12:00:00Z"
    }
    assert item_rules.start_hold("veto", ("o", "r", 50), "MERGED", "2026-11-16T12:00:00Z") == hold(
        "veto", "o/r#50", "merged", "2026-11-16T12:00:00Z"
    )
    assert item_rules.start_hold("veto", ("o", "r", 50), "MERGED", None, "amy") == hold(
        "veto", "o/r#50", "merged", None, "amy"
    )


# proves: S-130-11
@pytest.mark.parametrize(
    ("state", "without", "record"),
    [
        ("NEEDS_PR", "NEEDS_PR", True),
        ("UNBLOCKED", "UNBLOCKED", True),
        ("BLOCKED", "NEEDS_PR", True),
        ("BLOCKED", "UNBLOCKED", True),
        ("BLOCKED", "BLOCKED", False),  # labelled blocked, a cycle, a held project: no candidate
        ("BLOCKED", "TRIAGED", False),
        ("IN_PROGRESS", "IN_PROGRESS", False),
        ("TRIAGED", "TRIAGED", False),
        ("POSTPONED", "POSTPONED", False),
        ("WITH_PERSON", "WITH_PERSON", False),
        ("NEEDS_DECISION", "NEEDS_DECISION", False),
    ],
)
def test_s130_11_only_a_candidate_has_a_start_record(state: str, without: str, record: bool) -> None:
    holds = [hold("blocker", "o/r#5", "open")]
    assert (item_rules.start_record(state, without, holds) is not None) is record


# proves: S-130-11
def test_s130_11_the_stack_base_is_the_one_open_non_draft_closer() -> None:
    def base(*refs: dict[str, Any]) -> Any:
        item = open_issue(9, timeline=forward(list(refs)))
        return item_rules.stack_base(item_rules.pulls_read(item, REPO, None))

    assert base(pull_ref(20, "OPEN", "Fixes #9")) == 20
    assert base(pull_ref(20, "OPEN", "Fixes #9"), pull_ref(21, "OPEN", "Part of #9")) == 20  # a part closes nothing
    assert base(pull_ref(20, "OPEN", "Fixes #9", draft=True)) is None
    assert base(pull_ref(20, "OPEN", "Fixes #9"), pull_ref(21, "OPEN", "Closes #9")) is None
    assert base(pull_ref(20, "MERGED", "Fixes #9")) is None
    row: dict[str, Any] = {"number": 7, "start": {"unheld": "NEEDS_PR", "holds": [hold("blocker", "O/R#9", "open")]}}
    row["start"]["holds"] += [hold("blocker", "other/lib#9", "open"), hold("spec", "o/r#9", "open")]
    pr = [h["pr"] for h in item_rules.stacked(row, {9: 20}, REPO)["start"]["holds"]]
    assert pr == ["#20", None, None]  # a blocker of the repo only, in any spelling
    assert row["start"]["holds"][0]["pr"] is None  # the row read is left as it was
    assert item_rules.stacked({"number": 8}, {9: 20}, REPO) == {"number": 8}


# proves: S-130-11
def test_s130_11_the_json_lines_carry_the_start_record_and_keep_states_and_notes(tmp_path: Path) -> None:
    blocked = open_issue(7, [VERDICT])
    blocked["blockedBy"] = forward([ref_node("o/r#9")])
    ready = open_issue(8, [VERDICT])
    working = open_issue(9, [VERDICT], timeline=forward([pull_ref(20, "OPEN", "Fixes #9")]))
    asked = open_issue(6, [{**comment(verdicts.verdict("clarify", ", which flag?")), **MAINTAINER}])
    proc = run_script(tmp_path, [blocked, ready, working, asked])
    assert proc.returncode == 1, proc.stderr  # NEEDS_PR
    rows = {r["number"]: r for r in map(json.loads, proc.stdout.splitlines())}
    assert sorted(read_rows(proc)) == [
        (6, "TRIAGED", ""),
        (7, "BLOCKED", "o/r#9:open(native)"),
        (8, "NEEDS_PR", ""),
        (9, "IN_PROGRESS", "#20:open"),
    ]
    blocker = {**hold("blocker", "o/r#9", "open"), "pr": "#20"}
    assert rows[7]["start"] == {"unheld": "UNBLOCKED", "holds": [blocker]}
    assert rows[8]["start"] == {"unheld": "NEEDS_PR", "holds": []}
    assert "start" not in rows[9] and "start" not in rows[6]


# proves: S-130-11
def test_s130_11_a_patched_read_names_the_stack_base_of_a_kept_reading(tmp_path: Path) -> None:
    now = dt.datetime(2026, 12, 12, 10, 0, tzinfo=dt.UTC)
    kept = {"number": 9, "state": "IN_PROGRESS", "title": "issue 9", "note": "#20:open"}
    kept |= {"links": [20], "due": None, "updated": "2026-12-12T09:00:00Z", "base": 20}
    assert triage_patch.stored_row("9", kept) == (9, kept)
    with pytest.raises(ValueError, match="base"):
        triage_patch.stored_row("9", {**kept, "base": "#20"})
    stored = triage_patch.Stored([], {9: kept}, "abc", now, now)
    replace = functools.partial(triage_snapshot.replace, tmp_path / "snapshot.json")
    patch = triage_patch.Patch(replace, {}, stored, [], "abc", {7}, set(), now)
    start = {"unheld": "NEEDS_PR", "holds": [hold("blocker", "o/r#9", "open")]}
    fresh = {"number": 7, "state": "BLOCKED", "title": "issue 7", "note": "o/r#9:open", "start": start}
    rows = patch.rows({7: {**fresh, "links": [9], "due": None, "updated": "2026-12-12T09:30:00Z"}}, print)
    assert patch.bases == {9: 20}
    assert all("base" not in r for r in rows)  # kept beside the row, never printed
    (row,) = [item_rules.stacked(r, patch.bases, REPO) for r in rows if r["number"] == 7]
    assert row["start"]["holds"][0]["pr"] == "#20"
    saved = triage_snapshot.load(tmp_path / "snapshot.json")[1]
    assert (
        saved is not None and saved.triage[9]["base"] == 20 and saved.triage[7]["start"] == start
    )  # kept as read, its pr unfilled
