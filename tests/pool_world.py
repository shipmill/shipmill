"""The pool commands on a GitHub in memory (spec 145): `Forge` answers their queries from the open items
and the record it holds, `Hub` makes their writes to it, and `review`, `propose_cluster` and `take` run an
operation on both and give the object its command prints"""

import dataclasses
import datetime as dt
from collections.abc import Callable, Collection, Mapping, Sequence
from typing import Any

import pytest

from shipmill.agent_marker import marked
from shipmill.domain.author import Association, Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import (
    Commented,
    CommentEdited,
    Created,
    ItemClosed,
    Labelled,
    Linked,
    Rewritten,
    Unlinked,
)
from shipmill.domain.items.item import Closed
from shipmill.domain.items.item_rules import WorkReads
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import LabelName, Labels
from shipmill.domain.items.link import LinkKind
from shipmill.domain.items.pool_findings import PoolDirection
from shipmill.domain.items.pool_proposal import ProposalKind, proposal_id, ref_of
from shipmill.domain.items.pull_plan import plan_serves
from shipmill.domain.items.relations import Linkable, RelationFailed
from shipmill.domain.items.thread import Post, Thread
from shipmill.domain.marks import question_family
from shipmill.domain.reference import ItemRef
from shipmill.forge.pool_hub import PoolReader
from shipmill.ops import Refused
from shipmill.ops.pool_propose_cluster import Cluster
from shipmill.ops.pool_propose_cluster import propose_cluster as propose_operation
from shipmill.ops.pool_record import Terms
from shipmill.ops.pool_review import review as review_operation
from shipmill.ops.pool_take import take as take_operation
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy
from shipmill.policy.decide import DecisionPolicy, Level, Zone
from shipmill.present.render import json_of

REPO = "o/r"
BOT = "app[bot]"


NOW = dt.datetime(2026, 12, 13, 10, 0, tzinfo=dt.UTC)
RECORD = 9000


def gnode(
    number: int,
    body: str = "",
    *,
    created: str = "2026-12-01T00:00:00Z",
    updated: str = "2026-12-01T00:00:00Z",
    edited: str | None = None,
    labels: tuple[str, ...] = (),
    parent: int | None = None,
    blockers: tuple[int, ...] = (),
    comments: tuple[dict[str, Any], ...] = (),
) -> dict[str, Any]:
    """An open issue as the full read's query returns it"""
    return {
        "number": number,
        "title": f"issue {number}",
        "body": body,
        "createdAt": created,
        "updatedAt": updated,
        "lastEditedAt": edited,
        "labels": {"nodes": [{"name": n} for n in labels]},
        "parent": None if parent is None else {"number": parent, "repository": {"nameWithOwner": REPO}},
        "blockedBy": {
            "nodes": [
                {"number": b, "state": "OPEN", "closedAt": None, "repository": {"nameWithOwner": REPO}}
                for b in blockers
            ]
        },
        "comments": {"nodes": list(comments)},
    }


def pnode(
    number: int, body: str = "", *, closes: tuple[int, ...] = (), updated: str = "2026-12-01T00:00:00Z"
) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"pull {number}",
        "body": body,
        "createdAt": "2026-12-01T00:00:00Z",
        "updatedAt": updated,
        "headRefOid": "b" * 40,
        "labels": {"nodes": []},
        "closingIssuesReferences": {"nodes": [{"number": c, "repository": {"nameWithOwner": REPO}} for c in closes]},
    }


class Forge:
    """GitHub as the pool commands see it: open issues and pull requests in the full read's
    shape, the record issue with its comments, and the repository's labels; every GraphQL call
    is counted by its kind and costs what GitHub charges for it"""

    def __init__(self, repo: str, issues: list[dict[str, Any]], pulls: list[dict[str, Any]], viewer: str = BOT) -> None:
        self.repo = repo
        self.issues = {n["number"]: n for n in issues}
        self.pulls = {n["number"]: n for n in pulls}
        self.viewer = viewer
        self.record: dict[str, Any] | None = None
        self.record_comments: list[dict[str, Any]] = []
        self.closed: dict[int, dict[str, Any]] = {}  # the issues a close took out of the pool
        self.closed_records: list[dict[str, Any]] = []
        self.closes: dict[int, tuple[str, Closed]] = {}  # who closed each, and how
        self.links: dict[tuple[int, int], str] = {}  # who linked a member to a root
        self.labels: set[str] = set()
        self.calls: list[str] = []
        self.costs: list[tuple[str, int]] = []
        self.clock = NOW

    # reads

    def graphql(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        assert query.rstrip().endswith("rateLimit { cost } }"), query[-80:]
        if "viewer { login }" in query:
            return self.answer("record", 1, {"viewer": {"login": self.viewer}, "repository": self.record_page(query)})
        if "before: $before" in query:
            assert self.record is not None and f"issue(number: {RECORD})" in query
            page = self.comments_page(query, int(variables["before"]))
            return self.answer("record comments", 1, {"repository": {"issue": {"comments": page}}})
        if "closingIssuesReferences" in query:
            return self.full("pullRequests", self.pulls, query, variables, 2)
        if "lastEditedAt" in query:
            return self.full("issues", self.issues, query, variables, 3)
        if "resource(url:" in query:
            raise AssertionError("no listed issue carries text-wait in these tests")
        listed = [self.listed(n) for n in self.issues.values()]
        pulls = [
            {k: n[k] for k in ("number", "title", "updatedAt", "labels")}
            | {"headRefOid": n.get("headRefOid", "a" * 40), "commits": {"nodes": []}}  # S-158-27
            | {"headRefName": f"branch-{n['number']}", "isCrossRepository": False}  # S-161-4
            for n in self.pulls.values()
        ]
        if self.record is not None:
            listed.append(self.listed(self.record_as_issue()))
        cost = -(-(1 + 2 * len(listed) + len(pulls)) // 100)
        page = {"pageInfo": {"hasNextPage": False, "endCursor": None}}
        return self.answer(
            "list", cost, {"repository": {"issues": {**page, "nodes": listed}, "pulls": {**page, "nodes": pulls}}}
        )

    def answer(self, kind: str, cost: int, data: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(kind)
        self.costs.append((kind, cost))
        return {"data": {**data, "rateLimit": {"cost": cost}}}

    def full(
        self, name: str, nodes: Mapping[int, Any], query: str, variables: Mapping[str, str], per: int
    ) -> dict[str, Any]:
        first = int(query.split("first: ", 1)[1].split(",", 1)[0])
        ordered = sorted(nodes.values(), key=lambda n: n["updatedAt"], reverse=True)
        start = int(variables.get("after", "0"))
        page = ordered[start : start + first]
        more = start + first < len(ordered)
        cost = max(1, round((1 + per * len(page)) / 100))
        info = {"hasNextPage": more, "endCursor": str(start + first) if more else None}
        return self.answer(name, cost, {"repository": {name: {"pageInfo": info, "nodes": page}}})

    @staticmethod
    def listed(n: dict[str, Any]) -> dict[str, Any]:
        return {
            "number": n["number"],
            "title": n["title"],
            "updatedAt": n["updatedAt"],
            "labels": n["labels"],
            "blockedBy": {**n["blockedBy"], "pageInfo": {"hasNextPage": False, "endCursor": None}},
        }

    def record_as_issue(self) -> dict[str, Any]:
        assert self.record is not None
        return gnode(RECORD, self.record["body"], updated=self.record["updatedAt"], labels=("shipmill-pool-review",))

    def record_page(self, query: str) -> dict[str, Any]:
        closed = {"nodes": list(reversed(self.closed_records))}  # the newest first, as the query asks
        if self.record is None:
            return {"issues": {"nodes": []}, "closed": closed}
        node = {**self.record, "comments": self.comments_page(query, len(self.record_comments))}
        return {"issues": {"nodes": [node]}, "closed": closed}

    def close_record(self) -> None:
        """Someone closes the record issue"""
        page = {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": self.record_comments}
        assert self.record is not None
        self.closed_records.append({**self.record, "number": RECORD - 1, "comments": page})
        self.record, self.record_comments = None, []

    def comments_page(self, query: str, before: int) -> dict[str, Any]:
        """The record's `comments(last: N[, before: cursor])`, a cursor being a comment's index"""
        last = int(query.split("comments(last: ", 1)[1].split(")", 1)[0].split(",", 1)[0])
        start = max(0, before - last)
        info = {"hasPreviousPage": start > 0, "startCursor": str(start)}
        return {"pageInfo": info, "nodes": self.record_comments[start:before]}

    def stamp(self) -> str:
        return self.clock.strftime("%Y-%m-%dT%H:%M:%SZ")

    def later(self, minutes: int) -> None:
        self.clock += dt.timedelta(minutes=minutes)

    def note(self, by: str, text: str, until: str | None, association: str = "OWNER") -> None:
        """A decision note on the record, as `shipmill decision note` writes it"""
        self.later(1)
        keys = {"by": by, "choice": text} | ({} if until is None else {"until": until})
        body = marked(f"{question_family.pair(question_family.NOTE_KIND, **keys)}\n\nRecorded by Claude Code.")
        self.record_comments.append(
            {
                "databaseId": len(self.record_comments) + 1,
                "author": {"login": "app", "__typename": "Bot"},
                "authorAssociation": association,
                "body": body,
                "createdAt": self.stamp(),
            }
        )

    def close(self, number: int, by: str, reason: Closed) -> None:
        self.closed[number] = self.issues.pop(number)
        self.closes[number] = (by, reason)

    def link(self, member: int, root: int, by: str) -> None:
        self.issues[member]["blockedBy"]["nodes"].append(
            {"number": root, "state": "OPEN", "closedAt": None, "repository": {"nameWithOwner": REPO}}
        )
        self.links[member, root] = by


class Hub:
    """The writes, each recorded in `writes`, made to the forge so a later read sees them. `fail` names the
    write that breaks, `after` how many of its kind land first, and `refuse_links` the members whose relation
    the forge refuses"""

    def __init__(
        self,
        forge: Forge,
        refuse_links: frozenset[int] = frozenset(),
        fail: str | None = None,
        after: int = 0,
    ) -> None:
        self.forge = forge
        self.writes: list[tuple[Any, ...]] = []
        self.rest_calls = 0
        self.refuse_links = refuse_links
        self.fail = fail
        self.after = after

    @property
    def repo(self) -> str:
        return self.forge.repo

    @property
    def bot(self) -> str:
        return self.forge.viewer.removesuffix("[bot]")

    def wrote(self, *what: Any) -> None:
        self.rest_calls += 1
        if self.fail is not None and what[0] == self.fail:
            if self.after == 0:
                raise ShipmillError(f"gh {what[0]} exited 1")
            self.after -= 1
        self.writes.append(what)

    # -- the record and the comments ---------------------------------------------------------------

    def vet(self, body: str) -> None:
        assert len(body) <= 65536, "GitHub refuses a body this long"

    def create_issue(self, title: str, body: str, labels: Sequence[str] = ()) -> Created:
        self.wrote("open", title, *labels)
        self.forge.record = {
            "number": RECORD,
            "author": {"login": self.bot, "__typename": "Bot"},
            "editor": None,
            "body": marked(body),
            "updatedAt": self.forge.stamp(),
        }
        return Created(ItemRef(self.repo, RECORD), Kind.ISSUE, title, self.url(RECORD))

    def rewrite(self, ref: ItemRef, body: str) -> Rewritten:
        self.wrote("body", ref.number)
        assert self.forge.record is not None and ref.number == RECORD
        self.forge.record |= {
            "body": marked(body),
            "editor": {"login": self.bot, "__typename": "Bot"},
            "updatedAt": self.forge.stamp(),
        }
        return Rewritten(ref)

    def comment(self, ref: ItemRef, body: str) -> Commented:
        number = ref.number
        self.wrote("comment", number, body)
        said = {
            "author": {"login": self.bot, "__typename": "Bot"},
            "authorAssociation": "NONE",
            "body": marked(body),
            "createdAt": self.forge.stamp(),
        }
        if number == RECORD:
            self.forge.record_comments.append({**said, "databaseId": 500 + len(self.forge.record_comments)})
        else:
            self.node(number)["comments"]["nodes"].append(said)
        author = Author(self.forge.viewer, Association.NONE, bot=True)
        return Commented(ref, 1, author, body, self.forge.clock, f"{self.url(number)}#issuecomment-1")

    def edit_comment(self, ref: ItemRef, comment: int, body: str) -> CommentEdited:
        self.wrote("edit", str(comment))
        for c in self.forge.record_comments:
            if c["databaseId"] == comment:
                c["body"] = marked(body)
        return CommentEdited(ref, comment, body, self.forge.clock, f"{self.url(ref.number)}#issuecomment-{comment}")

    def delete_comment(self, ref: ItemRef, comment: int) -> Rewritten:
        raise AssertionError("no pool command deletes a comment")

    # -- an item -----------------------------------------------------------------------------------

    def url(self, number: int) -> str:
        return f"https://github.com/{self.repo}/issues/{number}"

    def node(self, number: int) -> dict[str, Any]:
        found: dict[str, Any] = self.forge.issues.get(number) or self.forge.closed[number]
        return found

    def thread(self, number: int) -> Thread:
        node = self.node(number)

        def post(said: Mapping[str, Any]) -> Post:
            by = said.get("author") or {"login": "someone", "__typename": "User"}
            bot = by["__typename"] == "Bot"
            login = f"{by['login']}[bot]" if bot else by["login"]
            at = dt.datetime.fromisoformat(said["createdAt"])
            return Post(Author(login, Association(said.get("authorAssociation", "NONE")), bot), at, said["body"])

        return Thread(
            ItemRef(self.repo, number),
            Kind.ISSUE,
            number in self.forge.issues,
            node["title"],
            Labels.of(n["name"] for n in node["labels"]["nodes"]),
            post(node),
            tuple(map(post, node["comments"]["nodes"])),
            self.forge.viewer,
        )

    def close_issue(self, ref: ItemRef, reason: Closed) -> ItemClosed:
        self.wrote({Closed.DUPLICATE: "close", Closed.NOT_PLANNED: "close not planned"}[reason], ref.number)
        self.forge.close(ref.number, self.forge.viewer, reason)
        return ItemClosed(ref, self.forge.clock, self.forge.viewer, reason)

    def closed(self, ref: ItemRef) -> ItemClosed | None:
        if ref.number in self.forge.issues:
            return None
        by, reason = self.forge.closes.get(ref.number, ("someone", Closed.COMPLETED))
        return ItemClosed(ref, self.forge.clock, by, reason)

    # -- the labels --------------------------------------------------------------------------------

    def add_label(self, thread: Thread, label: str) -> Labelled:
        return self.mark(thread.ref, label)

    def remove_label(self, thread: Thread, label: str) -> Labelled:
        return self.unmark(thread.ref, label)

    def mark(self, ref: ItemRef, label: str) -> Labelled:
        self.wrote("label", ref.number, label)
        self.node(ref.number)["labels"]["nodes"].append({"name": label})
        return Labelled(ref, added=(LabelName(label),))

    def unmark(self, ref: ItemRef, label: str) -> Labelled:
        raise AssertionError("no pool command takes a label off")

    def has_label(self, name: str) -> bool:
        self.rest_calls += 1
        return name in self.forge.labels

    def ensure_label(self, name: str) -> None:
        self.wrote("create-label", name)
        self.forge.labels.add(name)

    # -- the relations -----------------------------------------------------------------------------

    def item(self, ref: ItemRef, *, as_writer: bool = False) -> Linkable:
        node = self.node(ref.number)
        return Linkable(
            ref=ref,
            node=str(ref.number),
            kind=Kind.ISSUE,
            open=ref.number in self.forge.issues,
            private=False,
            body=node["body"],
        )

    def related(self, one: Linkable, other: Linkable, kind: LinkKind) -> bool:
        blocked = self.node(one.ref.number)["blockedBy"]["nodes"]
        return other.ref.number in [b["number"] for b in blocked]

    def unblocked(self, one: Linkable, wanted: Collection[ItemRef]) -> frozenset[ItemRef]:
        return frozenset()

    def loop(self, one: Linkable, other: Linkable) -> tuple[ItemRef, ...] | None:
        return None

    def relate(self, one: Linkable, other: Linkable, kind: LinkKind) -> Linked:
        if one.ref.number in self.refuse_links:
            raise RelationFailed("the forge refused it")
        self.wrote("link", one.ref.number, other.ref.number)
        self.forge.link(one.ref.number, other.ref.number, self.forge.viewer)
        return Linked(one.ref, other.ref, kind)

    def unrelate(self, one: Linkable, other: Linkable, kind: LinkKind) -> Unlinked:
        raise AssertionError("no pool command takes a link off")

    def linked_by(self, item: ItemRef, blocker: ItemRef) -> str | None:
        return self.forge.links.get((item.number, blocker.number))


# -- the operations, as their commands run them -----------------------------------------------------

type Reader = Callable[[str], Callable[[str, Mapping[str, Any]], dict[str, Any]]]
"""A repo's GraphQL, by its name"""


@dataclasses.dataclass(frozen=True)
class Settings:
    """A command's terms, the product's repos `--product` reads, and what the held pool reads of accepted
    work in place of the live reads"""

    terms: Terms
    product: tuple[str, ...] = ()
    work: Callable[[], WorkReads] | None = None

    def but(self, **terms: Any) -> Settings:
        return dataclasses.replace(self, terms=dataclasses.replace(self.terms, **terms))


class Reads(PoolReader):
    def __init__(self, s: Settings, read: Reader, repo: str) -> None:
        super().__init__({name: read(name) for name in (repo, *s.product)}, lambda line: None)
        self._work = s.work

    def work(self) -> WorkReads:
        return super().work() if self._work is None else self._work()


def settings(
    *,
    triage: str = "act",
    verdict: str | None = None,
    implementation: str | None = None,
    direction: PoolDirection | None = None,
    product: tuple[str, ...] = (),
) -> Settings:
    configured = {} if verdict is None else {Zone.TRIAGE_VERDICT: Level(verdict)}
    if implementation is not None:
        configured[Zone.IMPLEMENTATION] = Level(implementation)
    terms = Terms(
        autonomy=AutonomyPolicy(triage=Autonomy(triage)),
        decisions=DecisionPolicy(configured),
        now=NOW,
        maintainers=("romamo",),
        direction=direction,
    )
    return Settings(terms, product)


def reader(forge: Forge) -> Reader:
    return lambda repo: forge.graphql


def review(s: Settings, read: Reader, hub: Hub, dry_run: bool) -> dict[str, Any]:
    return dict(json_of(review_operation(Reads(s, read, hub.repo), hub, s.terms, plan_serves, dry_run).result))


def propose_cluster(
    s: Settings, read: Reader, hub: Hub, root: str, members: Sequence[str], case: str, dry_run: bool
) -> dict[str, Any]:
    given = Cluster(root=root, members=tuple(members), case=case, dry_run=dry_run)
    return dict(json_of(propose_operation(Reads(s, read, hub.repo), hub, s.terms, given).result))


def take(s: Settings, read: Reader, hub: Hub, pid: str, dry_run: bool) -> dict[str, Any]:
    return dict(json_of(take_operation(Reads(s, read, hub.repo), hub, s.terms, pid, dry_run).result))


def run_review(forge: Forge, hub: Hub, s: Settings | None = None, dry: bool = False) -> dict[str, Any]:
    return review((s or settings()).but(now=forge.clock), reader(forge), hub, dry)


def ref(number: int, repo: str = REPO) -> ItemRef:
    return ref_of(repo, number)


def words(start: int, count: int) -> str:
    """A run of words no other run shares"""
    return " ".join(f"w{start + k}" for k in range(count))


def codes(error: ShipmillError) -> list[str]:
    assert isinstance(error, Refused), error
    return [r.code.value for r in error.refusals]


def refused(call: Any) -> Refused:
    with pytest.raises(Refused) as caught:
        call()
    return caught.value


def dup_forge(*extra: dict[str, Any], pulls: tuple[dict[str, Any], ...] = ()) -> Forge:
    text = words(0, 30)
    return Forge(REPO, [gnode(1, text), gnode(2, text, created="2026-12-02T00:00:00Z"), *extra], list(pulls))


def dup_id() -> str:
    return proposal_id(ProposalKind.DUPLICATE, (ref(1), ref(2))).value


def cluster_forge() -> Forge:
    return Forge(
        REPO,
        [gnode(1), gnode(2), gnode(3, blockers=(1,)), gnode(4, blockers=(5,)), gnode(5)],
        [],
    )


def propose(forge: Forge, hub: Hub, root: str, *members: str, s: Settings | None = None) -> dict[str, Any]:
    return propose_cluster(s or settings(), reader(forge), hub, root, list(members), "one cause", False)


def touch(forge: Forge, number: int) -> None:
    """Something changed on an open item after the newest run"""
    forge.later(5)
    forge.issues[number]["updatedAt"] = forge.stamp()
