"""An upstream report as the product's coordinator reads one (spec 038, D-47): its children, and the
state that says what the coordinator owes it. The coordinator, the home repo's gate, routes each report
to the repos that own it and closes it once they are done. `ReportState` says what each state is read from.

`needs-decision` is read first, then the children, then the check. The check and the check-failed
comment are read as `state triage` reads a parent's (`has_check`, `parent_check`), the newest child
close the latest `closedAt` among its children."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import STANDS_IN, STANDS_IN_REF
from shipmill.domain.items import readings, triage_text
from shipmill.domain.items.answers import Maintainers
from shipmill.domain.items.item_rules import (
    DECISION_LABEL,
    comment_tuples,
    has_check,
    native_holds,
    node_body_turn,
    parent_check,
)
from shipmill.domain.items.item_text import Ref, fold, issue_labels, item_depends, login, trusted


class ReportState(StrEnum):
    """What a report owes the coordinator"""

    ROUTE_DUE = "ROUTE_DUE"
    """No children and no needs-decision label: find the owning repos and route it. A "Stands in for
    owner/repo#N" line of its body puts "link owner/repo#N" in the note, the issue to make its child;
    without one the note is "no children" """

    ANSWERED = "ANSWERED"
    """Labelled needs-decision and its question has a reply: route it by the answer"""

    CLOSE_DUE = "CLOSE_DUE"
    """Every child closed; the note starts "completed", or "not_planned" when any child closed as not
    planned (or is a pull request closed unmerged), then each child as owner/repo#N:state. A report
    with a check reads CLOSE_DUE only "not_planned": its work didn't land, so there is nothing to check"""

    VERIFY_DUE = "VERIFY_DUE"
    """A report with a check (spec 042: its body's reading `check=yes`, spec 160, never its `## Check`
    section alone) whose children all closed, none as not planned, with no check-failed comment after
    the newest child close: run its `## Check`"""

    CHECK_FAILED = "CHECK_FAILED"
    """Such a report with a check-failed comment by an author D-16 trusts or the bot login after the
    newest child close: file the fix as a new child"""

    ASKED = "ASKED"
    """Labelled needs-decision and its question has no reply: it waits on the maintainer. Also a report
    with a check whose children landed and whose newest check comment is check-waiting: a person runs
    its check by hand (#740)"""

    CHILD_UNREADABLE = "CHILD_UNREADABLE"
    """A child outside the product can't be read any more, deleted or made private (D-243): a person takes
    the wait off or restores the access. The note names each such child and GitHub's reason, then the
    children as ROUTED's does"""

    ROUTED = "ROUTED"
    """A child is still open; the note is "children K/N closed", then each child"""

    UNTRUSTED = "UNTRUSTED"
    """Its author is neither one D-16 trusts in its repo nor the bot login: its text, labels, children
    and comments are never read"""


ACTION = (
    ReportState.ROUTE_DUE,
    ReportState.ANSWERED,
    ReportState.CLOSE_DUE,
    ReportState.VERIFY_DUE,
    ReportState.CHECK_FAILED,
)
"""The states the coordinator acts on"""

CLOSED = frozenset({"CLOSED", "NOT_PLANNED", "MERGED", "CLOSED_UNMERGED"})
"""A child that holds nothing: closed in any way, a pull request merged or closed unmerged"""

NOT_LANDED = frozenset({"NOT_PLANNED", "CLOSED_UNMERGED"})
"""A child whose work never landed: the report closes as not planned, so the agent decides again"""


@dataclass(frozen=True, slots=True)
class Child:
    """A child's state as `ref_state` reads it, and when it closed, None while open; or `UNREADABLE`, with
    GitHub's reason in `unread`"""

    state: str
    closed: str | None
    unread: str | None = None

    @classmethod
    def unreadable(cls, why: str) -> Child:
        return cls("UNREADABLE", None, why)


@dataclass(frozen=True, slots=True)
class ReportRow:
    """One open report: its `owner/repo#N`, its state and what that was read from"""

    ref: str
    state: ReportState
    note: str


def named(ref: Ref) -> str:
    return f"{ref[0]}/{ref[1]}#{ref[2]}"


def stand_ins(body: str) -> list[str]:
    """The issues a stand-in's "Stands in for owner/repo#N" lines name, each once, as written"""
    found = (
        f"{m['owner']}/{m['name']}#{m['num']}"
        for line in STANDS_IN.finditer(body)
        for m in STANDS_IN_REF.finditer(line["refs"])
    )
    return list(dict.fromkeys(found))


def untrusted(item: Mapping[str, Any], bot_login: str | None) -> str | None:
    """The note of a report by an author D-16 doesn't trust, None for one it does"""
    author, association = login(item.get("author")), str(item.get("authorAssociation") or "NONE")
    if trusted(author, association, bot_login):
        return None
    return f"opened by @{author} ({association.lower()})"


def children(issue: dict[str, Any], repo: str, bot_login: str | None) -> tuple[dict[Ref, Child], list[Ref]]:
    """A report's children: its sub-issues with their states and close times, and the refs it depends
    on (`item_depends`, S-160-23) that no sub-issue already names (case ignored), whose states are
    still to read; never itself"""
    owner, _, name = repo.partition("/")
    keys: set[Ref] = {fold((owner, name, int(issue["number"])))}
    known: dict[Ref, Child] = {}
    for ref, (_, state, closed) in native_holds(issue).items():
        if fold(ref) not in keys:
            keys.add(fold(ref))
            known[ref] = Child(state, closed)
    pending = []
    for ref in item_depends(issue, (owner, name), bot_login):
        if fold(ref) not in keys:
            keys.add(fold(ref))
            pending.append(ref)
    return known, pending


def decision(
    issue: dict[str, Any], bot_login: str | None, maintainers: Maintainers = None
) -> tuple[ReportState, str] | None:
    """ASKED or ANSWERED for a report labelled needs-decision, by the triage read's rule"""
    if DECISION_LABEL not in issue_labels(issue):  # spec 151: case-blind, as GitHub compares names
        return None
    comments = comment_tuples(issue, bot_login)
    who, association = login(issue.get("author")), str(issue.get("authorAssociation") or "NONE")
    own = readings.own_body(issue, bot_login)
    body = node_body_turn(issue.get("body"), who, association, own, bot_login)  # #3612: asked before the comments
    state, note = triage_text.decision(comments, bot_login, maintainers, body=body)
    return (ReportState.ANSWERED if state == "DECIDED" else ReportState.ASKED), note


def classify(
    issue: dict[str, Any],
    kids: Mapping[Ref, Child],
    bot_login: str | None,
    ref: str = "the report",
    maintainers: Maintainers = None,
) -> tuple[ReportState, str]:
    """A trusted report's state and note from its labels, comments, and children with their states and
    close times"""
    asked = decision(issue, bot_login, maintainers)
    if asked is not None:
        return asked
    if not kids:
        links = " ".join(f"link {link}" for link in stand_ins(str(issue.get("body") or "")))
        return ReportState.ROUTE_DUE, links or "no children"
    shown = " ".join(f"{named(at)}:{kids[at].state.lower()}" for at in sorted(kids, key=fold))
    closed = sum(1 for kid in kids.values() if kid.state in CLOSED)
    progress = f"children {closed}/{len(kids)} closed {shown}"
    lost = [f"{named(at)} can't be read: {kids[at].unread}" for at in sorted(kids, key=fold) if kids[at].unread]
    if lost:
        return ReportState.CHILD_UNREADABLE, f"{'; '.join(lost)}, {progress}"
    if closed < len(kids):
        return ReportState.ROUTED, progress
    if any(kid.state in NOT_LANDED for kid in kids.values()):
        return ReportState.CLOSE_DUE, f"not_planned, {progress}"
    if not has_check(issue, bot_login):  # spec 160: its item pair, or a person's `read check=yes`
        return ReportState.CLOSE_DUE, f"completed, {progress}"
    state, note = parent_check(issue["comments"]["nodes"], bot_login, close_times(kids, ref), progress)
    # a check a person runs by hand waits on them as a question does (#740)
    return (ReportState.ASKED if state == "WITH_PERSON" else ReportState(state)), note


def close_times(kids: Mapping[Ref, Child], ref: str) -> list[str]:
    """When each closed child closed; one GitHub gave no time for refuses the read"""
    untimed = sorted(named(at) for at, kid in kids.items() if kid.closed is None)
    if untimed:
        raise ShipmillError(f"reading {ref}: GitHub gave no close time for its closed children {' '.join(untimed)}")
    return [kid.closed for kid in kids.values() if kid.closed is not None]


def action(rows: Sequence[ReportRow]) -> bool:
    """Whether a report needs the coordinator"""
    return any(row.state in ACTION for row in rows)
