"""The open items a pool review reads, and what ties one to another (spec 145)"""

import datetime as dt
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from shipmill.domain.items.item_rules import trusted_holds
from shipmill.domain.items.item_text import item_depends
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.label_registry import PROJECT
from shipmill.domain.items.pool_proposal import ref_of
from shipmill.domain.reference import ItemRef


@dataclass(frozen=True, slots=True)
class PoolComment:
    """A comment as read: its author's login (a Bot's with [bot]), association, body, and time"""

    login: str
    association: str
    body: str
    created: str

    def node(self) -> dict[str, Any]:
        """The comment as the triage rules read one from GraphQL"""
        return {
            "author": {"login": self.login},
            "authorAssociation": self.association,
            "body": self.body,
            "createdAt": self.created,
        }


@dataclass(frozen=True, slots=True)
class PoolItem:
    """One open item as the full read gives it. A pull request has no parent, blockers or
    comments here, and has its head and the issues it closes"""

    ref: ItemRef
    kind: Kind
    title: str
    body: str
    created: dt.datetime
    updated: dt.datetime
    edited: str | None  # lastEditedAt as GitHub wrote it, None when never edited
    labels: Labels
    parent: ItemRef | None = None
    blockers: tuple[ItemRef, ...] = ()  # the open items it is blocked by
    comments: tuple[PoolComment, ...] = ()
    head: str | None = None  # a pull request's headRefOid
    closes: tuple[ItemRef, ...] = ()  # the issues a pull request closes
    author: str = "ghost"  # the body's author, a Bot's with [bot] (spec 165: who filed an issue)
    association: str = "NONE"  # a pull request's author's (D-16: whose spec holds an issue)

    def node(self) -> dict[str, Any]:
        """The item as the triage rules read one from GraphQL, its body's author unread"""
        return {"number": self.ref.number, "body": self.body, "comments": {"nodes": [c.node() for c in self.comments]}}

    def depends_node(self) -> dict[str, Any]:
        """The node item_depends reads: the body's author isn't read here, so it is no one's (D-62,
        failing closed): where the App is set the body is never shipmill's own and its `item
        depends=` pair holds nothing; without one, its agent marker decides, as the triage read's"""
        return {**self.node(), "author": None, "authorAssociation": "NONE"}


@dataclass(frozen=True, slots=True)
class Pool:
    """The open items read, by reference; home is the repository the review runs in"""

    home: str
    items: Mapping[ItemRef, PoolItem]
    partial: bool = False

    def issues(self) -> list[PoolItem]:
        return [i for _, i in sorted(self.items.items()) if i.kind is Kind.ISSUE]

    def pulls(self) -> list[PoolItem]:
        return [i for _, i in sorted(self.items.items()) if i.kind is Kind.PULL]

    def open_issue(self, ref: ItemRef) -> bool:
        found = self.items.get(ref)
        return found is not None and found.kind is Kind.ISSUE


def joins(pool: Pool, bot_login: str | None) -> dict[ItemRef, set[ItemRef]]:
    """Each open issue's joins to other open items, both ways: a parent and its sub-issue, a
    blocked-by relation, what it depends on beyond its relations (item_depends,
    S-160-23: shipmill's own body's `item depends=` pair, the App's waits-on comments; a `Depends
    on` line none), and a trusted hold of one naming the other (trusted_holds, D-16)"""
    found: dict[ItemRef, set[ItemRef]] = {ref: set() for ref in pool.items}

    def tie(a: ItemRef, b: ItemRef) -> None:
        if a != b and a in found and b in found:
            found[a].add(b)
            found[b].add(a)

    for item in pool.issues():
        ref = item.ref
        if item.parent is not None:
            tie(ref, item.parent)
        for blocker in item.blockers:
            tie(ref, blocker)
        owner, _, name = ref.repo.partition("/")
        for owner_, name_, number in item_depends(item.depends_node(), (owner, name), bot_login):
            tie(ref, ref_of(f"{owner_}/{name_}", number))
        for owner_, name_, number in trusted_holds(item.node(), (owner, name), bot_login):
            tie(ref, ref_of(f"{owner_}/{name_}", number))
    return found


def open_pulls(pool: Pool) -> dict[ItemRef, list[ItemRef]]:
    """Each open issue's open pull requests, by GitHub's closing references"""
    found: dict[ItemRef, list[ItemRef]] = {}
    for pull in pool.pulls():
        for closed in pull.closes:
            found.setdefault(closed, []).append(pull.ref)
    return found


def heads(pool: Pool) -> list[PoolItem]:
    return [i for i in pool.issues() if PROJECT in i.labels]


def project_head(pool: Pool, ref: ItemRef) -> ItemRef | None:
    """The project head an item belongs to: itself, or the nearest ancestor labelled project; a
    pull request's is that of the first issue it closes"""
    item = pool.items.get(ref)
    if item is not None and item.kind is Kind.PULL:
        return next((h for h in (project_head(pool, c) for c in item.closes) if h is not None), None)
    seen: set[ItemRef] = set()
    while item is not None and item.ref not in seen:
        if PROJECT in item.labels:
            return item.ref
        seen.add(item.ref)
        item = None if item.parent is None else pool.items.get(item.parent)
    return None


def waits_on(pool: Pool, start: ItemRef) -> set[ItemRef]:
    """Every open item start waits on, through blocked-by relations, transitively"""
    found: set[ItemRef] = set()
    todo = [start]
    while todo:
        item = pool.items.get(todo.pop())
        for blocker in () if item is None else item.blockers:
            if blocker not in found:
                found.add(blocker)
                todo.append(blocker)
    return found


def linked(pool: Pool, root: ItemRef, members: Iterable[ItemRef]) -> bool:
    return all(root in pool.items[m].blockers for m in members if m in pool.items)
