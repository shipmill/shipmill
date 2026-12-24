"""The triage read's nodes as `domain.ItemFacts`: a closed issue's, a related item's, and each item
source over what one read holds (ReadItems, RelationNodes) or over GitHub's states (StateReads).

Lifted from `state/triage.py` (spec 169, slice 7), which imports each name back.
"""

import datetime as dt
import json
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from shipmill.domain.author import app_of
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.item import Closed, CloseEvent, ItemFacts
from shipmill.domain.items.item_rules import timestamp
from shipmill.domain.items.item_text import UTC, Ref, fold, issue_labels, login, ref_of
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.source import Known, Unread
from shipmill.domain.items.triage_text import node_labels
from shipmill.domain.reference import ItemRef
from shipmill.forge.item_facts import NATIVE_FIELDS, body_facts, issue_facts, remarks
from shipmill.forge.repo_reads import Execute
from shipmill.forge.triage_queries import states_query


class StateReads:
    """#2923: ItemSource over GitHub's states of the items holds name, read with one
    states_query per read: each item's kind, whether it is open, when and how it closed, and,
    for one among ``labelled`` (a grouped request's opportunity, #2054), its labels; one GitHub
    gave no node for is Unread. It lists no repo and keeps nothing between reads"""

    def __init__(self, labelled: frozenset[Ref], run: Execute) -> None:
        self._labelled = labelled
        self._run = run

    def read(
        self, refs: Sequence[ItemRef], *, max_age: dt.timedelta, list_age: dt.timedelta | None = None
    ) -> Mapping[ItemRef, Known | Unread]:
        ordered = sorted({ref_of(r) for r in refs})
        if not ordered:
            return {}
        labelled = frozenset(r for r in ordered if fold(r) in {fold(x) for x in self._labelled})
        proc = self._run(["gh", "api", "graphql", "-f", f"query={states_query(ordered, labelled)}"])
        at = dt.datetime.now(UTC)
        data = json.loads(proc.stdout or "{}").get("data") or {}
        found: dict[ItemRef, Known | Unread] = {}
        for i, ref in enumerate(ordered):
            item = ItemRef(f"{ref[0]}/{ref[1]}", ref[2])
            facts = state_facts(item, (data.get(f"r{i}") or {}).get("issueOrPullRequest") or {})
            found[item] = Unread(item, "GitHub gave no state for it") if facts is None else Known(facts, at)
        return found

    def listed_at(self, repo: str) -> dt.datetime | None:
        return None

    def forget(self, refs: Iterable[ItemRef]) -> None:
        return None


def state_facts(ref: ItemRef, node: Mapping[str, Any]) -> ItemFacts | None:
    """#2923: states_query's node of an item as its facts: its kind, whether it is open, when it
    closed and how, and the labels it was read with; None for no node, or one without a state"""
    kind = node.get("__typename")
    state = node.get("state")
    if kind not in ("Issue", "PullRequest") or state is None:
        return None
    closed = node.get("closedAt") if state != "OPEN" else None
    if kind == "Issue":
        reason = node.get("stateReason") if state == "CLOSED" else None
        return ItemFacts(
            ref,
            Kind.ISSUE,
            open=state == "OPEN",
            closed_at=closed,
            closed_as=None if not reason else Closed(reason),
            labels=node_labels(dict(node)),
        )
    how = {"MERGED": Closed.MERGED, "CLOSED": Closed.UNMERGED}.get(state)
    return ItemFacts(ref, Kind.PULL, open=state == "OPEN", closed_at=closed, closed_as=how)


def related_facts(node: Mapping[str, Any]) -> ItemFacts | None:
    """#2921: a blockedBy, subIssues or parent node's facts, an issue's: whether it is open, when
    it closed and how (its stateReason), and what else the node was read with (#2923): a
    sub-issue's title and whether its body has a ## Check, a parent's milestone; None for a node
    read without its state"""
    state = node.get("state")
    if state is None:
        return None
    ref = ItemRef(node["repository"]["nameWithOwner"], int(node["number"]))
    if state not in ("OPEN", "CLOSED"):
        raise ShipmillError(f"{ref}: an issue's state GitHub doesn't give: {state!r}")
    reason = node.get("stateReason") if state == "CLOSED" else None
    owner, name = ref.repo.split("/")
    return ItemFacts(
        ref,
        Kind.ISSUE,
        open=state == "OPEN",
        closed_at=node.get("closedAt") if state == "CLOSED" else None,
        closed_as=None if not reason else Closed(reason),
        title=None if node.get("title") is None else str(node["title"]),
        # a sub-issue's body by its item pair alone, which needs no reading (facts_check)
        body=body_facts(node, (owner, name), None),
        milestone=(node.get("milestone") or {}).get("title"),
    )


class RelationNodes:
    """#2921: ItemSource over the forge relations one issue's read gave (blockedBy,
    subIssues): each related item's facts as that read gave them, read at ``read_at``, which is
    no older than any max_age the triage read asks, since they are its own read. An item it
    holds no node for, or a node read without its state, is Unread; it lists no repo"""

    def __init__(self, issue: Mapping[str, Any], read_at: dt.datetime) -> None:
        self._read_at = read_at
        self._known: dict[ItemRef, ItemFacts | None] = {}
        for field in NATIVE_FIELDS:
            for node in (issue.get(field) or {}).get("nodes", []):
                ref = ItemRef(node["repository"]["nameWithOwner"], int(node["number"]))
                self._known.setdefault(ref, related_facts(node))

    def read(
        self, refs: Sequence[ItemRef], *, max_age: dt.timedelta, list_age: dt.timedelta | None = None
    ) -> Mapping[ItemRef, Known | Unread]:
        found: dict[ItemRef, Known | Unread] = {}
        for ref in refs:
            facts = self._known.get(ref)
            if facts is None:
                why = "the issue's read gave no state for it" if ref in self._known else "no relation of the issue"
                found[ref] = Unread(ref, why)
            else:
                found[ref] = Known(facts, self._read_at)
        return found

    def listed_at(self, repo: str) -> dt.datetime | None:
        return None

    def forget(self, refs: Iterable[ItemRef]) -> None:
        for ref in refs:
            self._known.pop(ref, None)


def readable_facts(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None = None) -> ItemFacts | None:
    """#2915: issue_facts, or None for an issue whose facts the model refuses (a login GitHub
    gives that model.LOGIN doesn't take, such as an Enterprise managed user's with an
    underscore, or any other value its validation rejects): the triage read gates that issue by
    its text (gated) and writes it no cache row, and reads every other issue as before"""
    try:
        return issue_facts(issue, repo, bot_login)
    except ShipmillError, ValueError:
        return None


def close_event(issue: Mapping[str, Any]) -> CloseEvent | None:
    """#2921: a closed issue's last close from the closed issues' read, never its closer's
    message: when, who (as login() spells it), and the pull request or commit that closed it;
    None when the read gave no close event"""
    events = issue["timelineItems"]["nodes"]
    if not events:
        return None
    event = events[0]
    moment = event.get("createdAt")
    closer = event.get("closer")
    pull = commit = None
    if closer is not None:
        kind = closer.get("__typename")
        if kind == "PullRequest":
            pull = int(closer["number"])
        elif kind == "Commit" and isinstance(closer.get("abbreviatedOid"), str):
            commit = closer["abbreviatedOid"]
        else:
            raise ShipmillError(f"#{issue['number']}: a closer the read doesn't take: {closer!r}")
    at = timestamp(moment).astimezone(UTC) if moment else None
    return CloseEvent(at, login(event.get("actor")), pull, commit)


def closed_facts(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None = None) -> ItemFacts:
    """#2921, spec 158: a closed issue's facts from the closed issues' read: its title, labels,
    how it closed, whether its body has a ## Check, its last close (close_event), the forge's
    count of its sub-issues when the read asked for it, and each comment's remark, back to its
    close. No body, comment or commit text; what that read doesn't give stays empty"""
    ref = ItemRef("/".join(repo), int(issue["number"]))
    reason = issue.get("stateReason")
    count = (issue.get("subIssues") or {}).get("totalCount")
    app = app_of(bot_login)
    return ItemFacts(
        ref,
        Kind.ISSUE,
        open=False,
        title=str(issue["title"]),
        labels=issue_labels(issue),
        comments=remarks(issue["comments"]["nodes"], repo, app),
        closed_as=None if not reason else Closed(reason),
        close=close_event(issue),
        child_count=None if count is None else int(count),
        body=body_facts(issue, repo, app),
    )


def readable_closed(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None = None) -> ItemFacts | None:
    """closed_facts, or None for a closed issue whose facts the model refuses, as readable_facts:
    classify_closed reads that one by its text"""
    try:
        return closed_facts(issue, repo, bot_login)
    except ShipmillError, ValueError:
        return None


class ReadItems:
    """#2923: ItemSource over one triage read: each open issue's facts as readable_facts
    gives them, and each item the read relates to one (blockedBy, subIssues, parent) with the
    facts its node gave (related_facts), an open issue's own facts winning, all read at
    ``read_at``, which is no older than any max_age the triage read asks, since they are its own
    read. An open issue whose facts are refused, an item the read holds no node for, and a node
    read without its state are Unread; it lists no repo"""

    def __init__(
        self,
        issues: Sequence[Mapping[str, Any]],
        facts_of: Mapping[int, ItemFacts | None],
        repo: tuple[str, str],
        read_at: dt.datetime,
    ) -> None:
        self._read_at = read_at
        self._known: dict[ItemRef, ItemFacts | None] = {}
        self._why: dict[ItemRef, str] = {}
        # #2923: every node the read gave of one item, merged: a sub-issue's has its title and body,
        # a parent's its milestone, a blocker's neither; each field from the first node that has it
        merged: dict[ItemRef, dict[str, Any]] = {}
        nodes = [n for field in NATIVE_FIELDS for i in issues for n in (i.get(field) or {}).get("nodes", [])]
        for node in [*nodes, *(i["parent"] for i in issues if i.get("parent"))]:
            ref = ItemRef(node["repository"]["nameWithOwner"], int(node["number"]))
            fields = merged.setdefault(ref, {})
            for key, value in node.items():
                fields.setdefault(key, value)
        for ref, fields in merged.items():
            self._known[ref] = related_facts(fields)
        for number, facts in facts_of.items():
            ref = ItemRef("/".join(repo), number)
            self._known[ref] = facts
            if facts is None:
                self._why[ref] = "its facts are refused, it reads its text"

    def read(
        self, refs: Sequence[ItemRef], *, max_age: dt.timedelta, list_age: dt.timedelta | None = None
    ) -> Mapping[ItemRef, Known | Unread]:
        found: dict[ItemRef, Known | Unread] = {}
        for ref in refs:
            facts = self._known.get(ref)
            if facts is not None:
                found[ref] = Known(facts, self._read_at)
            elif ref in self._why:
                found[ref] = Unread(ref, self._why[ref])
            else:
                found[ref] = Unread(ref, "the read gave no state for it" if ref in self._known else "not in the read")
        return found

    def listed_at(self, repo: str) -> dt.datetime | None:
        return None

    def forget(self, refs: Iterable[ItemRef]) -> None:
        for ref in refs:
            self._known.pop(ref, None)
            self._why.pop(ref, None)
