"""Spec 145: a pool review reads one repository's open issues and pull requests, or a product's
from its home, and proposes: duplicates among the issues, root-cause clusters a session judged
from the review's seeds, focus moves, and the pool against the direction (work serving no open
goal, open goals no work serves). It never decides a move that is the maintainer's.

Its record lives on the forge (N-2): one issue per repository, labelled `shipmill-pool-review`,
whose body holds the open proposals and whose run comments hold the history a later run reads.
What it writes as the App it writes through operations shaped as spec 143 says: every rule is
checked before any write, and a refusal names each rule that failed with its stable `Code`.

Every GitHub read is one GraphQL call through `shipmill gh`'s path, given here as a `GraphQL`
callable, and every write goes through a `Hub`, so tests pass fakes."""

import datetime as dt
import hashlib
import itertools
import json
import math
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

from shipmill import agent_marker, cli_command, item_list, item_marks, item_rules, link, model, pool_marks, verdicts
from shipmill.app_gh import ADVISORY
from shipmill.asking import decided_body
from shipmill.autonomy import HOLD_LABEL, Autonomy, AutonomyPolicy, Hold, Stage, StageKind
from shipmill.domain.author import app_of
from shipmill.errors import ReleaseError
from shipmill.forge import item_facts as forge_facts
from shipmill.forge import triage_reads
from shipmill.item_list import GraphQL
from shipmill.label_registry import DECIDED, FOCUS, GOAL_PLAN, HELD, PLANNED, POOL_REVIEW, PROJECT, look
from shipmill.link import ChainsRunner
from shipmill.model import ItemRef
from shipmill.model import Kind as ItemKind
from shipmill.operations import Code, Next, Refusal, collect, failure, refuse
from shipmill.policy.decide import DecisionPolicy, Level, Zone
from shipmill.state import triage

# -- the shapes every layer shares --------------------------------------------------------------

_PROPOSAL_ID = re.compile(r"P-[0-9a-f]{8}")
_FINGERPRINT = re.compile(r"[0-9a-f]{8}")


def ref_of(repo: str, number: int) -> ItemRef:
    """An open item of the pool: S-153-1, a `model.ItemRef` whose repository is lowercased as
    GitHub compares it, so the record, the proposal ids and the fingerprints, which hash its text,
    spell it as they always have (S-153-8)"""
    return ItemRef(repo.lower(), number)


@dataclass(frozen=True, slots=True)
class ProposalId:
    """`P-` and eight hex digits of the SHA-256 of a proposal's kind and sorted items"""

    value: str

    def __post_init__(self) -> None:
        if not _PROPOSAL_ID.fullmatch(self.value):
            raise ReleaseError(f"a proposal id is P- and eight lowercase hex digits; got {self.value!r}")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Fingerprint:
    """Eight hex digits of the SHA-256 of what a proposal's evidence was read from"""

    value: str

    def __post_init__(self) -> None:
        if not _FINGERPRINT.fullmatch(self.value):
            raise ReleaseError(f"a fingerprint is eight lowercase hex digits; got {self.value!r}")

    def __str__(self) -> str:
        return self.value


class Kind(StrEnum):
    DUPLICATE = "duplicate"
    CLUSTER = "cluster"
    FOCUS = "focus"
    NO_GOAL = "no-goal"
    IDLE_GOAL = "idle-goal"
    HELD_STALE = "held-stale"  # spec 165: a self-found issue held and not updated for STALE_DAYS


# The order the record lists the kinds in, the most evidenced first: a cluster is a session's
# judgment with its case, a duplicate the command's count of shared phrases
KIND_RANK = {Kind.CLUSTER: 0, Kind.DUPLICATE: 1, Kind.FOCUS: 2, Kind.NO_GOAL: 3, Kind.IDLE_GOAL: 4, Kind.HELD_STALE: 5}
MAINTAINER_KINDS = frozenset({Kind.FOCUS, Kind.NO_GOAL, Kind.IDLE_GOAL})  # spec 108: the maintainer's moves


def _hex(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:8]


def proposal_id(kind: Kind, items: Iterable[ItemRef]) -> ProposalId:
    """The same kind over the same items keeps its id from run to run"""
    return ProposalId("P-" + _hex(kind.value, *sorted(str(r) for r in items)))


def fingerprint(*parts: str) -> Fingerprint:
    return Fingerprint(_hex(*parts))


type Evidence = Mapping[str, Any]  # JSON: strings, numbers, lists and objects of them


@dataclass(frozen=True, slots=True)
class Proposal:
    """One proposal: its id, kind, items (for a duplicate the one to close first, for a cluster
    its root first, for focus the head to focus first), evidence, fingerprint, and the score it
    ranks by within its kind (higher first)"""

    id: ProposalId
    kind: Kind
    items: tuple[ItemRef, ...]
    evidence: Evidence
    fingerprint: Fingerprint
    score: float = 0.0

    def rank(self) -> tuple[int, float, str]:
        return (KIND_RANK[self.kind], -self.score, self.id.value)

    def record(self, home: str, state: str) -> dict[str, Any]:
        return {
            "id": self.id.value,
            "kind": self.kind.value,
            "items": [r.shown(home) for r in self.items],
            "evidence": dict(self.evidence),
            "fingerprint": self.fingerprint.value,
            "state": state,
        }


def ranked(proposals: Iterable[Proposal]) -> list[Proposal]:
    return sorted(proposals, key=Proposal.rank)


# -- the full read (S-145-14) -------------------------------------------------------------------

PAGE = 100  # items per page: about 3 points for a page of issues, 2 for one of pull requests
LIMIT = 4000  # open items a run reads per repository, the most recently updated first
LABELS = 50
BLOCKERS = 20
CLOSERS = 10
# an issue's newest comments a page of issues brings, kept small so a page of PAGE issues stays
# light (#3110); the fetch pages a longer thread back, so no comment is left out (#3041)
COMMENTS = 10
AUTHOR = "author { login __typename }"
ISSUE_FIELDS = (
    f"number title body createdAt updatedAt lastEditedAt {AUTHOR} labels(first: {LABELS}) {{ nodes {{ name }} }}"
    " parent { number repository { nameWithOwner } }"
    f" blockedBy(first: {BLOCKERS}) {{ nodes {{ number state closedAt repository {{ nameWithOwner }} }} }}"
    # its newest comments, where its verdict and hold sentences are, with where older ones start:
    # the fetch pages a longer thread back (#3041), so a verdict or hold out of the window still counts
    f" comments(last: {COMMENTS}) {{ {triage.WINDOW_INFO} nodes {{ {triage.COMMENT} }} }}"
)
PULL_FIELDS = (
    f"number title body createdAt updatedAt headRefOid {AUTHOR} authorAssociation"
    f" labels(first: {LABELS}) {{ nodes {{ name }} }}"
    f" closingIssuesReferences(first: {CLOSERS}) {{ nodes {{ number repository {{ nameWithOwner }} }} }}"
)
FULL = (
    "query($owner: String!, $name: String!{cursor}) {{ repository(owner: $owner, name: $name) {{"
    " {connection}(states: OPEN, first: {page}{after}, orderBy: {{field: UPDATED_AT, direction: DESC}})"
    " {{ pageInfo {{ hasNextPage endCursor }} nodes {{ {fields} }} }} }} }}"
)


def full_query(connection: str, fields: str, after: str | None, page: int) -> str:
    cursor, at = ("", "") if after is None else (", $after: String!", ", after: $after")
    return FULL.format(cursor=cursor, connection=connection, page=page, after=at, fields=fields)


def refused(what: str, found: object) -> ReleaseError:
    return ReleaseError(f"the pool can't be read: {what}, got {json.dumps(found, default=str)[:200]}")


@dataclass(frozen=True, slots=True)
class Said:
    """A comment as read: its author's login (a Bot's with [bot]), association, body, and time"""

    login: str
    association: str
    body: str
    created: str

    def node(self) -> dict[str, Any]:
        """The comment as triage_state.py reads one from GraphQL"""
        return {
            "author": {"login": self.login},
            "authorAssociation": self.association,
            "body": self.body,
            "createdAt": self.created,
        }


@dataclass(frozen=True, slots=True)
class Item:
    """One open item as the full read gives it. A pull request has no parent, blockers or
    comments here, and has its head and the issues it closes"""

    ref: ItemRef
    kind: ItemKind  # S-153-2
    title: str
    body: str
    created: dt.datetime
    updated: dt.datetime
    edited: str | None  # lastEditedAt as GitHub wrote it, None when never edited
    labels: model.Labels
    parent: ItemRef | None = None
    blockers: tuple[ItemRef, ...] = ()  # the open items it is blocked by
    comments: tuple[Said, ...] = ()
    head: str | None = None  # a pull request's headRefOid
    closes: tuple[ItemRef, ...] = ()  # the issues a pull request closes
    author: str = "ghost"  # the body's author, a Bot's with [bot] (spec 165: who filed an issue)
    association: str = "NONE"  # a pull request's author's (D-16: whose spec holds an issue)

    def node(self) -> dict[str, Any]:
        """The item as triage_state.py reads one from GraphQL, its body's author unread"""
        return {"number": self.ref.number, "body": self.body, "comments": {"nodes": [c.node() for c in self.comments]}}

    def depends_node(self) -> dict[str, Any]:
        """The node item_depends reads: the body's author isn't read here, so it is no one's (D-62,
        failing closed): where the App is set the body is never shipmill's own and its `item
        depends=` pair holds nothing; without one, its agent marker decides, as the triage read's"""
        return {**self.node(), "author": None, "authorAssociation": "NONE"}


def author(node: object) -> str:
    if not isinstance(node, dict):
        return "ghost"
    login = node.get("login")
    if not isinstance(login, str) or not login:
        return "ghost"
    return login + "[bot]" if node.get("__typename") == "Bot" and not login.endswith("[bot]") else login


def _nodes(node: Mapping[str, Any], name: str) -> list[Any]:
    found = node.get(name)
    nodes = found.get("nodes") if isinstance(found, dict) else None
    if not isinstance(nodes, list):
        raise refused(f"{name} must hold a list of nodes", node)
    return nodes


def _ref(node: object) -> ItemRef:
    if not isinstance(node, dict) or not item_list.whole(node.get("number")):
        raise refused("a linked item needs its number", node)
    repo = node.get("repository")
    owned = repo.get("nameWithOwner") if isinstance(repo, dict) else None
    if not isinstance(owned, str):
        raise refused("a linked item needs its repository", node)
    return ref_of(owned, node["number"])


def _text(node: Mapping[str, Any], key: str) -> str:
    value = node.get(key)
    if value is None and key == "body":
        return ""
    if not isinstance(value, str):
        raise refused(f"an item's {key} must be text", node)
    return value


def item_of(node: object, repo: str, kind: ItemKind) -> Item:
    """One node of a full page; any other shape is refused"""
    if not isinstance(node, dict) or not item_list.whole(node.get("number")):
        raise refused("an item needs its number", node)
    edited = node.get("lastEditedAt")
    if edited is not None and not isinstance(edited, str):
        raise refused("lastEditedAt must be a timestamp or null", node)
    common = (
        ref_of(repo, node["number"]),
        kind,
        _text(node, "title"),
        _text(node, "body"),
        item_list.moment(node.get("createdAt"), "createdAt"),
        item_list.moment(node.get("updatedAt"), "updatedAt"),
        edited,
        item_list.names(node),
    )
    if kind is ItemKind.PULL:
        head = node.get("headRefOid")
        if not isinstance(head, str):
            raise refused("a pull request needs its headRefOid", node)
        closes = tuple(_ref(n) for n in _nodes(node, "closingIssuesReferences"))
        return Item(
            *common,
            head=head,
            closes=closes,
            author=author(node.get("author")),
            association=str(node.get("authorAssociation") or "NONE"),
        )
    parent = node.get("parent")
    blockers = tuple(_ref(n) for n in _nodes(node, "blockedBy") if isinstance(n, dict) and n.get("state") == "OPEN")
    said = []
    for c in _nodes(node, "comments"):
        if not isinstance(c, dict) or not isinstance(c.get("createdAt"), str):
            raise refused("a comment needs its createdAt", c)
        said.append(
            Said(
                author(c.get("author")),
                str(c.get("authorAssociation") or "NONE"),
                str(c.get("body") or ""),
                c["createdAt"],
            )
        )
    return Item(
        *common,
        parent=None if parent is None else _ref(parent),
        blockers=blockers,
        comments=tuple(said),
        author=author(node.get("author")),
    )


def _page(answer: Mapping[str, Any], connection: str) -> tuple[list[object], str | None]:
    nodes, info = item_list.page_of(item_list.repository(answer), connection)
    return nodes, info["endCursor"] if info["hasNextPage"] else None


def read_full(repo: str, graphql: GraphQL, limit: int = LIMIT) -> tuple[list[Item], bool]:
    """S-145-14: a repository's open issues and open pull requests, the most recently updated of
    both kinds first, in pages of PAGE, at most limit items in all; and whether more were left,
    which only a page that has a next one, or a read item past the cap, says"""
    owner, _, name = repo.partition("/")
    kinds = (_Stream("issues", ISSUE_FIELDS, ItemKind.ISSUE), _Stream("pullRequests", PULL_FIELDS, ItemKind.PULL))
    found: list[Item] = []
    while len(found) < limit:
        for kind in kinds:
            if not kind.waiting and kind.more:
                kind.fetch(repo, owner, name, graphql, min(PAGE, limit - len(found)))
        heads = [k for k in kinds if k.waiting]
        if not heads:
            return found, False
        newest = max(heads, key=lambda k: (k.waiting[0].updated, k.kind is ItemKind.ISSUE))  # an issue first on a tie
        found.append(newest.waiting.pop(0))
    return found, any(k.waiting or k.more for k in kinds)


@dataclass(slots=True)
class _Stream:
    """One kind of open item as the full read pages through it, the most recently updated first:
    the items read and not yet taken, and the cursor of the next page; more until a page has none"""

    connection: str
    fields: str
    kind: ItemKind  # S-153-2
    waiting: list[Item] = field(default_factory=list)
    after: str | None = None
    more: bool = True

    def fetch(self, repo: str, owner: str, name: str, graphql: GraphQL, page: int) -> None:
        variables = {"owner": owner, "name": name} | ({} if self.after is None else {"after": self.after})
        answer = graphql(full_query(self.connection, self.fields, self.after, page), variables)
        nodes, self.after = _page(answer, self.connection)
        self.more = self.after is not None
        if self.kind is ItemKind.ISSUE:
            for n in nodes:
                if isinstance(n, dict):
                    triage.complete_thread(n, (owner, name), graphql)  # #3041: its older comments
        self.waiting += (item_of(n, repo, self.kind) for n in nodes)


@dataclass(frozen=True, slots=True)
class Pool:
    """The open items read, by reference; home is the repository the review runs in"""

    home: str
    items: Mapping[ItemRef, Item]
    partial: bool = False

    def issues(self) -> list[Item]:
        return [i for _, i in sorted(self.items.items()) if i.kind is ItemKind.ISSUE]

    def pulls(self) -> list[Item]:
        return [i for _, i in sorted(self.items.items()) if i.kind is ItemKind.PULL]

    def open_issue(self, ref: ItemRef) -> bool:
        found = self.items.get(ref)
        return found is not None and found.kind is ItemKind.ISSUE


# -- joins: two items already tied in any form (S-145-3) ----------------------------------------


def _same(repo: str, match: re.Match[str]) -> ItemRef:
    owner, name = match["owner"], match["name"]
    return ref_of(repo if owner is None else f"{owner}/{name}", int(match["num"]))


def joins(pool: Pool, bot_login: str | None) -> dict[ItemRef, set[ItemRef]]:
    """Each open issue's joins to other open items, both ways: a parent and its sub-issue, a
    blocked-by relation, what it depends on beyond its relations (triage_state.py's item_depends,
    S-160-23: shipmill's own body's `item depends=` pair, the App's waits-on comments; a `Depends
    on` line none), and a trusted hold of one naming the other (trusted_holds, D-16)"""
    ts = triage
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
        for owner_, name_, number in ts.item_depends(item.depends_node(), (owner, name), bot_login):
            tie(ref, ref_of(f"{owner_}/{name_}", number))
        for owner_, name_, number in item_rules.trusted_holds(item.node(), (owner, name), bot_login):
            tie(ref, ref_of(f"{owner_}/{name_}", number))
    return found


def open_pulls(pool: Pool) -> dict[ItemRef, list[ItemRef]]:
    """Each open issue's open pull requests, by GitHub's closing references"""
    found: dict[ItemRef, list[ItemRef]] = {}
    for pull in pool.pulls():
        for closed in pull.closes:
            found.setdefault(closed, []).append(pull.ref)
    return found


# -- duplicates (S-145-3) -----------------------------------------------------------------------

SHINGLE = 8  # words per phrase
SHARED = 20  # phrases two issues share, and no third open item holds, to be a duplicate
_WORD = re.compile(r"[a-z0-9_'-]+")
_OWN_REF = re.compile(r"(?<![\w/])#(?P<num>\d+)\b")


def prose(body: str) -> list[str]:
    """A body's lines outside ``` or ~~~ fences: a `Depends on` line among them, which links nothing
    (S-160-23)"""
    kept: list[str] = []
    fenced = False
    for line in body.replace("\r\n", "\n").split("\n"):
        if item_list.FENCE.match(line):
            fenced = not fenced
            continue
        if not fenced:
            kept.append(line)
    return kept


def phrases(body: str) -> list[str]:
    """Every eight-word phrase of a body's prose, its words lowercased, in order"""
    words = _WORD.findall("\n".join(prose(body)).lower())
    return [" ".join(words[i : i + SHINGLE]) for i in range(len(words) - SHINGLE + 1)]


def _names(body: str, ref: ItemRef, home: str) -> str | None:
    """The first line of body naming ref (`#N` in its own repo, or `owner/name#N`), stripped"""
    for line in body.replace("\r\n", "\n").split("\n"):
        for m in item_list.REFERENCE.finditer(line):
            named = ref_of(home if m["owner"] is None else f"{m['owner']}/{m['name']}", int(m["num"]))
            if named == ref:
                return line.strip()
    return None


ACCEPTED = frozenset({PLANNED, GOAL_PLAN})  # S-145-19: the maintainer's accepted work is never a copy


def duplicates(pool: Pool, joined: Mapping[ItemRef, set[ItemRef]]) -> list[Proposal]:
    """S-145-3: two open issues sharing at least SHARED phrases no third open item holds, joined
    in no form; each issue in at most one, the pair with the most; the newer closed, unless only
    the newer has an open pull request; never a pair holding an accepted opportunity or a goal
    plan (S-145-19). Ranked by shared phrases, most first"""
    held: dict[ItemRef, list[str]] = {i.ref: phrases(i.body) for i in pool.items.values()}
    frequency: dict[str, int] = {}
    for found in held.values():
        for phrase in set(found):
            frequency[phrase] = frequency.get(phrase, 0) + 1
    rare: dict[ItemRef, set[str]] = {
        i.ref: {p for p in held[i.ref] if frequency[p] == 2} for i in pool.issues()
    }  # a phrase two items hold: a third holds none
    owners: dict[str, list[ItemRef]] = {}
    for ref, kept in rare.items():
        for phrase in kept:
            owners.setdefault(phrase, []).append(ref)
    counts: dict[tuple[ItemRef, ItemRef], int] = {}
    for pair in owners.values():
        if len(pair) == 2:
            a, b = sorted(pair)
            counts[(a, b)] = counts.get((a, b), 0) + 1
    pulls = open_pulls(pool)
    taken: set[ItemRef] = set()
    found_: list[Proposal] = []
    for (a, b), shared in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        if shared < SHARED or b in joined.get(a, set()) or a in taken or b in taken:
            continue
        if any(name in pool.items[r].labels for name in ACCEPTED for r in (a, b)):
            continue  # S-145-19: an accepted opportunity or a goal plan, and what it groups
        taken |= {a, b}
        older, newer = sorted((pool.items[a], pool.items[b]), key=lambda i: (i.created, i.ref))
        close, keep = newer, older
        if pulls.get(newer.ref) and not pulls.get(older.ref):
            close, keep = older, newer
        phrase = next(p for p in held[close.ref] if p in rare[keep.ref] and p in rare[close.ref])
        cites = _names(close.body, keep.ref, close.ref.repo) or _names(keep.body, close.ref, keep.ref.repo)
        home = pool.home
        evidence = {
            "close": close.ref.shown(home),
            "keep": keep.ref.shown(home),
            "shared": shared,
            "phrase": phrase,
            "cites": cites,
        }
        items = (close.ref, keep.ref)
        print_ = fingerprint(str(close.ref), close.edited or "", str(keep.ref), keep.edited or "")
        found_.append(Proposal(proposal_id(Kind.DUPLICATE, items), Kind.DUPLICATE, items, evidence, print_, shared))
    return found_


# -- the seeds a session reads for clusters ------------------------------------------------------

NEAR = 0.25  # the code-span cosine a near seed reaches
_SPAN = re.compile(r"`([^`\n]{3,80})`")
_PIN = re.compile(r"^uvx shipmill==\S+ ")
_PLACEHOLDER = re.compile(r"<[^>]*>")
_NUMBERISH = re.compile(r"[\d.]+|#\d+")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def spans(body: str) -> frozenset[str]:
    """A body's code spans outside fences, normalized: lowercased, the
    CLI's pin and name dropped, blanks collapsed, each `<placeholder>` alike; no bare number"""
    found = set()
    for raw in _SPAN.findall("\n".join(prose(body))):
        span = _PIN.sub("", raw.strip().lower()).removeprefix("shipmill ")
        span = _PLACEHOLDER.sub("<>", re.sub(r"\s+", " ", span))
        if not _NUMBERISH.fullmatch(span):
            found.add(span)
    return frozenset(found)


@dataclass(frozen=True, slots=True)
class Spans:
    """Each open issue's code spans, and how many open issues hold each"""

    of: Mapping[ItemRef, frozenset[str]]
    frequency: Mapping[str, int]

    @classmethod
    def read(cls, pool: Pool) -> Spans:
        of = {i.ref: spans(i.body) for i in pool.items.values()}
        frequency: dict[str, int] = {}
        for item in pool.issues():
            for span in of[item.ref]:
                frequency[span] = frequency.get(span, 0) + 1
        return cls(of, frequency)

    def weight(self, span: str, total: int) -> float:
        return math.log(total / self.frequency.get(span, 1)) if total else 0.0

    def rarest(self, ref: ItemRef, count: int) -> list[str]:
        return sorted(self.of[ref], key=lambda s: (self.frequency.get(s, 0), s))[:count]


def references(pool: Pool, joined: Mapping[ItemRef, set[ItemRef]]) -> list[dict[str, str]]:
    """Each open issue whose body names another open issue outside a fence, with no join between
    the two, with the sentence that names it, once per pair"""
    found: list[dict[str, str]] = []
    for item in pool.issues():
        seen: set[ItemRef] = set()
        for line in prose(item.body):
            for sentence in _SENTENCE.split(line):
                for m in item_list.REFERENCE.finditer(sentence):
                    named = _same(item.ref.repo, m)
                    if named in seen or named == item.ref or not pool.open_issue(named):
                        continue
                    if named in joined.get(item.ref, set()):
                        continue
                    seen.add(named)
                    found.append(
                        {
                            "item": item.ref.shown(pool.home),
                            "names": named.shown(pool.home),
                            "sentence": sentence.strip(),
                        }
                    )
    return found


def near(pool: Pool, joined: Mapping[ItemRef, set[ItemRef]], held: Spans) -> list[dict[str, Any]]:
    """Two open issues with no join whose code spans give a cosine of at least NEAR, each span
    weighted by its inverse frequency over the open issues, with the spans they share, rarest
    first; the closest pairs first"""
    issues = [i.ref for i in pool.issues()]
    total = len(issues)
    norms = {r: math.sqrt(sum(held.weight(s, total) ** 2 for s in held.of[r])) for r in issues}
    holders: dict[str, list[ItemRef]] = {}
    for r in issues:
        for span in held.of[r]:
            holders.setdefault(span, []).append(r)
    pairs = {pair for refs in holders.values() for pair in itertools.combinations(sorted(refs), 2)}
    found: list[tuple[float, ItemRef, ItemRef, list[str]]] = []
    for a, b in sorted(pairs):
        shared = held.of[a] & held.of[b]
        if not norms[a] or not norms[b] or b in joined.get(a, set()):
            continue
        cosine = sum(held.weight(s, total) ** 2 for s in shared) / (norms[a] * norms[b])
        if cosine >= NEAR:
            found.append((cosine, a, b, sorted(shared, key=lambda s: (held.frequency.get(s, 0), s))))
    found.sort(key=lambda f: (-f[0], f[1], f[2]))
    return [
        {"items": [a.shown(pool.home), b.shown(pool.home)], "cosine": round(c, 2), "spans": shared}
        for c, a, b, shared in found
    ]


# -- what each item serves -----------------------------------------------------------------------

QUALITY_BAR = "quality bar"
_GOAL = re.compile(r"G-[1-9][0-9]*")
_QUALITY = re.compile(r"\bQ-[1-9][0-9]*\b")


@dataclass(frozen=True, slots=True)
class Direction:
    """The direction's goals on the default branch: those of kind goal neither met nor dropped,
    the standing measures (which never end), and the digest of docs/product.md's text"""

    open: frozenset[str]
    standing: frozenset[str]
    digest: str


@dataclass(frozen=True, slots=True)
class Serves:
    """What an item says it serves: the goals, and whether the quality bar"""

    goals: tuple[str, ...]
    quality: bool = False


type PlanServes = Callable[[str], str | None]  # a pull request body's plan's one `Serves:` line


def verdict_serves(item: Item, bot_login: str | None) -> Serves:
    """An issue's newest trusted triage verdict's goals, its verdict marker's `serves` (spec 160)"""
    body = item_rules.trusted_verdict([c.node() for c in item.comments], bot_login)
    found = None if body is None else verdicts.read(body, verdicts.REPO)
    return Serves(() if found is None else tuple(goal.goal for goal in found.serves))


def plan_serves(item: Item, line: PlanServes) -> Serves | None:
    """A pull request's plan's `Serves:` line, None without one (pr_gate.py's plan_serves)"""
    serves = line(item.body)
    if serves is None:
        return None
    quality = QUALITY_BAR in serves.lower() or _QUALITY.search(serves) is not None
    return Serves(tuple(_GOAL.findall(serves)), quality)


def served(pool: Pool, bot_login: str | None, line: PlanServes) -> dict[ItemRef, Serves | None]:
    return {
        i.ref: plan_serves(i, line) if i.kind is ItemKind.PULL else verdict_serves(i, bot_login)
        for i in pool.items.values()
    }


def against_direction(
    pool: Pool, serves: Mapping[ItemRef, Serves | None], direction: Direction | None
) -> list[Proposal]:
    """S-145-7: an idle-goal for each open goal no open verdict or plan serves, and a no-goal for
    each open pull request whose plan serves only goals the direction doesn't list as open; a
    plan serving the quality bar is never one"""
    if direction is None:
        return []
    found: list[Proposal] = []
    listed = direction.open | direction.standing
    for pull in pool.pulls():
        said = serves.get(pull.ref)
        if said is None or said.quality or not said.goals or set(said.goals) & listed:
            continue
        evidence: dict[str, Any] = {
            "pull": pull.ref.shown(pool.home),
            "serves": list(said.goals),
            "open_goals": sorted(listed),
        }
        print_ = fingerprint(str(pull.ref), pull.head or "", *sorted(listed))
        found.append(Proposal(proposal_id(Kind.NO_GOAL, (pull.ref,)), Kind.NO_GOAL, (pull.ref,), evidence, print_))
    naming: dict[str, list[ItemRef]] = {}
    for ref, said in serves.items():
        for goal in () if said is None else said.goals:
            naming.setdefault(goal, []).append(ref)
    for goal in sorted(direction.open):
        if naming.get(goal):
            continue
        idle: dict[str, Any] = {"goal": goal, "naming": 0}
        pid = ProposalId("P-" + _hex(Kind.IDLE_GOAL.value, goal))  # it names no item: its id is the goal's
        found.append(Proposal(pid, Kind.IDLE_GOAL, (), idle, fingerprint(goal)))
    return found


# -- focus (S-145-6) ----------------------------------------------------------------------------

FOCUS_AT = 3  # open items a head holds before focus is proposed on it


def heads(pool: Pool) -> list[Item]:
    return [i for i in pool.issues() if PROJECT in i.labels]


def project_head(pool: Pool, ref: ItemRef) -> ItemRef | None:
    """The project head an item belongs to: itself, or the nearest ancestor labelled project; a
    pull request's is that of the first issue it closes"""
    item = pool.items.get(ref)
    if item is not None and item.kind is ItemKind.PULL:
        return next((h for h in (project_head(pool, c) for c in item.closes) if h is not None), None)
    seen: set[ItemRef] = set()
    while item is not None and item.ref not in seen:
        if PROJECT in item.labels:
            return item.ref
        seen.add(item.ref)
        item = None if item.parent is None else pool.items.get(item.parent)
    return None


def holds(pool: Pool) -> dict[ItemRef, int]:
    """For each head, the open items outside its project that its own open sub-issues hold by a
    blocked-by relation"""
    found: dict[ItemRef, int] = {}
    for head in heads(pool):
        subs = {i.ref for i in pool.issues() if i.parent == head.ref}
        held = {
            i.ref
            for i in pool.issues()
            if subs & set(i.blockers) and i.ref != head.ref and project_head(pool, i.ref) != head.ref
        }
        found[head.ref] = len(held)
    return found


def focus(pool: Pool, slots: int | None) -> list[Proposal]:
    """S-145-6: focus on the head that holds the most when no head is in focus and it holds at
    least FOCUS_AT, or it holds at least FOCUS_AT and twice what the head in focus holds; naming
    the head losing focus and the slot it takes: a free one of `[agents] projects`, or the active
    head holding the fewest, to be held"""
    held = holds(pool)
    if not held:
        return []
    focused = [r for r in held if FOCUS in pool.items[r].labels]
    candidates = sorted((r for r in held if r not in focused), key=lambda r: (-held[r], r))
    if not candidates:
        return []
    best = candidates[0]
    current = max(focused, key=lambda r: (held[r], -r.number)) if focused else None
    if held[best] < FOCUS_AT or (current is not None and held[best] < 2 * held[current]):
        return []
    active = [r for r in held if HELD not in pool.items[r].labels]
    slot: dict[str, Any]
    if best in active:
        slot = {"active": True}
    elif slots is None or len(active) < slots:
        slot = {"free": True}
    else:
        others = [r for r in active if r != best]
        if not others:  # no free slot and no active head to hold for one: nothing to focus on
            return []
        fewest = min(others, key=lambda r: (held[r], r))
        slot = {"hold": fewest.shown(pool.home)}
    home = pool.home
    evidence = {
        "focus": best.shown(home),
        "unfocus": None if current is None else current.shown(home),
        "slot": slot,
        "holds": {r.shown(home): held[r] for r in sorted(held)},
        "slots": slots,
    }
    items = (best,) if current is None else (best, current)
    print_ = fingerprint(str(best), "" if current is None else str(current), *(f"{r}={held[r]}" for r in sorted(held)))
    return [Proposal(proposal_id(Kind.FOCUS, items), Kind.FOCUS, items, evidence, print_, held[best])]


# -- clusters: a session's judgment, recorded with `pool propose cluster` -----------------------


def cluster(pool: Pool, root: ItemRef, members: Sequence[ItemRef], case: str) -> Proposal:
    """A root-cause cluster with its evidence: the root, the members, each member's open pull
    requests, and the session's case; its fingerprint over each one's lastEditedAt"""
    pulls = open_pulls(pool)
    home = pool.home
    ordered = sorted(members)
    evidence = {
        "root": root.shown(home),
        "members": [m.shown(home) for m in ordered],
        "pulls": {m.shown(home): [p.shown(home) for p in pulls.get(m, [])] for m in ordered},
        "case": case,
    }
    items = (root, *ordered)
    edits = (f"{r}={pool.items[r].edited or ''}" if r in pool.items else str(r) for r in items)
    return Proposal(proposal_id(Kind.CLUSTER, items), Kind.CLUSTER, items, evidence, fingerprint(*edits), len(ordered))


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


# -- the digest a session reads -----------------------------------------------------------------

DIGEST_SPANS = 5


def digest(
    pool: Pool, joined: Mapping[ItemRef, set[ItemRef]], serves: Mapping[ItemRef, Serves | None], held: Spans
) -> list[dict[str, Any]]:
    """`items`: every open item's number, kind, title, goals served, labels, project head,
    joins, open pull requests, and its five rarest code spans"""
    pulls = open_pulls(pool)
    home = pool.home
    found = []
    for ref, item in sorted(pool.items.items()):
        said = serves.get(ref)
        head = project_head(pool, ref)
        found.append(
            {
                "number": ref.shown(home),
                "kind": item.kind.value,
                "title": item.title,
                "serves": [] if said is None else [*said.goals, *([QUALITY_BAR] if said.quality else [])],
                "labels": sorted(item.labels.names),
                "project": None if head is None else head.shown(home),
                "joins": [j.shown(home) for j in sorted(joined.get(ref, set()))],
                "pulls": [p.shown(home) for p in pulls.get(ref, [])],
                "spans": held.rarest(ref, DIGEST_SPANS),
            }
        )
    return found


@dataclass(frozen=True, slots=True)
class Findings:
    """What one read of the pool proposes and seeds"""

    proposals: list[Proposal]
    references: list[dict[str, str]]
    near: list[dict[str, Any]]
    items: list[dict[str, Any]]
    joined: Mapping[ItemRef, set[ItemRef]] = field(default_factory=dict)


def find(
    pool: Pool, bot_login: str | None, direction: Direction | None, slots: int | None, line: PlanServes
) -> Findings:
    """Every proposal the command finds on its own, ranked, and the seeds and digest"""
    joined = joins(pool, bot_login)
    held = Spans.read(pool)
    serves = served(pool, bot_login, line)
    proposals = ranked([*duplicates(pool, joined), *focus(pool, slots), *against_direction(pool, serves, direction)])
    return Findings(
        proposals, references(pool, joined), near(pool, joined, held), digest(pool, joined, serves, held), joined
    )


# -- the record on the forge (S-145-11, S-145-12) ------------------------------------------------

TITLE = "Pool review"
OPEN_CAP = 30  # open proposals the body lists
NEW_CAP = 10  # new proposals one run adds (G-22)
RECORD_COMMENTS = 100  # a page of the record's comments, read newest first back to its first (S-145-12)
_HIDDEN = re.compile(r"<!-- pool:(\{.*\}) -->\s*$")
_EVENT = re.compile(
    r"^- (proposed|taken|declined \(undone\)|declined|lapsed) (P-[0-9a-f]{8}) \(fingerprint ([0-9a-f]{8})\)(.*)$"
)
_DECLINE = re.compile(r"^decline (P-[0-9a-f]{8})\b")
_UNTIL = re.compile(r"^the evidence of (P-[0-9a-f]{8}) changes from ([0-9a-f]{8})$")
_REF = re.compile(r"(?P<repo>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#(?P<number>[1-9][0-9]*)")
BY_APP = " by the App"
BY_HAND = " by hand"


class Event(StrEnum):
    """What became of a proposal in a run, as its run comment lists it"""

    PROPOSED = "proposed"
    TAKEN = "taken"
    DECLINED = "declined"
    UNDONE = "declined (undone)"
    LAPSED = "lapsed"


def parse_ref(text: str) -> ItemRef:
    found = _REF.fullmatch(text)
    if found is None:
        raise ReleaseError(f"the pool review's record names {text!r}, which is no owner/name#N")
    return ref_of(found["repo"], int(found["number"]))


def _hidden(data: Mapping[str, Any]) -> str:
    """Data a later run reads back, in an HTML comment no `-->` inside it can end"""
    text = json.dumps(data, sort_keys=True, separators=(",", ":")).replace(">", "\\u003e")
    return f"<!-- pool:{text} -->"


def _read_hidden(line: str) -> dict[str, Any] | None:
    found = _HIDDEN.search(line)
    if found is None:
        return None
    try:
        data = json.loads(found.group(1))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def summary(p: Proposal) -> str:
    """A proposal in words, on one line"""
    e = p.evidence
    match p.kind:
        case Kind.DUPLICATE:
            shared = f'{e["shared"]} shared phrases, such as "{e["phrase"]}"'
            return f"close {e['close']} as a duplicate of {e['keep']}: {shared}"
        case Kind.CLUSTER:
            return f"{', '.join(e['members'])} wait on {e['root']} as their root cause: {quoted(e['case'])}"
        case Kind.FOCUS:
            slot = e["slot"]
            took = (
                "a free slot"
                if slot.get("free")
                else "its slot"
                if slot.get("active")
                else f"{slot.get('hold')}'s slot"
            )
            instead = f" in place of {e['unfocus']}" if e["unfocus"] else ""
            return f"focus {e['focus']}{instead}, in {took}: it holds {e['holds'][e['focus']]} open items outside it"
        case Kind.NO_GOAL:
            return f"{e['pull']} serves {', '.join(e['serves'])}, none of them an open goal"
        case Kind.IDLE_GOAL:
            return f"{e['goal']}: no open verdict or plan serves it"
        case Kind.HELD_STALE:
            return f"close {e['issue']} as not planned: self-found, held, and not updated for {e['days']} days"


def serialized(p: Proposal) -> dict[str, Any]:
    return {
        "id": p.id.value,
        "kind": p.kind.value,
        "items": [str(r) for r in p.items],
        "evidence": dict(p.evidence),
        "fingerprint": p.fingerprint.value,
        "score": p.score,
    }


def deserialized(data: Mapping[str, Any]) -> Proposal:
    try:
        return Proposal(
            ProposalId(str(data["id"])),
            Kind(str(data["kind"])),
            tuple(parse_ref(str(r)) for r in data["items"]),
            dict(data["evidence"]),
            Fingerprint(str(data["fingerprint"])),
            float(data["score"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ReleaseError(f"the pool review's record holds a proposal it can't read: {exc}") from None


def body(record: int | None, proposals: Sequence[Proposal]) -> str:
    """The record's body: the marker, how to take or decline, and the open proposals ranked"""
    number = "<this issue>" if record is None else str(record)
    cli = cli_command()
    lines = [
        pool_marks.record_pair(),
        f"The pool review's open proposals, ranked (spec 145). `{cli} pool take <P-id>` takes one the App may "
        f'take; decline one with `{cli} decision note {number} --by <login> --text "decline P-<id>: <why>" '
        '--until "the evidence of P-<id> changes from <fingerprint>"`.',
        "",
    ]
    lines += [
        f"- **{p.id}** {p.kind}: {summary(p)}; fingerprint {p.fingerprint} {_hidden(serialized(p))}" for p in proposals
    ]
    if not proposals:
        lines.append("No open proposals.")
    return "\n".join(lines) + "\n"


def event_line(event: Event, p: Proposal, suffix: str = "") -> str:
    data = {"kind": p.kind.value, "items": [str(r) for r in p.items]}
    return f"- {event} {p.id} (fingerprint {p.fingerprint}){suffix}: {summary(p)} {_hidden(data)}"


def run_comment(
    at: dt.datetime,
    open_digest: str,
    direction: str | None,
    count: int,
    lines: Sequence[str],
    found: Sequence[Held] | None = None,
) -> str:
    """A run comment: its pairs, the run's minute and the digests it ran on (direction None for a
    repo with no direction), with the self-found hold the held issues it listed (spec 165), then
    what became of the proposals"""
    head = [
        pool_marks.run_pairs(pool_marks.Run(pool_marks.minute(at), open_digest, direction)),
        f"Pool review run: {count} open proposals.",
        *([] if found is None else [held_line(found)]),
        "",
    ]
    return "\n".join([*head, *(lines or ["Nothing proposed, taken, declined, or lapsed."])]) + "\n"


@dataclass(frozen=True, slots=True)
class Run:
    """One run comment: its id (REST's, to edit it), when it was posted, the run's time, its
    body, and the open set and direction digests it ran on (`pool_marks.Run`): no open digest
    for a comment with no `pool-state` pair, no direction digest for a repo with no direction"""

    id: str
    created: dt.datetime
    time: dt.datetime
    body: str
    open_digest: str | None
    direction: str | None
    # spec 165: the held issues its run listed, by number, with each one's creation and last
    # update; None for a comment with no `Held:` line
    held: Mapping[int, tuple[dt.datetime, dt.datetime]] | None = None


@dataclass(frozen=True, slots=True)
class Happened:
    """One event line of a run comment"""

    event: Event
    id: ProposalId
    fingerprint: Fingerprint
    kind: Kind | None
    items: tuple[ItemRef, ...]
    by_app: bool


@dataclass(frozen=True, slots=True)
class Record:
    """The record issue as read: its number (None before the first run that writes), the login
    the App writes as, the open proposals its body lists (none unless the App wrote it last,
    D-16), its runs and their events oldest first, the decline notes by proposal id with the
    fingerprint their `Until:` names (None: declined until the maintainer says otherwise), and
    its comments' times"""

    number: int | None
    bot: str
    proposals: tuple[Proposal, ...] = ()
    runs: tuple[Run, ...] = ()
    events: tuple[Happened, ...] = ()
    declines: Mapping[ProposalId, Fingerprint | None] = field(default_factory=dict)
    comments: tuple[dt.datetime, ...] = ()

    def latest(self) -> dict[ProposalId, Happened]:
        found: dict[ProposalId, Happened] = {}
        for happened in self.events:
            found[happened.id] = happened
        return found

    def declined(self, p: Proposal, undone: Mapping[ProposalId, Fingerprint] | None = None) -> bool:
        """S-145-12: a decline note holds it while its fingerprint is the one the `Until:` names,
        or for good without one; an undone write while its fingerprint is the one recorded"""
        if p.id in self.declines:
            until = self.declines[p.id]
            if until is None or until == p.fingerprint:
                return True
        if undone is not None and undone.get(p.id) == p.fingerprint:
            return True
        last = self.latest().get(p.id)
        return last is not None and last.event is Event.UNDONE and last.fingerprint == p.fingerprint

    def opened(self, p: ProposalId) -> Proposal | None:
        return next((x for x in self.proposals if x.id == p), None)


_COMMENTS = (
    "pageInfo { hasPreviousPage startCursor }"
    f" nodes {{ databaseId {AUTHOR} editor {{ login __typename }} authorAssociation body createdAt }}"
)
RECORD_QUERY = (
    "query($owner: String!, $name: String!) { viewer { login } repository(owner: $owner, name: $name) {"
    f' issues(states: OPEN, labels: ["{POOL_REVIEW}"], first: 10,'
    " orderBy: {field: CREATED_AT, direction: ASC}) { nodes { number author { login __typename }"
    " editor { login __typename } body"
    f" comments(last: {RECORD_COMMENTS}) {{ {_COMMENTS} }}"
    " } } } }"
)


def older_comments_query(number: int) -> str:
    """The page of the record's comments before a cursor; the number inline, as `gh api graphql
    -f` sends every variable as a string"""
    return (
        "query($owner: String!, $name: String!, $before: String!) { repository(owner: $owner, name: $name) {"
        f" issue(number: {number}) {{ comments(last: {RECORD_COMMENTS}, before: $before) {{ {_COMMENTS} }} }} }} }}"
    )


def _comments(repo: str, graphql: GraphQL, node: Mapping[str, Any]) -> list[Any]:
    """Every comment of the record issue, oldest first: the newest page came with the record,
    the older ones are read page by page, so no decline note or undone line is forgotten"""
    owner, _, name = repo.partition("/")
    connection = node.get("comments")
    found: list[Any] = []
    while True:
        if not isinstance(connection, dict) or not isinstance(connection.get("pageInfo"), dict):
            raise refused("the record's comments need their nodes and pageInfo", connection)
        found = [*_nodes({"comments": connection}, "comments"), *found]
        info = connection["pageInfo"]
        if not info.get("hasPreviousPage"):
            return found
        cursor = info.get("startCursor")
        if not isinstance(cursor, str) or not cursor:
            raise refused("a record comments page with an older one needs its startCursor", info)
        answer = graphql(older_comments_query(node["number"]), {"owner": owner, "name": name, "before": cursor})
        issue = item_list.repository(answer).get("issue")
        connection = issue.get("comments") if isinstance(issue, dict) else None


def _events(text: str) -> list[Happened]:
    found = []
    for line in text.splitlines():
        m = _EVENT.match(line.strip())
        if m is None:
            continue
        data = _read_hidden(line) or {}
        kind = data.get("kind")
        items = data.get("items") if isinstance(data.get("items"), list) else []
        found.append(
            Happened(
                Event(m.group(1)),
                ProposalId(m.group(2)),
                Fingerprint(m.group(3)),
                Kind(kind) if kind in set(Kind) else None,
                tuple(parse_ref(str(r)) for r in items or []),
                m.group(4).startswith(BY_APP),
            )
        )
    return found


def read_record(repo: str, graphql: GraphQL) -> Record:
    """The record issue and the login the App writes as, in one query: the oldest open issue
    labelled shipmill-pool-review whose body opens with the `pool-review` pair and whose author is
    the App. A record in a legacy spelling is unread (D-199), so the first run after it opens a
    second record beside it, once (spec 160, D3)"""
    owner, _, name = repo.partition("/")
    answer = graphql(RECORD_QUERY, {"owner": owner, "name": name})
    data = answer.get("data")
    viewer = data.get("viewer") if isinstance(data, dict) else None
    bot = viewer.get("login") if isinstance(viewer, dict) else None
    if not isinstance(bot, str) or not bot:
        raise refused("the answer names no viewer, so whose record is whose can't be read", answer)
    ts = triage
    for node in _nodes(item_list.repository(answer), "issues"):
        if not isinstance(node, dict) or not item_list.whole(node.get("number")):
            raise refused("a record issue needs its number", node)
        text = str(node.get("body") or "")
        if not pool_marks.is_record(text) or not ts.same_login(author(node.get("author")), bot):
            continue
        editor = node.get("editor")
        trusted = editor is None or ts.same_login(author(editor), bot)
        proposals = tuple(deserialized(d) for d in map(_read_hidden, text.splitlines()) if d) if trusted else ()
        runs: list[Run] = []
        events: list[Happened] = []
        times: list[dt.datetime] = []
        comments = _comments(repo, graphql, node)
        for c in comments:
            if not isinstance(c, dict):
                raise refused("a record comment must be an object", c)
            created = item_list.moment(c.get("createdAt"), "a record comment's createdAt")
            times.append(created)
            said = str(c.get("body") or "")
            run = pool_marks.run(said)
            if run is None or not ts.same_login(author(c.get("author")), bot):
                continue
            edited = c.get("editor")
            if edited is not None and not ts.same_login(author(edited), bot):
                continue  # D-16: a run comment someone else edited last is no run of the App's
            ident = c.get("databaseId")
            if not item_list.whole(ident):
                raise refused("a run comment needs its databaseId", c)
            runs.append(Run(str(ident), created, run.at, said, run.open, run.direction, held_of(said)))
            events += _events(said)
        declines: dict[ProposalId, Fingerprint | None] = {}
        nodes = [
            Said(
                author(c.get("author")),
                str(c.get("authorAssociation") or "NONE"),
                str(c.get("body") or ""),
                str(c.get("createdAt")),
            ).node()
            for c in comments
        ]
        for note in ts.decision_notes({"comments": {"nodes": nodes}}, bot):
            choice = _DECLINE.match(note["choice"])
            if choice is None:
                continue
            until = _UNTIL.fullmatch(note["until"] or "")
            same = until is not None and until.group(1) == choice.group(1)
            declines[ProposalId(choice.group(1))] = Fingerprint(until.group(2)) if same and until else None
        return Record(node["number"], bot, proposals, tuple(runs), tuple(events), declines, tuple(times))
    return Record(None, bot)


# -- what a run reads and spends (S-145-13, S-145-14) --------------------------------------------


@dataclass(slots=True)
class Meter:
    """A repository's GraphQL reads, each asking GitHub's rateLimit for its cost: the calls made
    and the points they cost"""

    graphql: GraphQL
    calls: int = 0
    points: int = 0

    def __call__(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        stripped = query.rstrip()
        if not stripped.endswith("}"):
            raise ReleaseError(f"a GraphQL query ends with its closing brace; got {stripped[-40:]!r}")
        answer = self.graphql(stripped[:-1] + " rateLimit { cost } }", variables)
        self.calls += 1
        errors = answer.get("errors")
        if errors:
            raise refused("GitHub answered errors", errors)
        data = answer.get("data")
        limit = data.get("rateLimit") if isinstance(data, dict) else None
        cost = limit.get("cost") if isinstance(limit, dict) else None
        if isinstance(cost, int) and not isinstance(cost, bool):
            self.points += cost
        return answer


type Reader = Callable[[str], GraphQL]  # a repository's GraphQL: the home's as the App, another's with the read token


# -- writes, through `shipmill gh`'s path ---------------------------------------------------------


class LinkRefused(ReleaseError):
    """chains.py link refused a link, with its message"""


class Hub(Protocol):
    """The record's and the takes' writes, each one `shipmill gh`'s; rest_calls counts the REST
    calls they made"""

    rest_calls: int

    def open_issue(self, title: str, text: str, label: str) -> int:
        """Open an issue labelled label; its number"""
        ...

    def edit_body(self, number: int, text: str) -> None: ...

    def comment(self, number: int, text: str) -> str:
        """Post a comment; its URL"""
        ...

    def edit_comment(self, comment_id: str, text: str) -> None: ...

    def close_duplicate(self, number: int) -> None:
        """Close the issue with GitHub's `duplicate` state reason"""
        ...

    def close_not_planned(self, number: int) -> None:
        """Close the issue with GitHub's `not_planned` state reason (spec 165, held-stale)"""
        ...

    def add_label(self, number: int, label: str) -> None: ...

    def repo_labels(self) -> frozenset[str]: ...

    def create_label(self, name: str, color: str, description: str) -> None: ...

    def thread(self, number: int) -> str:
        """An item's body and every comment of it, the text `shipmill gh` reads before a decided
        comment posts (D-104)"""
        ...

    def link(self, member: ItemRef, root: ItemRef) -> None:
        """member's blocked-by link to root, through `shipmill link`'s path; LinkRefused when
        chains.py refuses it"""
        ...


def chains_link(runner: ChainsRunner, root_dir: Path, member: ItemRef, root: ItemRef) -> None:
    """S-145-4: member's blocked-by link to root through chains.py link, run from the checkout as
    `shipmill link` runs it (spec 041, spec 126); LinkRefused with its message when it refuses"""
    request = link.LinkRequest(False, member, root, False)
    proc = runner(request.command(sys.executable, link.chains_script()), root_dir)
    if proc.returncode != 0:
        said = (proc.stderr.strip() or proc.stdout.strip() or f"chains.py link exited {proc.returncode}").splitlines()
        raise LinkRefused(f"{member} --blocked-by {root}: {said[-1]}")


# -- the operations (spec 143's shape) ------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Settings:
    """What a pool command reads besides GitHub: the home repository, the policy's autonomy and
    decision levels, `[agents] projects`, the maintainer a decided comment names, the direction
    on the default branch, the plan reader, the moment, and with --product the other repos"""

    repo: str
    autonomy: AutonomyPolicy
    decisions: DecisionPolicy
    slots: int | None
    maintainer: str | None
    direction: Direction | None
    plan_serves: PlanServes
    now: dt.datetime
    product: tuple[str, ...] = ()
    # spec 165: [agents] self_found_held_since (None: no held pool), every login the maintainer
    # role resolves (whose `+1` accepts a self-found issue), and the reader of accepted work
    self_found_since: dt.date | None = None
    maintainers: tuple[str, ...] = ()
    work: Callable[[], item_rules.WorkReads] = triage.LiveWork

    @property
    def home(self) -> str:
        return self.repo.lower()


# -- the held pool (spec 165) ---------------------------------------------------------------------

STALE_DAYS = 30  # days without an update after which a held issue is proposed held-stale (S-165-9)
STALE = dt.timedelta(days=STALE_DAYS)


@dataclass(frozen=True, slots=True)
class Held:
    """One open self-found issue: its reference, title, creation and last update"""

    ref: ItemRef
    title: str
    created: dt.datetime
    updated: dt.datetime

    def days(self, now: dt.datetime) -> int:
        return (now - self.updated).days

    def shown(self, home: str, now: dt.datetime) -> dict[str, Any]:
        """S-165-9: the issue as `held` lists it"""
        return {
            "number": self.ref.shown(home),
            "title": self.title,
            "created": _stamp(self.created),
            "days": self.days(now),
        }


def _stamp(at: dt.datetime) -> str:
    return at.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _accepted_reads(graphql: GraphQL, repo: str, numbers: Sequence[int]) -> dict[int, dict[str, Any]]:
    """Spec 165: the candidates' `+1` reactions and the open issues each blocks, as the triage
    read asks them of its self-found candidates (triage_reads.accepted_reads)"""
    owner, _, name = repo.partition("/")

    def run(query: str, variables: Mapping[str, str | int]) -> dict[str, Any]:
        return graphql(query, {k: str(v) for k, v in variables.items()})

    return triage_reads.accepted_reads(run, (owner, name), numbers, True)


def _facts(item: Item, read: Mapping[str, Any], bot: str) -> model.ItemFacts:
    """The facts the self-found rule reads of an issue the full read gave, its acceptance from read"""
    owner, _, name = item.ref.repo.partition("/")
    login = item.author
    node = {
        "body": item.body,
        "createdAt": _stamp(item.created),
        "author": {"login": login, "__typename": "Bot" if login.endswith("[bot]") else "User"},
    }
    return model.ItemFacts(
        item.ref,
        ItemKind.ISSUE,
        title=item.title,
        parent=item.parent,
        labels=item.labels,
        body=forge_facts.body_facts(node, (owner, name), app_of(bot)),
        accepted_by=forge_facts.accepted_logins(read),
        blocking=tuple(r for r in forge_facts.open_blocking(read) if r != item.ref),
    )


def pulled(pool: Pool, bot: str) -> set[ItemRef]:
    """The home's issues an open pull request of it is on, as the triage read reads one off an
    issue's timeline (S-165-3 keeps such an issue's state): it closes the issue, builds part of it
    (covers_part), or is its spec by an author D-16 trusts (item_rules.spec_prs)"""
    found: set[ItemRef] = set()
    for pull in pool.pulls():
        found.update(pull.closes)
        if pull.ref.repo != pool.home:
            continue
        node = {**pull.node(), "author": {"login": pull.author}, "authorAssociation": pull.association}
        part = item_marks.part_of(pull.body)
        if part is not None and item_rules.covers_part(node, part, bot):
            found.add(ref_of(pool.home, part))
        spec = item_rules.spec_for(pull.body)
        if spec is not None and item_rules.trusted(pull.author, pull.association, bot):
            found.add(ref_of(spec[0] or pool.home, spec[1]))
    return found


def held(
    pool: Pool, settings: Settings, bot: str, graphql: GraphQL, only: Iterable[ItemRef] | None = None
) -> list[Held]:
    """S-165-9: the home's open issues the triage read's rule reads as self-found
    (item_rules.self_found): those the App filed on or after `[agents] self_found_held_since`,
    whose `+1` reactions and what they block are read in a query of their own, as the triage read
    reads them, and whose accepted work Settings.work reads; none without the key. With ``only``,
    of those issues alone (a take's check). One an open pull request is on is no held one (pulled).
    The least recently updated first"""
    since = settings.self_found_since
    if since is None:
        return []
    wanted = None if only is None else set(only)
    on = pulled(pool, bot)
    candidates = [
        i
        for i in pool.issues()
        if i.ref.repo == settings.home
        and (wanted is None or i.ref in wanted)
        and i.ref not in on
        and triage.same_login(i.author, bot)
        and i.created.astimezone(dt.UTC).date() >= since
    ]
    if not candidates:
        return []
    reads = _accepted_reads(graphql, settings.repo, [i.ref.number for i in candidates])
    parents = {
        i.parent: model.ItemFacts(i.parent, ItemKind.ISSUE, labels=pool.items[i.parent].labels)
        for i in candidates
        if i.parent is not None and i.parent in pool.items
    }
    owner, _, name = settings.home.partition("/")
    context = item_rules.ReadContext(  # the rule reads only its items (a parent's labels) and work here
        repo=(owner, name),
        gates={},
        loops={},
        states={},
        closes={},
        issues=(),
        planned=(),
        windows={},
        held={},
        started={},
        opportunities={},
        stable=None,
        revisits=None,
        ids=None,
        items=item_rules.KnownItems(parents, settings.now),
        work=settings.work(),
    )
    roles = triage.roles_table([(item_rules.MAINTAINER, settings.maintainers)]) if settings.maintainers else None
    setup = item_rules.Setup(bot_login=bot, roles=roles, self_found_since=since)
    found = [
        Held(i.ref, i.title, i.created, i.updated)
        for i in candidates
        if item_rules.self_found(_facts(i, reads.get(i.ref.number, {}), bot), setup, context)
    ]
    return sorted(found, key=lambda h: (h.updated, h.ref))


def stale_print(ref: ItemRef, updated: dt.datetime) -> Fingerprint:
    """A held-stale proposal's fingerprint: its issue and its last update, so an update, a reopen
    among them, changes it"""
    return fingerprint(str(ref), _stamp(updated))


def held_stale(found: Sequence[Held], home: str, now: dt.datetime) -> list[Proposal]:
    """S-165-9: held-stale for each held issue not updated for STALE_DAYS, the least recently
    updated ranking first (its score the days since its update)"""
    proposals = []
    for h in found:
        days = h.days(now)
        if now - h.updated < STALE:
            continue
        evidence = {"issue": h.ref.shown(home), "title": h.title, "updated": _stamp(h.updated), "days": days}
        proposals.append(
            Proposal(
                proposal_id(Kind.HELD_STALE, (h.ref,)),
                Kind.HELD_STALE,
                (h.ref,),
                evidence,
                stale_print(h.ref, h.updated),
                (now - h.updated).total_seconds() / 86400,
            )
        )
    return proposals


def held_line(found: Sequence[Held]) -> str:
    """The run comment's line naming the held issues the run listed, with each one's creation and
    last update, which the next run's unchanged short-cut reads (S-165-13)"""
    data = {"held": {str(h.ref.number): [_stamp(h.created), _stamp(h.updated)] for h in found}}
    return f"Held: {len(found)} self-found issues, held until the maintainer accepts them. {_hidden(data)}"


def held_of(text: str) -> dict[int, tuple[dt.datetime, dt.datetime]] | None:
    """The held issues a run comment's `Held:` line lists, by number; None without the line"""
    for line in text.splitlines():
        if not line.startswith("Held: "):
            continue
        data = _read_hidden(line)
        listed = data.get("held") if data is not None else None
        if not isinstance(listed, dict):
            return None
        found: dict[int, tuple[dt.datetime, dt.datetime]] = {}
        for number, times in listed.items():
            if not str(number).isdigit() or not isinstance(times, list) or len(times) != 2:
                raise refused("a run comment's held issue needs its number, creation and update", listed)
            found[int(number)] = (
                item_list.moment(times[0], "a held issue's createdAt"),
                item_list.moment(times[1], "a held issue's updatedAt"),
            )
        return found
    return None


def crossed(
    record: Record, listing: item_list.Listing, now: dt.datetime, since: dt.date | None = None
) -> list[int] | None:
    """S-165-13: the held issues the newest run comment lists, open in the list read, that crossed
    STALE_DAYS without an update since that run, by number; read from the list read alone. None
    when the newest run read the held pool under another setting of the key (a `Held:` line with
    since None, or none with since set), so the key's change reads in full"""
    if not record.runs:
        return []
    run = record.runs[-1]
    if (run.held is None) != (since is None):
        return None
    found = []
    for number in sorted(run.held or {}):
        listed = listing.items.get(number)
        if listed is None or listed.kind is not ItemKind.ISSUE:
            continue
        if run.time - listed.updated < STALE <= now - listed.updated:
            found.append(number)
    return found


def held_listed(record: Record, listing: item_list.Listing, home: str, now: dt.datetime) -> list[dict[str, Any]]:
    """The held issues an unchanged run lists: the newest run comment's, still open in the list
    read, with their titles and updates from it, the least recently updated first"""
    run = record.runs[-1] if record.runs else None
    found = []
    for number, (created, _) in (run.held or {}).items() if run is not None else ():
        listed = listing.items.get(number)
        if listed is not None and listed.kind is ItemKind.ISSUE:
            found.append(Held(ref_of(home, number), listed.title, created, listed.updated))
    return [h.shown(home, now) for h in sorted(found, key=lambda h: (h.updated, h.ref))]


def level(settings: Settings, listing: item_list.Listing) -> Autonomy:
    """The triage stage's effective level: an open shipmill-hold issue turns act into propose"""
    held = tuple(
        f"#{i.number} {i.title}" for i in listing.items.values() if i.kind is ItemKind.ISSUE and HOLD_LABEL in i.labels
    )
    return settings.autonomy.effective(Stage(StageKind.TRIAGE), Hold(held))


def _open_digest(listings: Mapping[str, item_list.Listing], record: int | None, home: str) -> str:
    refs = sorted(
        f"{repo.lower()}#{n}"
        for repo, listing in listings.items()
        for n in listing.items
        if not (repo.lower() == home and n == record)
    )
    return _hex(*refs)


def unchanged(
    record: Record, listings: Mapping[str, item_list.Listing], open_digest: str, direction: str | None, home: str
) -> bool:
    """S-145-13: nothing changed since the newest run comment: no open item updated after its
    time, the same open set and direction, and no comment on the record since"""
    if not record.runs:
        return False
    run = record.runs[-1]
    if run.open_digest != open_digest or run.direction != direction:
        return False
    if any(at > run.created for at in record.comments):
        return False
    return all(
        item.updated <= run.time
        for repo, listing in listings.items()
        for n, item in listing.items.items()
        if not (repo.lower() == home and n == record.number)
    )


def _pool(settings: Settings, meters: Mapping[str, Meter], record: Record) -> Pool:
    items: dict[ItemRef, Item] = {}
    partial = False
    for repo, meter in meters.items():
        found, cut = read_full(repo, meter)
        partial = partial or cut
        items |= {i.ref: i for i in found if not (i.ref.repo == settings.home and i.ref.number == record.number)}
    return Pool(settings.home, items, partial)


def _duplicate_print(close: Item, keep: Item) -> Fingerprint:
    return fingerprint(str(close.ref), close.edited or "", str(keep.ref), keep.edited or "")


def current(p: Proposal, pool: Pool) -> Proposal | None:
    """A recorded cluster or duplicate re-read on the pool, its evidence and fingerprint as they
    stand; None when one of its items is no longer open"""
    if not all(r in pool.items for r in p.items):
        return None
    if p.kind is Kind.CLUSTER:
        return cluster(pool, p.items[0], p.items[1:], str(p.evidence.get("case", "")))
    if p.kind is Kind.DUPLICATE:
        return Proposal(
            p.id, p.kind, p.items, p.evidence, _duplicate_print(pool.items[p.items[0]], pool.items[p.items[1]]), p.score
        )
    if p.kind is Kind.HELD_STALE:
        return Proposal(p.id, p.kind, p.items, p.evidence, stale_print(p.items[0], pool.items[p.items[0]].updated))
    return p


def linked(pool: Pool, root: ItemRef, members: Iterable[ItemRef]) -> bool:
    return all(root in pool.items[m].blockers for m in members if m in pool.items)


@dataclass(frozen=True, slots=True)
class Settled:
    """A run's open proposals, ranked, and its run comment's event lines"""

    open: list[Proposal]
    lines: list[str]
    proposed: list[Proposal]


def settle(record: Record, pool: Pool, found: Sequence[Proposal]) -> Settled:
    """What became of each earlier proposal, and the new ones this run adds: a recorded one is
    taken by hand when its links, close or focus are there, lapses when its cause is gone or an
    item closed, and is declined by a note; an App's write that was undone declines it
    (S-145-12); at most NEW_CAP new ones, the best evidenced first, in the room OPEN_CAP leaves
    beside the kept ones"""
    computed = {p.id: p for p in found}
    lines: list[str] = []
    undone: dict[ProposalId, Fingerprint] = {}
    for pid, last in record.latest().items():
        if last.event is not Event.TAKEN or not last.by_app or not all(r in pool.items for r in last.items):
            continue
        if last.kind is Kind.CLUSTER and not linked(pool, last.items[0], last.items[1:]):
            again = cluster(pool, last.items[0], last.items[1:], "")
        elif last.kind is Kind.DUPLICATE:  # the App closed it, and it is open again
            print_ = _duplicate_print(pool.items[last.items[0]], pool.items[last.items[1]])
            again = Proposal(pid, Kind.DUPLICATE, last.items, {}, print_)
        elif last.kind is Kind.HELD_STALE:  # S-165-10: the App closed it, and the reopen is the veto
            print_ = stale_print(last.items[0], pool.items[last.items[0]].updated)
            again = Proposal(pid, Kind.HELD_STALE, last.items, {}, print_)
        else:
            continue
        undone[pid] = again.fingerprint
        lines.append(_undone(again))
    kept: list[Proposal] = []
    for prev in record.proposals:
        if pool.partial and any(r not in pool.items for r in prev.items):
            kept.append(prev)  # an item the capped read didn't reach is unknown, not closed
            continue
        now = current(prev, pool) if prev.kind is Kind.CLUSTER else computed.get(prev.id)
        if _by_hand(prev, pool):
            lines.append(event_line(Event.TAKEN, now or prev, BY_HAND))
        elif now is None:
            lines.append(event_line(Event.LAPSED, prev))
        elif record.declined(now, undone):
            lines.append(event_line(Event.DECLINED, now))
        else:
            kept.append(now)
    known = {p.id for p in record.proposals}
    room = max(0, min(NEW_CAP, OPEN_CAP - len(kept)))  # a kept proposal is never cut for a new one
    proposed = [p for p in found if p.id not in known and not record.declined(p, undone)][:room]
    opened = ranked([*kept, *proposed])
    lines += [event_line(Event.PROPOSED, p) for p in proposed]
    return Settled(opened, lines, proposed)


def _by_hand(p: Proposal, pool: Pool) -> bool:
    """A proposal whose links, close, or focus are found already there"""
    if p.kind is Kind.CLUSTER:
        return all(r in pool.items for r in p.items) and linked(pool, p.items[0], p.items[1:])
    if p.kind is Kind.DUPLICATE:
        return p.items[0] not in pool.items and p.items[1] in pool.items
    if p.kind is Kind.FOCUS:
        return p.items[0] in pool.items and FOCUS in pool.items[p.items[0]].labels
    if p.kind is Kind.HELD_STALE:
        return p.items[0] not in pool.items
    return False


def _undone(p: Proposal) -> str:
    """The event line of an App's write found undone, named by its kind and items"""
    data = {"kind": p.kind.value, "items": [str(r) for r in p.items]}
    named = ", ".join(str(r) for r in p.items)
    return f"- {Event.UNDONE} {p.id} (fingerprint {p.fingerprint}): {p.kind} {named} {_hidden(data)}"


@dataclass(slots=True)
class Writer:
    """The record's writes for one command: what it would write, and, unless dry, the writes"""

    hub: Hub
    repo: str
    dry: bool
    lines: list[str] = field(default_factory=list)

    def steps(self, steps: Sequence[tuple[str | None, Callable[[], object]]]) -> None:
        """Each write in order, its line kept even when dry; a step with no line is the record's,
        which keeps its own lines and runs dry too. A refused first link is LINK_REFUSED; a write
        that fails after others landed is FAILED, its message naming what is already written, so
        the caller knows what stands half done"""
        done: list[str] = []
        for line, do in steps:
            if line is not None:
                self.lines.append(line)
            if self.dry and line is not None:
                continue
            try:
                do()
            except ReleaseError as exc:
                if done:
                    raise refuse(Code.FAILED, f"{exc}; already written: {'; '.join(done)}") from None
                if isinstance(exc, LinkRefused):
                    raise refuse(Code.LINK_REFUSED, str(exc), rule="S-145-10") from None
                raise
            done.append("the record's taken event" if line is None else line)

    def ensure_label(self) -> None:
        if POOL_REVIEW in model.Labels.of(self.hub.repo_labels()):
            return
        self.lines.append(f"label: create `{POOL_REVIEW}`")
        if not self.dry:
            self.hub.create_label(POOL_REVIEW, *look(POOL_REVIEW))

    def record(self, record: Record, proposals: Sequence[Proposal]) -> int | None:
        """Open the record with these proposals, or rewrite its body; its number (None on a dry
        run that would open it)"""
        if record.number is None:
            if self.dry:
                self.lines.append(f"open: `{TITLE}`, labelled `{POOL_REVIEW}`, with {len(proposals)} open proposals")
                return None
            self.ensure_label()
            number = self.hub.open_issue(TITLE, body(None, proposals), POOL_REVIEW)
            self.hub.edit_body(number, body(number, proposals))
            return number
        self.lines.append(f"body: #{record.number} lists {len(proposals)} open proposals")
        if not self.dry:
            self.hub.edit_body(record.number, body(record.number, proposals))
        return record.number

    def run(self, number: int | None, text: str) -> None:
        self.lines.append(f"comment: {text.splitlines()[0]}")
        if not self.dry and number is not None:
            self.hub.comment(number, text)

    def add_to_run(
        self,
        record: Record,
        number: int | None,
        extra: Sequence[str],
        at: dt.datetime,
        digests: tuple[str, str | None],
    ) -> None:
        """S-145-11: `pool propose` and `pool take` add to the run comment of the run they follow,
        by editing it; with no run yet, they post the first"""
        if not record.runs:
            self.run(number, run_comment(at, digests[0], digests[1], len(record.proposals), extra))
            return
        last = record.runs[-1]
        text = agent_marker.unmarked(last.body).rstrip("\n")
        text = text.replace("\nNothing proposed, taken, declined, or lapsed.", "")
        self.lines.append(f"edit: run comment {last.id}: {len(extra)} lines")
        if not self.dry:
            self.hub.edit_comment(last.id, text + "\n" + "\n".join(extra) + "\n")


def _result(settings: Settings, proposals: Sequence[Proposal], **more: Any) -> dict[str, Any]:
    return {"proposals": [p.record(settings.home, "open") for p in proposals], **more}


def _spend(meters: Iterable[Meter], hub: Hub, start: int) -> dict[str, int]:
    found = list(meters)
    return {
        "graphql_points": sum(m.points for m in found),
        "graphql_calls": sum(m.calls for m in found),
        "rest_calls": hub.rest_calls - start,
    }


def review(settings: Settings, reader: Reader, hub: Hub, dry_run: bool) -> dict[str, Any]:
    """`pool review`: reads the record and the list query first, and when nothing changed since
    the newest run, and no held issue its run comment lists crossed STALE_DAYS since (S-165-13),
    prints the open proposals as they stand and writes nothing (S-145-13); else one full read, the
    proposals, the held pool and its held-stale proposals (S-165-9), what became of the earlier
    ones, and under propose or act the record's body and one run comment (S-145-11)"""
    start = hub.rest_calls
    repos = (settings.repo, *settings.product)
    meters = {repo: Meter(reader(repo)) for repo in repos}
    record = read_record(settings.repo, meters[settings.repo])
    listings = {repo: item_list.read(repo, meters[repo], record.bot) for repo in repos}
    digests = (
        _open_digest(listings, record.number, settings.home),
        settings.direction.digest if settings.direction else None,
    )
    stage = level(settings, listings[settings.repo])
    common = {"record": record.number, "level": stage.value, "dry_run": dry_run or stage is Autonomy.OBSERVE}
    home = listings[settings.repo]
    if (
        unchanged(record, listings, *digests, settings.home)
        and crossed(record, home, settings.now, settings.self_found_since) == []
    ):
        return _result(
            settings,
            record.proposals,
            events=[],
            references=[],
            near=[],
            items=[],
            held=held_listed(record, home, settings.home, settings.now),
            unchanged=True,
            partial=False,
            spend=_spend(meters.values(), hub, start),
            writes=[],
            **common,
        )
    pool = _pool(settings, meters, record)
    findings = find(pool, record.bot, settings.direction, settings.slots, settings.plan_serves)
    found = held(pool, settings, record.bot, meters[settings.repo])
    proposals = ranked([*findings.proposals, *held_stale(found, settings.home, settings.now)])
    settled = settle(record, pool, proposals)
    writer = Writer(hub, settings.repo, bool(common["dry_run"]))
    number = writer.record(record, settled.open)
    listed = None if settings.self_found_since is None else found
    writer.run(number, run_comment(settings.now, *digests, len(settled.open), settled.lines, listed))
    return _result(
        settings,
        settled.open,
        events=[_line_text(x) for x in settled.lines],
        references=findings.references,
        near=findings.near,
        items=findings.items,
        held=[h.shown(settings.home, settings.now) for h in found],
        unchanged=False,
        partial=pool.partial,
        spend=_spend(meters.values(), hub, start),
        writes=writer.lines,
        **(common | {"record": number}),
    )


def _line_text(line: str) -> str:
    return _HIDDEN.sub("", line).strip().removeprefix("- ")


def parse_item(text: str, home: str) -> ItemRef | None:
    """`N`, `#N`, or `owner/name#N`; None for anything else"""
    given = text.strip()
    if re.fullmatch(r"#?[1-9][0-9]*", given):
        return ref_of(home, int(given.lstrip("#")))
    found = _REF.fullmatch(given)
    return None if found is None else ref_of(found["repo"], int(found["number"]))


def propose_cluster(
    settings: Settings, reader: Reader, hub: Hub, root_text: str, member_texts: Sequence[str], case: str, dry_run: bool
) -> dict[str, Any]:
    """`pool propose cluster`: records the cluster a session judged, with its case, after every
    rule (S-145-5) holds, in the record's body and the run comment"""
    home = settings.home
    root, members = parse_item(root_text, home), [parse_item(m, home) for m in member_texts]
    bad = [t for t, r in zip((root_text, *member_texts), (root, *members), strict=True) if r is None]
    text = case.strip()
    argued = [
        Refusal(Code.BAD_ARGUMENTS, f"{', '.join(bad)} is no item: write N, #N, or owner/name#N", rule="S-145-5")
        if bad
        else None,
        Refusal(
            Code.BAD_ARGUMENTS,
            "--case is empty or on several lines; give the session's case on one line",
            rule="S-145-5",
        )
        if len(text.splitlines()) != 1  # empty, or any break str.splitlines reads, as the record's reader splits
        else None,
    ]
    collect(*argued)
    assert root is not None
    named = [m for m in members if m is not None]
    collect(
        Refusal(Code.BAD_ARGUMENTS, "a cluster's root is never one of its members", rule="S-145-5")
        if root in named
        else None,
        Refusal(Code.BAD_ARGUMENTS, "a member is named twice", rule="S-145-5")
        if len(set(named)) != len(named)
        else None,
    )
    meter = Meter(reader(settings.repo))
    record = read_record(settings.repo, meter)
    pool = _pool(settings, {settings.repo: meter}, record)
    stage = level(settings, item_list.Listing({r.number: _listed(i) for r, i in pool.items.items() if r.repo == home}))
    others = [r for r in (root, *named) if r.repo != home]
    closed = [r for r in (root, *named) if r.repo == home and not pool.open_issue(r)]
    cycle = [m for m in named if m in waits_on(pool, root) or m == root]
    proposal = cluster(pool, root, named, text)
    until = record.declines.get(proposal.id)
    collect(
        Refusal(
            Code.OTHER_REPO,
            f"{', '.join(map(str, others))} is in another repository; a review writes only in {settings.repo}",
            next=Next.YOU,
        )
        if others
        else None,
        Refusal(Code.NOT_OPEN, f"{', '.join(r.shown(home) for r in closed)} is no open issue") if closed else None,
        Refusal(Code.ALREADY_LINKED, f"every member already waits on {root.shown(home)}")
        if not closed and not others and linked(pool, root, named)
        else None,
        Refusal(
            Code.LINK_CYCLE,
            f"{root.shown(home)} already waits on {', '.join(m.shown(home) for m in cycle)}: linking would cycle",
        )
        if cycle
        else None,
        Refusal(
            Code.PROPOSAL_DECLINED,
            f"{proposal.id} was declined"
            + (f" while its fingerprint is {until}" if until is not None else " until the maintainer says otherwise"),
            next=Next.MAINTAINER,
        )
        if record.declined(proposal)
        else None,
    )
    writer = Writer(hub, settings.repo, dry_run or stage is Autonomy.OBSERVE)
    kept = ranked(p for p in record.proposals if p.id != proposal.id)
    dropped = kept[OPEN_CAP - 1 :]  # the judged cluster is recorded; the lowest-ranked kept one lapses
    proposals = ranked([*kept[: OPEN_CAP - 1], proposal])
    number = writer.record(record, proposals)
    digests = (record.runs[-1].open_digest or "0" * 8, record.runs[-1].direction) if record.runs else ("0" * 8, None)
    events = [event_line(Event.PROPOSED, proposal), *(event_line(Event.LAPSED, p) for p in dropped)]
    writer.add_to_run(record, number, events, settings.now, digests)
    return {
        "proposal": proposal.record(home, "open"),
        "record": number,
        "level": stage.value,
        "dry_run": writer.dry,
        "writes": writer.lines,
    }


def _listed(item: Item) -> item_list.Listed:
    return item_list.Listed(item.ref.number, item.kind, item.title, item.updated, item.labels)


def maintainer_fix(p: Proposal, settings: Settings, pool: Pool) -> str | None:
    """S-145-8: the spec 108 command that takes a maintainer's move, None when it is by hand"""
    by = settings.maintainer or "<login>"
    if p.kind is Kind.FOCUS:
        return f"{cli_command()} project focus {p.items[0].number} --by {by}"
    if p.kind is Kind.NO_GOAL:
        head = project_head(pool, p.items[0]) if p.items and p.items[0] in pool.items else None
        return None if head is None else f"{cli_command()} project hold {head.number} --by {by}"
    return None


def take(settings: Settings, reader: Reader, hub: Hub, pid_text: str, dry_run: bool) -> dict[str, Any]:
    """`pool take`: checks every rule before any write (S-145-8 to S-145-10), then writes a
    cluster's links and its root's comment, a duplicate's close, or a held-stale issue's close as
    not planned (S-165-10), and the record"""
    if not _PROPOSAL_ID.fullmatch(pid_text):
        raise refuse(Code.BAD_ARGUMENTS, f"{pid_text!r} is no proposal id: P- and eight hex digits", rule="S-145-10")
    pid = ProposalId(pid_text)
    home = settings.home
    meter = Meter(reader(settings.repo))
    record = read_record(settings.repo, meter)
    found = record.opened(pid)
    if found is None:
        raise refuse(
            Code.PROPOSAL_UNKNOWN,
            f"{pid} is no open proposal of the record",
            f"{cli_command()} pool review --json",
        )
    pool = _pool(settings, {settings.repo: meter}, record)
    if found.kind in MAINTAINER_KINDS:
        raise refuse(
            Code.MAINTAINER_MOVE,
            f"{pid} is a {found.kind} proposal: a focus, hold or close is the maintainer's move (spec 108)",
            maintainer_fix(found, settings, pool),
            Next.MAINTAINER,
        )
    stage = level(settings, item_list.Listing({r.number: _listed(i) for r, i in pool.items.items() if r.repo == home}))
    zone = Zone.IMPLEMENTATION if found.kind is Kind.CLUSTER else Zone.TRIAGE_VERDICT
    at = settings.decisions.level(zone)
    others = [r for r in found.items if r.repo != home]
    gone = [r for r in found.items if r not in pool.items]
    now = current(found, pool)
    done = now is not None and found.kind is Kind.CLUSTER and linked(pool, found.items[0], found.items[1:])
    root = found.items[0]
    cycle = [m for m in found.items[1:] if m in waits_on(pool, root)] if found.kind is Kind.CLUSTER and not gone else []
    stale_take = found.kind is Kind.HELD_STALE and not gone and not others
    unheld = stale_take and _unheld(pool, settings, record.bot, meter, root)
    collect(
        Refusal(Code.OTHER_REPO, f"{pid} names {', '.join(map(str, others))}, another repository's", rule="S-145-10")
        if others
        else None,
        Refusal(Code.PROPOSAL_STALE, f"{', '.join(r.shown(home) for r in gone)} closed since {pid} was proposed")
        if gone and not others
        else None,
        Refusal(Code.PROPOSAL_STALE, f"every member of {pid} already waits on its root") if done else None,
        Refusal(
            Code.PROPOSAL_STALE,
            f"{root.shown(home)} is no longer held, or was updated in the last {STALE_DAYS} days, since {pid} was"
            " proposed",
            rule="S-165-10",
        )
        if unheld
        else None,
        Refusal(
            Code.LINK_CYCLE,
            f"{root.shown(home)} now waits on {', '.join(m.shown(home) for m in cycle)}: linking would cycle",
        )
        if cycle
        else None,
        Refusal(
            Code.PROPOSAL_DECLINED,
            f"the maintainer declined {pid} and its evidence is unchanged",
            next=Next.MAINTAINER,
            rule="S-145-10",
        )
        if now is not None and record.declined(now)
        else None,
        Refusal(
            Code.LEVEL_PROPOSES,
            f"[autonomy] triage is {stage} here, so the App only proposes; the maintainer takes {pid} by hand",
            next=Next.MAINTAINER,
        )
        if stage is Autonomy.PROPOSE
        else None,
        Refusal(
            Code.LEVEL_PROPOSES,
            f"[decisions] {zone} is {at}, so the maintainer takes {pid} by hand",
            next=Next.MAINTAINER,
        )
        if at is Level.NEVER or (found.kind is Kind.CLUSTER and at is Level.ASK)
        else None,
    )
    assert now is not None
    decided = at in DECIDED_AT[now.kind]
    target = now.items[0]  # the duplicate closed, or the cluster's root
    named = _advisory(hub.thread(target.number), decided_comment(now, settings, zone)) if decided else None
    if named is not None:
        raise refuse(
            Code.LEVEL_PROPOSES,
            f"{target.shown(home)} names {named}, and a decision on a known vulnerability is asked whatever its "
            f"zone's level (D-104), so the maintainer takes {pid} by hand",
            next=Next.MAINTAINER,
        )
    writer = Writer(hub, settings.repo, dry_run or stage is Autonomy.OBSERVE)
    proposals = [p for p in record.proposals if p.id != pid]
    digests = (record.runs[-1].open_digest or "0" * 8, record.runs[-1].direction) if record.runs else ("0" * 8, None)
    numbers: list[int | None] = []

    def recorded(wrote: str) -> Callable[[], object]:
        """The record's write of the take, right after the write that makes it one, so a later
        failure still finds the take recorded and a reopen reads as undone"""

        def do() -> None:
            number = writer.record(record, proposals)
            event = event_line(Event.TAKEN, now, f"{BY_APP} ({wrote})")
            writer.add_to_run(record, number, [event], settings.now, digests)
            numbers.append(number)

        return do

    if now.kind is Kind.CLUSTER:
        _take_cluster(now, pool, writer, settings, decided, recorded)
    elif now.kind is Kind.HELD_STALE:
        _take_held_stale(now, settings, decided, writer, recorded)
    else:
        _take_duplicate(now, settings, decided, writer, recorded)
    return {
        "proposal": now.record(home, "taken"),
        "record": numbers[0] if numbers else record.number,
        "level": stage.value,
        "zone": {"zone": zone.value, "level": at.value},
        "dry_run": writer.dry,
        "writes": writer.lines,
    }


def _take_cluster(
    p: Proposal,
    pool: Pool,
    writer: Writer,
    settings: Settings,
    decided: bool,
    recorded: Callable[[str], Callable[[], object]],
) -> None:
    """The links, then the record, then the root's comment; at notify in `implementation` the
    decided comment and the `decided` label on the root too"""
    root, members = p.items[0], p.items[1:]
    home = pool.home
    linking = [m for m in members if root not in pool.items[m].blockers]
    text = (
        f"Pool review {p.id}: {', '.join(m.shown(home) for m in members)} wait on this issue as their root cause, "
        f"each now blocked by it.\n\nCase: {quoted(p.evidence['case'])}\n"
    )
    wrote = f"linked {', '.join(m.shown(home) for m in linking)} to {root.shown(home)}"
    steps: list[tuple[str | None, Callable[[], object]]] = [
        *(
            (f"link: {m.shown(home)} --blocked-by {root.shown(home)}", lambda m=m: writer.hub.link(m, root))
            for m in linking
        ),
        (None, recorded(wrote + (", decided at notify" if decided else ""))),
        (f"comment: {root.shown(home)}: {text.splitlines()[0]}", lambda: writer.hub.comment(root.number, text)),
    ]
    if decided:
        steps += _decided_steps(p, settings, Zone.IMPLEMENTATION, root, writer)
    writer.steps(steps)


def verdict_comment(p: Proposal, home: str) -> str:
    """S-145-9: the duplicate's triage verdict: its `verdict` pair (spec 160), then for people
    `Triage: **duplicate** of #<n>.`, the id and evidence"""
    e = p.evidence
    lines = [
        verdicts.pair(home, "duplicate"),
        f"Triage: **duplicate** of {p.items[1].shown(home)}.",
        "",
        f"Pool review {p.id}: {e['shared']} eight-word phrases these two issues share and no other open item holds, "
        f'such as "{e["phrase"]}".',
    ]
    if e.get("cites"):
        lines += ["", f"The line that names the other: {quoted(e['cites'])}"]
    return "\n".join(lines) + "\n"


def quoted(line: str) -> str:
    """Another author's line in a code span, so its @logins mention no one (D-61) and its
    markup shows as written: the span's backticks outnumber any run inside it"""
    ticks = "`" * (max((len(run) for run in re.findall(r"`+", line)), default=0) + 1)
    return f"{ticks}{line}{ticks}" if len(ticks) == 1 else f"{ticks} {line} {ticks}"


DECIDED_AT = {  # the levels at which a take posts the decided comment (D-184; spec 145, cluster; S-165-10)
    Kind.DUPLICATE: frozenset({Level.NOTIFY, Level.ASK}),
    Kind.CLUSTER: frozenset({Level.NOTIFY}),
    Kind.HELD_STALE: frozenset({Level.NOTIFY, Level.ASK}),
}


def decided_comment(p: Proposal, settings: Settings, zone: Zone) -> str:
    """D-184: the decided comment a duplicate's close carries at notify and at ask, and a
    cluster's links at notify (needs-decision.md, A decided comment)"""
    until = settings.now.astimezone(dt.UTC) + dt.timedelta(hours=int(settings.decisions.veto_hours))
    home = settings.home
    e = p.evidence
    if p.kind is Kind.CLUSTER:
        did = f"linked {', '.join(e['members'])} to {e['root']} as their root cause"
        why = f"the session's case, {quoted(e['case'])} (S-145-4)"
        instead = "leave the members unlinked, so each is worked as its own cause"
    elif p.kind is Kind.HELD_STALE:
        did = f"closed {p.items[0].shown(home)} as not planned"
        why = (
            f"it is self-found, held until the maintainer accepts it, and was not updated for {e['days']} days"
            " (S-165-10, D-184); reopen it to keep it"
        )
        instead = "keep it open and held, so the held pool grows with no end"
    else:
        did = f"closed {p.items[0].shown(home)} as a duplicate of {p.items[1].shown(home)}"
        why = f"the two share {e['shared']} eight-word phrases no other open item holds (S-145-9, D-184)"
        instead = "keep both open, so the same report is worked twice"
    return decided_body(str(zone), until, settings.maintainer or None, f"{did} ({p.id})", why, instead)


def _take_duplicate(
    p: Proposal, settings: Settings, decided: bool, writer: Writer, recorded: Callable[[str], Callable[[], object]]
) -> None:
    """S-145-9, D-184: at act the close, then its verdict; at notify and at ask the decided
    comment and the `decided` label too; never a needs-decision question. The close goes first
    and the record right after it, so a failed write later leaves the duplicate closed and the
    take recorded, never a verdict on an open issue"""
    close = p.items[0]
    home = settings.home
    wrote = f"closed {close.shown(home)} as a duplicate of {p.items[1].shown(home)}"
    steps: list[tuple[str | None, Callable[[], object]]] = [
        (f"close: {close.shown(home)} as a duplicate", lambda: writer.hub.close_duplicate(close.number)),
        (None, recorded(wrote + (f", decided at {settings.decisions.level(Zone.TRIAGE_VERDICT)}" if decided else ""))),
        (
            f"comment: {close.shown(home)}: Triage: **duplicate** of {p.items[1].shown(home)}.",
            lambda: writer.hub.comment(close.number, verdict_comment(p, home)),
        ),
    ]
    if decided:
        steps += _decided_steps(p, settings, Zone.TRIAGE_VERDICT, close, writer)
    writer.steps(steps)


def _unheld(pool: Pool, settings: Settings, bot: str, graphql: GraphQL, ref: ItemRef) -> bool:
    """S-165-10: whether a held-stale proposal's issue no longer reads held and stale: the
    maintainer's `+1` (which moves no updatedAt) or accepted work freed it, or it was updated"""
    stale = [h for h in held(pool, settings, bot, graphql, (ref,)) if settings.now - h.updated >= STALE]
    return not stale


def stale_comment(p: Proposal) -> str:
    """S-165-10: the comment a held-stale close carries, naming the proposal"""
    e = p.evidence
    return (
        f"Pool review {p.id}: closed as not planned. This issue is self-found, held until the maintainer accepts "
        f"it (spec 165), and was not updated for {e['days']} days.\n\n"
        "Reopen it to keep it: the pool review then records the close as undone, and the issue stays held until "
        "the maintainer's +1 on its body.\n"
    )


def _take_held_stale(
    p: Proposal, settings: Settings, decided: bool, writer: Writer, recorded: Callable[[str], Callable[[], object]]
) -> None:
    """S-165-10, D-184: at act the close as not planned, then its comment naming the proposal; at
    notify and at ask the decided comment and the `decided` label too; never a needs-decision
    question. The close goes first and the record right after it, as a duplicate's"""
    close = p.items[0]
    home = settings.home
    wrote = f"closed {close.shown(home)} as not planned"
    steps: list[tuple[str | None, Callable[[], object]]] = [
        (f"close: {close.shown(home)} as not planned", lambda: writer.hub.close_not_planned(close.number)),
        (None, recorded(wrote + (f", decided at {settings.decisions.level(Zone.TRIAGE_VERDICT)}" if decided else ""))),
        (
            f"comment: {close.shown(home)}: Pool review {p.id}: closed as not planned.",
            lambda: writer.hub.comment(close.number, stale_comment(p)),
        ),
    ]
    if decided:
        steps += _decided_steps(p, settings, Zone.TRIAGE_VERDICT, close, writer)
    writer.steps(steps)


def _decided_steps(
    p: Proposal, settings: Settings, zone: Zone, on: ItemRef, writer: Writer
) -> list[tuple[str | None, Callable[[], object]]]:
    """The decided comment on the item and its `decided` label, the label made first if missing"""
    home = settings.home
    steps: list[tuple[str | None, Callable[[], object]]] = [
        (
            f"comment: {on.shown(home)}: decided zone={zone}",
            lambda: writer.hub.comment(on.number, decided_comment(p, settings, zone)),
        )
    ]
    if DECIDED not in model.Labels.of(writer.hub.repo_labels()):
        steps.append((f"label: create `{DECIDED}`", lambda: writer.hub.create_label(DECIDED, *look(DECIDED))))
    steps.append((f"label: {on.shown(home)} add `{DECIDED}`", lambda: writer.hub.add_label(on.number, DECIDED)))
    return steps


def _advisory(*texts: str) -> str | None:
    """The first CVE or GHSA id the texts name, as `shipmill gh`'s D-104 hold reads them"""
    return next((m.group(0) for m in map(ADVISORY.search, texts) if m is not None), None)


def as_json(operation: str, item: str, outcome: Mapping[str, Any] | ReleaseError) -> str:
    """The one JSON object every pool command's --json prints, in spec 143's envelope"""
    if isinstance(outcome, ReleaseError):
        refused_ = failure(outcome)
        return json.dumps(
            {"ok": False, "operation": operation, "item": item, "refusals": [r.as_dict() for r in refused_.refusals]}
        )
    return json.dumps({"ok": True, "operation": operation, "item": item, "result": dict(outcome)})
