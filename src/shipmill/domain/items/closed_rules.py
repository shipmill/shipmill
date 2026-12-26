"""The triage read's rules over a closed issue: whether its close owes a check (VERIFY_CLOSED), a
question or a veto still stands on it, no fix explains the close (SUSPECT_CLOSE), and whether the
non-goal it was declined on is gone (DECLINE_RECHECK).

Lifted from `state/triage.py` (spec 169, slice 7).
"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from shipmill.domain.items import item_marks, readings
from shipmill.domain.items.answers import Maintainers
from shipmill.domain.items.closing import line_closes
from shipmill.domain.items.item import Closed, ItemFacts
from shipmill.domain.items.item_rules import (
    DECISION_LABEL,
    DECLINE_RECHECK,
    UPSTREAM_LABEL,
    DirectionIdReads,
    answer_unread,
    comment_tuples,
    fail,
    has_check,
    node_body_turn,
    person_item,
    timestamp,
    trusted_verdict,
)
from shipmill.domain.items.item_text import (
    GHOST,
    by_agent,
    by_trusted,
    dig,
    issue_labels,
    label_roles,
    login,
    opens_as,
    same_login,
    trusted,
    without_refused_ids,
)
from shipmill.domain.items.triage_text import closed_vetoed, decision, moment_or_none, workflow_upgrade
from shipmill.domain.marks import thread_marks
from shipmill.domain.marks import verdicts as verdict_marks

CLOSED_COMMENTS_CAP = 5  # comments(last: 5) of a closed issue in CLOSED_AND_TAGS


INCIDENT_LABEL = "incident"  # the default of [operate] incident_label


def checkable(issue: dict[str, Any], bot_login: str | None) -> bool:
    """A closed person's item whose close a session may owe a check (VERIFY_CLOSED): labelled
    human or role:<name>, closed as completed, with a check (has_check)"""
    return person_item(issue) and issue["stateReason"] == "COMPLETED" and has_check(issue, bot_login)


def parent_checkable(issue: dict[str, Any], bot_login: str | None) -> bool:
    """A closed parent whose close may owe its check (spec 042): it has a sub-issue (only the
    native query asks), and is check_closable"""
    return (issue.get("subIssues") or {}).get("totalCount", 0) > 0 and check_closable(issue, bot_login)


def check_closable(issue: dict[str, Any], bot_login: str | None) -> bool:
    """A closed issue whose close by a pull request or a commit owes its check (D-76), a parent
    or not: no person's item and no upstream report, closed as completed, with a check (has_check)"""
    labels = issue_labels(issue)
    return (
        not person_item(issue)
        and UPSTREAM_LABEL not in labels
        and issue["stateReason"] == "COMPLETED"
        and has_check(issue, bot_login)
    )


def check_due(issue: dict[str, Any]) -> bool:
    """fetch's read, before the --bot-login is known, of whether a closed issue owes a check
    (checkable, check_closable), so its comments are read back to its close: closed as
    completed, a person's item or neither one nor an upstream report, and shipmill's body (its
    agent marker) with the `item check=yes` pair. A person's body says so by the `read
    check=yes` reading in its readings comment, which complete_closed_comments reads back to
    (reading_due)"""
    if issue["stateReason"] != "COMPLETED":
        return False
    if not person_item(issue) and UPSTREAM_LABEL in issue_labels(issue):
        return False
    body = str(issue.get("body") or "")
    if not by_agent(body):
        return False
    found = item_marks.read(body, item_marks.HOME)
    return found is not None and found.check


def shipmills_reading(node: object) -> bool:
    """Whether a comment node is a readings comment shipmill could have written: the `readings`
    pair opens it (readings.readings_comment), by a Bot (the App) or an OWNER, MEMBER or
    COLLABORATOR (D-16: without the App shipmill writes as a person). An outsider's copy of the
    pair is none, so it stops no read back; the read judges the rest (readings.facts)"""
    if not isinstance(node, dict) or not readings.readings_comment(str(node.get("body") or "")):
        return False
    author = node.get("author")
    bot = isinstance(author, dict) and author.get("__typename") == "Bot"
    return bot or trusted(login(author if isinstance(author, dict) else None), str(node.get("authorAssociation")), None)


def reading_due(issue: dict[str, Any]) -> bool:
    """fetch's read of whether a closed issue's comments are read back to its readings comment
    (spec 160): one that may owe a check (closed as completed, a person's item or neither one
    nor an upstream report) whose body is a person's, so its `read check=yes` lives in the
    readings comment, written at triage's first read, most often before the close; read back
    only when the closed read's comments(last: 5) are full and hold no readings comment, as
    fewer hold every comment there is. #2455: so is one labelled needs-decision, whatever its
    close reason or body, save an upstream report (closed_decision): the reading of a reply to
    its question lives there too"""
    labels = issue_labels(issue)
    asks = DECISION_LABEL in labels and UPSTREAM_LABEL not in labels
    if not asks and (issue["stateReason"] != "COMPLETED" or by_agent(str(issue.get("body") or ""))):
        return False
    if not asks and not person_item(issue) and UPSTREAM_LABEL in labels:
        return False
    nodes = dig(issue, "comments", "nodes")
    if not isinstance(nodes, list) or len(nodes) < CLOSED_COMMENTS_CAP:
        return False
    return not any(shipmills_reading(node) for node in nodes)


def closed_at(issue: dict[str, Any]) -> dt.datetime:
    """When a closed issue last closed; one without a close event can't be checked"""
    events = issue["timelineItems"]["nodes"]
    moment = events[0].get("createdAt") if events else None
    if not moment:
        fail(f"closed issue #{issue['number']} has no close event to check its close against")
    return timestamp(moment)


def merged_mentions(issue: dict[str, Any]) -> list[int]:
    """Same-repo merged PRs that mention the issue at all"""
    return sorted(
        n["source"]["number"]
        for n in issue["refs"]["nodes"]
        if not n.get("isCrossRepository") and n.get("source", {}).get("state") == "MERGED"
    )


def merged_closers(issue: dict[str, Any]) -> list[int]:
    """Same-repo merged PRs that close the issue: GitHub's closing reference (willCloseTarget),
    never a keyword's text, the link DONE_NOT_CLOSED reads too"""
    return sorted(
        n["source"]["number"]
        for n in issue["refs"]["nodes"]
        if not n.get("isCrossRepository") and n.get("source", {}).get("state") == "MERGED" and n.get("willCloseTarget")
    )


def closed_comments_due(issue: dict[str, Any]) -> bool:
    """Whether complete_closed_comments reads a closed issue's comments again, read without
    failing: False where it would fail first, or on an answer of another shape"""
    labels = dig(issue, "labels", "nodes")
    if not isinstance(labels, list) or not all(isinstance(n, dict) and "name" in n for n in labels):
        return False
    if "stateReason" not in issue or not isinstance(issue.get("body"), (str, type(None))):
        return False
    if check_due(issue) or reading_due(issue):
        return True
    nodes = dig(issue, "comments", "nodes")
    events = dig(issue, "timelineItems", "nodes")
    if not isinstance(nodes, list) or len(nodes) < CLOSED_COMMENTS_CAP or not isinstance(events, list) or not events:
        return False
    newest, closed = moment_or_none(dig(nodes[0], "createdAt")), moment_or_none(dig(events[0], "createdAt"))
    return newest is not None and closed is not None and newest > closed


def closed_decision(
    issue: dict[str, Any],
    bot_login: str | None,
    trusted_only: bool,
    facts: ItemFacts | None = None,
    maintainers: Maintainers = None,
) -> tuple[str, str] | None:
    """#2455: a closed issue labelled needs-decision reads as an open one does (decision), so a
    question about its check waits on the maintainer instead of reading VERIFY_CLOSED; None
    without the label, for an upstream report, which gated reads as UPSTREAM before its label
    (spec 038), or with trusted_only for an author gated reads as UNTRUSTED (D-16), whose issue
    reads as classify_closed says. As prose_held reads an open one (S-160-21), one waiting on a
    reply whose facts hold a trusted person's comment after the question that no reading covers
    yet reads by its texts (readings.item_rule, UNREAD), an agent's row, so a session reads what
    may be the answer instead of the maintainer holding what they already answered"""
    labels = issue_labels(issue)
    if DECISION_LABEL not in labels or UPSTREAM_LABEL in labels:
        return None
    author, association = login(issue.get("author")), str(issue.get("authorAssociation") or "NONE")
    if trusted_only and not trusted(author, association, bot_login) and not workflow_upgrade(issue):
        return None
    own = readings.own_body(issue, bot_login)
    body = node_body_turn(issue.get("body"), author, association, own, bot_login)  # #3612: asked before the comments
    found = decision(comment_tuples(issue, bot_login), bot_login, maintainers, body=body)
    if found[0] != "NEEDS_DECISION" or facts is None or not answer_unread(found, facts, bot_login):
        return found
    prose = readings.item_rule(facts, bot_login)
    return found if prose is None else (prose.state, prose.note or "")


def verify_closed(issue: dict[str, Any], bot_login: str | None) -> tuple[str, str] | None:
    """VERIFY_CLOSED for a person's item closed as completed by someone other than the
    --bot-login, with a ## Check section and no trusted verified comment after its close;
    None otherwise. Its comments are the ones fetch read back to its close"""
    if not checkable(issue, bot_login):
        return None
    events = issue["timelineItems"]["nodes"]
    actor = login(events[0].get("actor") if events else None)
    if bot_login is not None and same_login(actor, bot_login):
        return None
    if verified(issue, bot_login):
        return None
    return "VERIFY_CLOSED", f"closed by @{actor}: run its ## Check"


def verified(issue: dict[str, Any], bot_login: str | None) -> bool:
    """Whether a comment after the issue's last close has the verified marker as its first
    line, by an OWNER, MEMBER, or COLLABORATOR or the --bot-login"""
    since = closed_at(issue)
    return any(
        timestamp(c["createdAt"]) > since
        and thread_marks.opens(c["body"], thread_marks.VERIFIED)
        and by_trusted(c, bot_login)
        for c in issue["comments"]["nodes"]
    )


def parent_closed(issue: dict[str, Any], bot_login: str | None) -> tuple[str, str] | None:
    """VERIFY_CLOSED for a closed issue that owes its check (check_closable) when a pull request
    or a commit closed it (D-76), or, for a parent (spec 042), the --bot-login, and no trusted
    verified comment came after the close: never SUSPECT_CLOSE. None when it was verified"""
    events = issue["timelineItems"]["nodes"]
    closer = events[0].get("closer") if events else None
    if verified(issue, bot_login):
        return None
    if closer is None:
        return "VERIFY_CLOSED", f"closed by @{login(events[0].get('actor') if events else None)}: run its ## Check"
    if closer["__typename"] == "PullRequest":
        return "VERIFY_CLOSED", f"closed by #{closer['number']}: run its ## Check"
    return "VERIFY_CLOSED", f"closed by commit {closer.get('abbreviatedOid')}: run its ## Check"


@dataclass(frozen=True)
class Owed:
    """What classify_closed decides of a closed issue that owes its check, or that reads nothing
    further: VERIFY_CLOSED's line, or None"""

    verdict: tuple[str, str] | None


def owed_text(issue: dict[str, Any], bot_login: str | None) -> Owed | None:
    """classify_closed's check rules over the node's text: a person's item closed as completed
    (verify_closed), an upstream report (nothing), and an issue that owes its check closed by a
    pull request, a commit, or for a parent the --bot-login (parent_closed); None for any other
    issue, which close_confirmed and SUSPECT_CLOSE read on"""
    labels = issue_labels(issue)
    if person_item(issue) and issue["stateReason"] == "COMPLETED":
        # A person closes their own item by hand by design: never SUSPECT_CLOSE (spec 017)
        return Owed(verify_closed(issue, bot_login))
    if UPSTREAM_LABEL in labels:
        return Owed(None)  # the coordinator, or the maintainer without one, closes a report by hand (spec 038)
    if check_closable(issue, bot_login):
        # Closed by a pull request or a commit before its check ran, any issue (D-76), or a
        # parent by a session (spec 042); a trusted person's own close by hand is their call and
        # reads as before
        event = (issue["timelineItems"]["nodes"] or [{}])[0]
        by_bot = bot_login is not None and same_login(login(event.get("actor")), bot_login)
        if event.get("closer") is not None or (by_bot and parent_checkable(issue, bot_login)):
            return Owed(parent_closed(issue, bot_login))
    return None


def owed_facts(facts: ItemFacts, bot_login: str | None) -> Owed | None:
    """#2921, S-158-6: owed_text over a closed issue's facts (closed_facts), reading no text:
    its labels, how it closed, whether its body has a ## Check, its last close, its sub-issue
    count and its comments' verified markers (tests/test_s158_triage_closed.py)"""
    labels = facts.labels
    completed = facts.closed_as is Closed.COMPLETED
    close = facts.close
    actor = GHOST if close is None else close.actor
    if label_roles(labels) and completed:
        if not item_marks.check_of(facts, bot_login) or (bot_login is not None and same_login(actor, bot_login)):
            return Owed(None)
        return Owed(
            None if verified_facts(facts, bot_login) else ("VERIFY_CLOSED", f"closed by @{actor}: run its ## Check")
        )
    if UPSTREAM_LABEL in labels:
        return Owed(None)
    if not (completed and item_marks.check_of(facts, bot_login)):
        return None
    closer = close is not None and (close.pull is not None or close.commit is not None)
    by_bot = bot_login is not None and same_login(actor, bot_login)
    parent = (facts.child_count or 0) > 0
    if not closer and not (by_bot and parent):
        return None
    if verified_facts(facts, bot_login):
        return Owed(None)
    if close is not None and close.pull is not None:
        return Owed(("VERIFY_CLOSED", f"closed by #{close.pull}: run its ## Check"))
    if close is not None and close.commit is not None:
        return Owed(("VERIFY_CLOSED", f"closed by commit {close.commit}: run its ## Check"))
    return Owed(("VERIFY_CLOSED", f"closed by @{actor}: run its ## Check"))


def verified_facts(facts: ItemFacts, bot_login: str | None) -> bool:
    """verified over a closed issue's facts: a trusted verified marker after its last close"""
    if facts.close is None or facts.close.at is None:
        fail(f"closed issue #{facts.number} has no close event to check its close against")
    since = facts.close.at
    return any(
        r.at > since
        and opens_as(r, thread_marks.VERIFIED)
        and trusted(r.author.login, r.author.association.value, bot_login)
        for r in facts.comments
    )


def close_confirmed(issue: dict[str, Any], bot_login: str | None) -> bool:
    """Whether a comment after the issue's last close has the close-confirmed marker as its
    first line and comes from an OWNER, MEMBER, or COLLABORATOR or the --bot-login (D-29).
    An outsider's marker never counts, and one before the last close (a reopen and a new
    close) is stale; with no dated close event, no marker can be dated after it"""
    events = issue["timelineItems"]["nodes"]
    if not events or not events[0].get("createdAt"):
        return False
    since = closed_at(issue)
    return any(
        timestamp(c["createdAt"]) > since
        and thread_marks.opens(c["body"], thread_marks.CLOSE_CONFIRMED)
        and by_trusted(c, bot_login)
        for c in issue["comments"]["nodes"]
    )


def classify_closed(
    issue: dict[str, Any],
    hold: str,
    incident: str = INCIDENT_LABEL,
    bot_login: str | None = None,
    facts: ItemFacts | None = None,
) -> tuple[str, str] | None:
    """A closed issue's line, or None. #2921: with its facts (closed_facts), its check rules
    (VERIFY_CLOSED) read them and no text (owed_facts); close_confirmed and SUSPECT_CLOSE read
    the node as before"""
    labels = issue_labels(issue) if facts is None else facts.labels
    if hold in labels:
        return None
    owed = owed_text(issue, bot_login) if facts is None else owed_facts(facts, bot_login)
    if owed is not None:
        return owed.verdict
    if close_confirmed(issue, bot_login):
        return None  # every path below reads None or SUSPECT_CLOSE, which the marker ends (D-29)
    events = issue["timelineItems"]["nodes"]
    closer = events[0].get("closer") if events else None
    number = issue["number"]
    if closer is None:
        # an incident closes by hand once the environment is healthy again; its follow-up is
        # ship-watch's POSTMORTEM_DUE, not triage
        if issue["stateReason"] == "COMPLETED" and incident not in labels and not merged_mentions(issue):
            return "SUSPECT_CLOSE", "closed as completed by hand, and no merged PR mentions it"
        return None
    if closer["__typename"] == "PullRequest":
        return None if closer["merged"] else ("SUSPECT_CLOSE", f"closer PR #{closer['number']} is not merged")
    message: str = closer.get("message", "")
    # a commit of a merged PR that closes the issue may name it mid-line: the PR is the closer (#363)
    if number in line_closes(message) or merged_closers(issue):
        return None
    return "SUSPECT_CLOSE", f"commit {closer.get('abbreviatedOid')} names #{number} only mid-line"


def closed_rows(
    data: dict[str, Any],
    closed: int,
    hold: str,
    incident: str,
    bot_login: str | None,
    maintainers: Maintainers = None,
    facts: Sequence[ItemFacts | None] | None = None,
    trusted_only: bool = False,
) -> list[dict[str, Any]]:
    """The lines of closed issues: each of the ``closed`` most recently updated closed issues
    labelled needs-decision reads NEEDS_DECISION or DECIDED, or UNREAD while a trusted reply to
    its question waits unread, marked "closed" (closed_decision, #2455); then each closed issue
    labelled decided in the veto window reads VETOED, marked "closed", or nothing (spec 030).
    Each comes before any other state, as on an open issue, so such an issue gets no second line.
    Then the other ``closed`` most recently updated closed issues as classify_closed reads them,
    each by its own of ``facts`` (#2921), or by its text where the model refused them or none are given"""
    rows: list[dict[str, Any]] = []
    read: set[int] = set()  # the closed issues that have their line already
    recent = [without_refused_ids(i) for i in data["closed"]["nodes"][:closed]]
    known = [None] * len(recent) if facts is None else facts
    for issue, its in zip(recent, known, strict=True):
        verdict = closed_decision(issue, bot_login, trusted_only, its, maintainers)
        if verdict is not None:
            read.add(issue["number"])
            row = {"number": issue["number"], "state": verdict[0], "title": issue["title"], "note": verdict[1]}
            rows.append({**row, "closed": True})
    for issue in map(without_refused_ids, data["vetoable"]["nodes"]):
        verdict = None if issue["number"] in read else closed_vetoed(issue, bot_login, maintainers)
        if verdict is not None:
            read.add(issue["number"])
            row = {"number": issue["number"], "state": verdict[0], "title": issue["title"], "note": verdict[1]}
            rows.append({**row, "closed": True})
    for issue, its in zip(recent, known, strict=True):
        if issue["number"] in read:
            continue
        verdict = classify_closed(issue, hold, incident, bot_login, its)
        if verdict is not None:
            rows.append({"number": issue["number"], "state": verdict[0], "title": issue["title"], "note": verdict[1]})
    return rows


def declined_rows(
    nodes: Sequence[dict[str, Any]], bot_login: str | None, direction: DirectionIdReads, trusted_only: bool = False
) -> list[dict[str, Any]]:
    """Spec 111's DECLINE_RECHECK lines: of the issues the declined requests' search found, each
    closed as not planned whose newest trusted triage comment (D-16) is a Won't fix (non-goal)
    hitting an N-n the direction no longer lists, noted `N-n is no longer a non-goal`; with
    ``trusted_only``, one whose author isn't trusted reads nothing (D-16)"""
    rows: list[dict[str, Any]] = []
    for issue in nodes:
        if issue.get("state") != "CLOSED" or issue.get("stateReason") != "NOT_PLANNED":
            continue
        author, association = login(issue.get("author")), str(issue.get("authorAssociation") or "NONE")
        if trusted_only and not trusted(author, association, bot_login):
            continue
        body = trusted_verdict(issue["comments"]["nodes"], bot_login)
        verdict = None if body is None else verdict_marks.read(body, verdict_marks.REPO)
        hit = None if verdict is None else verdict.hits
        if hit is not None and direction.non_goal_gone(hit):
            note = f"{hit} is no longer a non-goal"
            rows.append({"number": issue["number"], "state": DECLINE_RECHECK, "title": issue["title"], "note": note})
    return rows
