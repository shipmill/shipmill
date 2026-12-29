"""#2921, spec 158: a closed issue's check rules (VERIFY_CLOSED, spec 017, spec 042, D-76) read its
facts, `model.ItemFacts` from the closed issues' read, with no text: its last close (when, who, and
the pull request or commit that closed it, never the commit's message), its sub-issue count, its
`## Check` section and its comments' verified markers. They give the lines the node's text gives,
before and after a round trip through the item cache's row"""

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain import reference
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import closed_rules, item, item_marks, item_rules, kind
from shipmill.forge import triage_facts
from shipmill.store.codec import encode

from . import threads, triage_rules
from .test_s158_triage_facts import BOT, OPENED, REPO, T0, author, round_trip, said

CHECK = "Fixes the parser\n\n## Check\n\nRun the parser on the sample"
VERIFIED = threads.verified("Checked the sample")
HOLD = "hold"
CLOSED_AT = 30  # the close's minute: a comment before it is stale


def closed(
    *comments: dict[str, Any],
    labels: tuple[str, ...] = (),
    reason: str = "COMPLETED",
    body: str = CHECK,
    by: str = "amy",
    closer: dict[str, Any] | None = None,
    children: int | None = None,
    event: bool = True,
    dated: bool = True,
) -> dict[str, Any]:
    """A closed issue as the closed issues' read returns it, its comments oldest first, a body
    with a `## Check` section read as check=yes (read_check)"""
    close = {
        "actor": author(by, by.endswith("[bot]")),
        "closer": closer,
        **({"createdAt": (T0 + dt.timedelta(minutes=CLOSED_AT)).strftime("%Y-%m-%dT%H:%M:%SZ")} if dated else {}),
    }
    node: dict[str, Any] = {
        "number": 7,
        "title": "Fix the parser",
        "stateReason": reason,
        "body": body,
        "createdAt": OPENED,
        "lastEditedAt": None,
        "author": author("amy", False),
        "authorAssociation": "OWNER",
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": n} for n in labels]},
        "comments": {"nodes": [*read_check(body), *comments]},
        "refs": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []},
        "timelineItems": {"nodes": [close] if event else []},
    }
    if children is not None:
        node["subIssues"] = {"totalCount": children}
    return node


def read_check(body: str) -> list[dict[str, Any]]:
    """The App's readings comment of a body with a `## Check` section, its reading check=yes
    (spec 160), the section alone counting for nothing"""
    if "## Check" not in body:
        return []
    return [{**said(threads.reading(None, OPENED, repo="o/r", check="yes"), BOT, "NONE", 1), "databaseId": 9007}]


def facts_of(node: dict[str, Any], bot: str | None) -> item.ItemFacts:
    """node's facts as the read without --bot-login extracts them, the rule applying trust, its
    body's check among them: a body's reading counts by who may write it, which the rule reads for
    bot (D-62, spec 160, S-160-18)"""
    return triage_facts.closed_facts(node, REPO)


PULL = {"__typename": "PullRequest", "number": 8, "merged": True}
UNMERGED = {"__typename": "PullRequest", "number": 8, "merged": False}
COMMIT = {"__typename": "Commit", "abbreviatedOid": "abc1234", "message": "Parse the sample\n\nFixes #7"}
MID_LINE = {"__typename": "Commit", "abbreviatedOid": "abc1234", "message": "Parse the sample, see #7"}

# Every path of the check rules of a closed issue, and the ones past them, each as the node's text
# reads it
NODES: dict[str, dict[str, Any]] = {
    "a person's item closed by hand": closed(labels=("human",)),
    "a role's item closed by hand": closed(labels=("role:qa",)),
    "a person's item closed by the bot": closed(labels=("human",), by=BOT),
    "a person's item verified after its close": closed(said(VERIFIED, minute=40), labels=("human",)),
    "a person's item verified before its close": closed(said(VERIFIED, minute=10), labels=("human",)),
    "a person's item verified by an outsider": closed(said(VERIFIED, "eve", "NONE", 40), labels=("human",)),
    "a person's item verified by the bot": closed(said(VERIFIED, BOT, "NONE", 40), labels=("human",)),
    "a person's item verified in a quote": closed(said(f"Before\n{VERIFIED}", minute=40), labels=("human",)),
    "a person's item without a ## Check": closed(labels=("human",), body="Fixes the parser"),
    "a person's item not planned": closed(labels=("human",), reason="NOT_PLANNED"),
    "a person's item by a deleted account": closed(labels=("human",), by="ghost"),
    "a held person's item": closed(labels=("human", HOLD)),
    "an upstream report closed by hand": closed(labels=("upstream",)),
    "closed by a pull request": closed(closer=PULL),
    "closed by an unmerged pull request": closed(closer=UNMERGED),
    "closed by an unmerged pull request, no ## Check": closed(closer=UNMERGED, body="Fixes the parser"),
    "closed by a commit": closed(closer=COMMIT),
    "closed by a pull request, then verified": closed(said(VERIFIED, minute=40), closer=PULL),
    "closed by a pull request, verified before": closed(said(VERIFIED, minute=10), closer=PULL),
    "closed by a pull request with no ## Check": closed(closer=PULL, body="Fixes the parser"),
    "closed by a commit naming it mid-line, no ## Check": closed(closer=MID_LINE, body="Fixes the parser"),
    "closed by a pull request as not planned": closed(closer=PULL, reason="NOT_PLANNED"),
    "closed by hand with a ## Check": closed(),
    "closed by hand, confirmed": closed(said(threads.close_confirmed(), minute=40)),
    "a parent closed by the bot": closed(by=BOT, children=2),
    "a parent closed by the bot, verified": closed(said(VERIFIED, BOT, "NONE", 40), by=BOT, children=2),
    "an issue without sub-issues closed by the bot": closed(by=BOT, children=0),
    "an issue closed by the bot, sub-issues unread": closed(by=BOT),
    "a parent closed by hand": closed(children=2),
    "an incident closed by hand": closed(labels=("incident",), body="The deploy is down"),
    "closed with no close event": closed(body="Fixes the parser", event=False),
}
BOTS = (None, BOT)


def classify(node: dict[str, Any], bot: str | None, facts: item.ItemFacts | None = None) -> tuple[str, str] | None:
    return closed_rules.classify_closed(node, HOLD, closed_rules.INCIDENT_LABEL, bot, facts)


@pytest.mark.parametrize("name", sorted(NODES))
def test_a_closed_issues_check_reads_from_the_facts_as_from_the_text(tmp_path: Path, name: str) -> None:
    node = NODES[name]
    for bot in BOTS:
        facts = facts_of(node, bot)
        kept = round_trip(tmp_path / "shipmill" / str(bot), facts)
        assert kept == facts
        text = classify(node, bot)
        assert classify(node, bot, facts) == text, bot
        assert classify(node, bot, kept) == text, bot


def test_the_fixtures_reach_every_line_a_close_reads() -> None:
    found = {classify(node, bot) for node in NODES.values() for bot in BOTS}
    assert found >= {
        None,
        ("VERIFY_CLOSED", "closed by @amy: run its ## Check"),
        ("VERIFY_CLOSED", f"closed by @{BOT}: run its ## Check"),
        ("VERIFY_CLOSED", "closed by #8: run its ## Check"),
        ("VERIFY_CLOSED", "closed by commit abc1234: run its ## Check"),
        ("SUSPECT_CLOSE", "closer PR #8 is not merged"),
        ("SUSPECT_CLOSE", "commit abc1234 names #7 only mid-line"),
        ("SUSPECT_CLOSE", "closed as completed by hand, and no merged PR mentions it"),
    }


def test_the_closed_rows_read_the_facts_as_the_text() -> None:
    data = {"vetoable": {"nodes": []}, "closed": {"nodes": list(NODES.values())}}
    for bot in BOTS:
        text = closed_rules.closed_rows(data, len(NODES), HOLD, closed_rules.INCIDENT_LABEL, bot)
        assert (
            closed_rules.closed_rows(
                data,
                len(NODES),
                HOLD,
                closed_rules.INCIDENT_LABEL,
                bot,
                facts=[triage_facts.readable_closed(n, REPO, bot) for n in NODES.values()],
            )
            == text
        )
        # the App's reading of a body counts only where the App is set (D-62)
        assert any(r["state"] == "VERIFY_CLOSED" for r in text) is (bot == BOT)


def test_a_close_with_no_time_fails_as_the_text_does() -> None:
    node = closed(labels=("human",), dated=False)
    with pytest.raises(item_rules.RulesFailed):
        classify(node, BOT)
    with pytest.raises(item_rules.RulesFailed):
        classify(node, BOT, triage_facts.closed_facts(node, REPO, bot_login=BOT))


def test_the_facts_carry_the_close_as_references() -> None:
    commit = triage_facts.closed_facts(NODES["closed by a commit"], REPO, bot_login=BOT)  # the App's reading counts
    at = T0 + dt.timedelta(minutes=CLOSED_AT)
    assert commit.close == item.CloseEvent(at, "amy", commit="abc1234")
    assert (commit.open, commit.closed_as, item_marks.check_of(commit, BOT), commit.child_count) == (
        False,
        item.Closed.COMPLETED,
        True,
        None,
    )
    assert triage_facts.closed_facts(NODES["closed by a pull request"], REPO).close == item.CloseEvent(
        at, "amy", pull=8
    )
    parent = triage_facts.closed_facts(NODES["a parent closed by the bot"], REPO)
    assert (parent.close, parent.child_count) == (item.CloseEvent(at, BOT), 2)
    assert triage_facts.closed_facts(NODES["closed with no close event"], REPO).close is None


def test_the_facts_hold_no_text_of_a_close() -> None:
    node = closed(said(f"{VERIFIED} for the sample", minute=40), labels=("human",), closer=COMMIT)
    row = encode(triage_facts.closed_facts(node, REPO), T0).row
    stored = json.dumps(row)
    for text in ("sample", "Run the", "Parse", "Fixes", "Check", "verified -->"):
        assert text not in stored, text


def test_a_closer_the_read_doesnt_take_reads_by_its_text() -> None:
    node = closed(closer={"__typename": "ProjectV2"})
    assert triage_facts.readable_closed(node, REPO) is None
    data = {"vetoable": {"nodes": []}, "closed": {"nodes": [node]}}
    rows = triage_rules.closed_rows(data, REPO, None)
    assert rows == closed_rules.closed_rows(data, 1, HOLD, closed_rules.INCIDENT_LABEL, None)


def test_the_model_refuses_what_is_no_close() -> None:
    ref = reference.ItemRef("o/r", 7)
    for bad in (
        lambda: item.CloseEvent(dt.datetime(2026, 12, 15, 9), "amy"),
        lambda: item.CloseEvent(T0, "not a login"),
        lambda: item.CloseEvent(T0, "amy", pull=0),
        lambda: item.CloseEvent(T0, "amy", commit="Fixes #7"),
        lambda: item.CloseEvent(T0, "amy", pull=8, commit="abc1234"),
        lambda: item.ItemFacts(ref, kind.Kind.ISSUE, close=item.CloseEvent(T0, "amy")),
        lambda: item.ItemFacts(ref, kind.Kind.ISSUE, open=False, child_count=-1),
    ):
        with pytest.raises(ShipmillError):
            bad()
