"""The open items a pool review reads, and what ties one to another (spec 145)"""

import datetime as dt
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from shipmill.domain.author import Author
from shipmill.domain.items.command_marks import Said
from shipmill.domain.items.item_rules import trusted_said_holds
from shipmill.domain.items.item_text import GHOST, UTC, author_named, said_depends, said_verdict, timestamp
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

    def said(self) -> Said:
        """The comment as the triage rules read one: read without its databaseId, so no reading binds
        to it"""
        at = None if not self.created else timestamp(self.created).astimezone(UTC)
        return Said(self.body, author_named(self.login, self.association), None, at, None)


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

    def said(self) -> list[Said]:
        """Its comments as the triage rules read them, oldest first"""
        return [c.said() for c in self.comments]

    def verdict(self, bot_login: str | None) -> str | None:
        """Its newest trusted triage verdict's body (said_verdict, D-16); None without one"""
        return said_verdict(self.said(), bot_login)

    def depends(self, bot_login: str | None) -> list[ItemRef]:
        """What an issue depends on beyond its relations (said_depends, S-160-23). The body's author
        isn't read here, so it is no one's (NO_ONE, D-62, failing closed): where the App is set the
        body is never shipmill's own and its `item depends=` pair holds nothing; without one, its
        agent marker decides, as the triage read's"""
        owner, _, name = self.ref.repo.partition("/")
        found = said_depends(self.ref.number, self.body, NO_ONE, self.said(), (owner, name), bot_login)
        return [ref_of(f"{o}/{n}", number) for o, n, number in found]

    def holds(self, bot_login: str | None) -> list[ItemRef]:
        """What its trusted comments hold an issue on (trusted_said_holds, D-16)"""
        owner, _, name = self.ref.repo.partition("/")
        found = trusted_said_holds(self.ref.number, self.said(), (owner, name), bot_login)
        return [ref_of(f"{o}/{n}", number) for o, n, number in found]


NO_ONE: Author = author_named(GHOST, "NONE")  # whose a body read without its author is: no one's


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
    blocked-by relation, what it depends on beyond its relations (PoolItem.depends,
    S-160-23: shipmill's own body's `item depends=` pair, the App's waits-on comments; a `Depends
    on` line none), and a trusted hold of one naming the other (PoolItem.holds, D-16)"""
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
        for other in (*item.depends(bot_login), *item.holds(bot_login)):
            tie(ref, other)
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
