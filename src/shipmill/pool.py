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
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from shipmill import item_list, triage_states
from shipmill.errors import ReleaseError
from shipmill.item_list import GraphQL
from shipmill.label_registry import FOCUS, HELD, POOL_REVIEW, PROJECT

# -- the shapes every layer shares --------------------------------------------------------------

_REPO = re.compile(r"[a-z0-9_.-]+/[a-z0-9_.-]+")
_PROPOSAL_ID = re.compile(r"P-[0-9a-f]{8}")
_FINGERPRINT = re.compile(r"[0-9a-f]{8}")


@dataclass(frozen=True, slots=True, order=True)
class Ref:
    """An open item of the pool: its repository, lowercased as GitHub compares it, and number"""

    repo: str
    number: int

    def __post_init__(self) -> None:
        if not _REPO.fullmatch(self.repo):
            raise ReleaseError(f"an item's repository is a lowercase owner/name; got {self.repo!r}")
        if isinstance(self.number, bool) or not isinstance(self.number, int) or self.number < 1:
            raise ReleaseError(f"an item's number is a whole number from 1; got {self.number!r}")

    @classmethod
    def of(cls, repo: str, number: int) -> Ref:
        return cls(repo.lower(), number)

    def short(self, home: str) -> str:
        """`#N` in the home repository, `owner/name#N` elsewhere"""
        return f"#{self.number}" if self.repo == home.lower() else str(self)

    def __str__(self) -> str:
        return f"{self.repo}#{self.number}"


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


# The order the record lists the kinds in, the most evidenced first: a cluster is a session's
# judgment with its case, a duplicate the command's count of shared phrases
KIND_RANK = {Kind.CLUSTER: 0, Kind.DUPLICATE: 1, Kind.FOCUS: 2, Kind.NO_GOAL: 3, Kind.IDLE_GOAL: 4}
MAINTAINER_KINDS = frozenset({Kind.FOCUS, Kind.NO_GOAL, Kind.IDLE_GOAL})  # spec 108: the maintainer's moves


def _hex(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:8]


def proposal_id(kind: Kind, items: Iterable[Ref]) -> ProposalId:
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
    items: tuple[Ref, ...]
    evidence: Evidence
    fingerprint: Fingerprint
    score: float = 0.0

    def rank(self) -> tuple[int, float, str]:
        return (KIND_RANK[self.kind], -self.score, self.id.value)

    def record(self, home: str, state: str) -> dict[str, Any]:
        return {
            "id": self.id.value,
            "kind": self.kind.value,
            "items": [r.short(home) for r in self.items],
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
COMMENTS = 10  # an issue's newest comments, where its verdict and hold sentences are
CLOSERS = 10
AUTHOR = "author { login __typename }"
ISSUE_FIELDS = (
    f"number title body createdAt updatedAt lastEditedAt labels(first: {LABELS}) {{ nodes {{ name }} }}"
    " parent { number repository { nameWithOwner } }"
    f" blockedBy(first: {BLOCKERS}) {{ nodes {{ number state closedAt repository {{ nameWithOwner }} }} }}"
    f" comments(last: {COMMENTS}) {{ nodes {{ {AUTHOR} authorAssociation body createdAt }} }}"
)
PULL_FIELDS = (
    f"number title body createdAt updatedAt headRefOid labels(first: {LABELS}) {{ nodes {{ name }} }}"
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

    ref: Ref
    pull: bool
    title: str
    body: str
    created: dt.datetime
    updated: dt.datetime
    edited: str | None  # lastEditedAt as GitHub wrote it, None when never edited
    labels: frozenset[str]
    parent: Ref | None = None
    blockers: tuple[Ref, ...] = ()  # the open items it is blocked by
    comments: tuple[Said, ...] = ()
    head: str | None = None  # a pull request's headRefOid
    closes: tuple[Ref, ...] = ()  # the issues a pull request closes

    def node(self) -> dict[str, Any]:
        return {"number": self.ref.number, "comments": {"nodes": [c.node() for c in self.comments]}}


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


def _ref(node: object) -> Ref:
    if not isinstance(node, dict) or not item_list.whole(node.get("number")):
        raise refused("a linked item needs its number", node)
    repo = node.get("repository")
    owned = repo.get("nameWithOwner") if isinstance(repo, dict) else None
    if not isinstance(owned, str):
        raise refused("a linked item needs its repository", node)
    return Ref.of(owned, node["number"])


def _text(node: Mapping[str, Any], key: str) -> str:
    value = node.get(key)
    if value is None and key == "body":
        return ""
    if not isinstance(value, str):
        raise refused(f"an item's {key} must be text", node)
    return value


def item_of(node: object, repo: str, pull: bool) -> Item:
    """One node of a full page; any other shape is refused"""
    if not isinstance(node, dict) or not item_list.whole(node.get("number")):
        raise refused("an item needs its number", node)
    edited = node.get("lastEditedAt")
    if edited is not None and not isinstance(edited, str):
        raise refused("lastEditedAt must be a timestamp or null", node)
    common = (
        Ref.of(repo, node["number"]),
        pull,
        _text(node, "title"),
        _text(node, "body"),
        item_list.moment(node.get("createdAt"), "createdAt"),
        item_list.moment(node.get("updatedAt"), "updatedAt"),
        edited,
        item_list.names(node),
    )
    if pull:
        head = node.get("headRefOid")
        if not isinstance(head, str):
            raise refused("a pull request needs its headRefOid", node)
        closes = tuple(_ref(n) for n in _nodes(node, "closingIssuesReferences"))
        return Item(*common, head=head, closes=closes)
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
    return Item(*common, parent=None if parent is None else _ref(parent), blockers=blockers, comments=tuple(said))


def _page(answer: Mapping[str, Any], connection: str) -> tuple[list[object], str | None]:
    nodes, info = item_list.page_of(item_list.repository(answer), connection)
    return nodes, info["endCursor"] if info["hasNextPage"] else None


def read_full(repo: str, graphql: GraphQL, limit: int = LIMIT) -> tuple[list[Item], bool]:
    """S-145-14: a repository's open issues, then its open pull requests, each the most recently
    updated first, in pages of PAGE, at most limit items in all; and whether more were left"""
    owner, _, name = repo.partition("/")
    found: list[Item] = []
    partial = False
    for connection, fields, pull in (("issues", ISSUE_FIELDS, False), ("pullRequests", PULL_FIELDS, True)):
        after: str | None = None
        while True:
            room = limit - len(found)
            if room <= 0:
                partial = True
                break
            variables = {"owner": owner, "name": name} | ({} if after is None else {"after": after})
            nodes, after = _page(graphql(full_query(connection, fields, after, min(PAGE, room)), variables), connection)
            found += (item_of(n, repo, pull) for n in nodes)
            if after is None:
                break
    return found, partial


@dataclass(frozen=True, slots=True)
class Pool:
    """The open items read, by reference; home is the repository the review runs in"""

    home: str
    items: Mapping[Ref, Item]
    partial: bool = False

    def issues(self) -> list[Item]:
        return [i for _, i in sorted(self.items.items()) if not i.pull]

    def pulls(self) -> list[Item]:
        return [i for _, i in sorted(self.items.items()) if i.pull]

    def open_issue(self, ref: Ref) -> bool:
        found = self.items.get(ref)
        return found is not None and not found.pull


# -- joins: two items already tied in any form (S-145-3) ----------------------------------------

_MARKER = "Triage:"  # triage_state.py's default --marker


def _same(repo: str, match: re.Match[str]) -> Ref:
    owner, name = match["owner"], match["name"]
    return Ref.of(repo if owner is None else f"{owner}/{name}", int(match["num"]))


def joins(pool: Pool, bot_login: str | None) -> dict[Ref, set[Ref]]:
    """Each open issue's joins to other open items, both ways: a parent and its sub-issue, a
    blocked-by relation, a strict `Depends on` line, and a trusted hold sentence of one naming
    the other (triage_state.py's trusted_holds, D-16)"""
    ts = triage_states.script()
    found: dict[Ref, set[Ref]] = {ref: set() for ref in pool.items}

    def tie(a: Ref, b: Ref) -> None:
        if a != b and a in found and b in found:
            found[a].add(b)
            found[b].add(a)

    for item in pool.issues():
        ref = item.ref
        if item.parent is not None:
            tie(ref, item.parent)
        for blocker in item.blockers:
            tie(ref, blocker)
        named, _ = item_list.depends_waits(item.body, ref.repo)
        for repo, number in named:
            tie(ref, Ref.of(repo, number))
        owner, _, name = ref.repo.partition("/")
        for owner_, name_, number in ts.trusted_holds(item.node(), (owner, name), bot_login):
            tie(ref, Ref.of(f"{owner_}/{name_}", number))
    return found


def open_pulls(pool: Pool) -> dict[Ref, list[Ref]]:
    """Each open issue's open pull requests, by GitHub's closing references"""
    found: dict[Ref, list[Ref]] = {}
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
    """A body's lines outside ``` or ~~~ fences, less its `Depends on` lines"""
    kept: list[str] = []
    fenced = False
    for line in body.replace("\r\n", "\n").split("\n"):
        if item_list.FENCE.match(line):
            fenced = not fenced
            continue
        if not fenced and item_list.DEPENDS.fullmatch(line) is None:
            kept.append(line)
    return kept


def phrases(body: str) -> list[str]:
    """Every eight-word phrase of a body's prose, its words lowercased, in order"""
    words = _WORD.findall("\n".join(prose(body)).lower())
    return [" ".join(words[i : i + SHINGLE]) for i in range(len(words) - SHINGLE + 1)]


def _names(body: str, ref: Ref, home: str) -> str | None:
    """The first line of body naming ref (`#N` in its own repo, or `owner/name#N`), stripped"""
    for line in body.replace("\r\n", "\n").split("\n"):
        for m in item_list.REFERENCE.finditer(line):
            named = Ref.of(home if m["owner"] is None else f"{m['owner']}/{m['name']}", int(m["num"]))
            if named == ref:
                return line.strip()
    return None


def duplicates(pool: Pool, joined: Mapping[Ref, set[Ref]]) -> list[Proposal]:
    """S-145-3: two open issues sharing at least SHARED phrases no third open item holds, joined
    in no form; each issue in at most one, the pair with the most; the newer closed, unless only
    the newer has an open pull request. Ranked by shared phrases, most first"""
    held: dict[Ref, list[str]] = {i.ref: phrases(i.body) for i in pool.items.values()}
    frequency: dict[str, int] = {}
    for found in held.values():
        for phrase in set(found):
            frequency[phrase] = frequency.get(phrase, 0) + 1
    rare: dict[Ref, set[str]] = {
        i.ref: {p for p in held[i.ref] if frequency[p] == 2} for i in pool.issues()
    }  # a phrase two items hold: a third holds none
    owners: dict[str, list[Ref]] = {}
    for ref, kept in rare.items():
        for phrase in kept:
            owners.setdefault(phrase, []).append(ref)
    counts: dict[tuple[Ref, Ref], int] = {}
    for pair in owners.values():
        if len(pair) == 2:
            a, b = sorted(pair)
            counts[(a, b)] = counts.get((a, b), 0) + 1
    pulls = open_pulls(pool)
    taken: set[Ref] = set()
    found_: list[Proposal] = []
    for (a, b), shared in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        if shared < SHARED or b in joined.get(a, set()) or a in taken or b in taken:
            continue
        taken |= {a, b}
        older, newer = sorted((pool.items[a], pool.items[b]), key=lambda i: (i.created, i.ref))
        close, keep = newer, older
        if pulls.get(newer.ref) and not pulls.get(older.ref):
            close, keep = older, newer
        phrase = next(p for p in held[close.ref] if p in rare[keep.ref] and p in rare[close.ref])
        cites = _names(close.body, keep.ref, close.ref.repo) or _names(keep.body, close.ref, keep.ref.repo)
        home = pool.home
        evidence = {
            "close": close.ref.short(home),
            "keep": keep.ref.short(home),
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
    """A body's code spans outside fences and `Depends on` lines, normalized: lowercased, the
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

    of: Mapping[Ref, frozenset[str]]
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

    def rarest(self, ref: Ref, count: int) -> list[str]:
        return sorted(self.of[ref], key=lambda s: (self.frequency.get(s, 0), s))[:count]


def references(pool: Pool, joined: Mapping[Ref, set[Ref]]) -> list[dict[str, str]]:
    """Each open issue whose body names another open issue outside a `Depends on` line, with no
    join between the two, with the sentence that names it, once per pair"""
    found: list[dict[str, str]] = []
    for item in pool.issues():
        seen: set[Ref] = set()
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
                            "item": item.ref.short(pool.home),
                            "names": named.short(pool.home),
                            "sentence": sentence.strip(),
                        }
                    )
    return found


def near(pool: Pool, joined: Mapping[Ref, set[Ref]], held: Spans) -> list[dict[str, Any]]:
    """Two open issues with no join whose code spans give a cosine of at least NEAR, each span
    weighted by its inverse frequency over the open issues, with the spans they share, rarest
    first; the closest pairs first"""
    issues = [i.ref for i in pool.issues()]
    total = len(issues)
    norms = {r: math.sqrt(sum(held.weight(s, total) ** 2 for s in held.of[r])) for r in issues}
    found: list[tuple[float, Ref, Ref, list[str]]] = []
    for a, b in itertools.combinations(issues, 2):
        shared = held.of[a] & held.of[b]
        if not shared or not norms[a] or not norms[b] or b in joined.get(a, set()):
            continue
        cosine = sum(held.weight(s, total) ** 2 for s in shared) / (norms[a] * norms[b])
        if cosine >= NEAR:
            found.append((cosine, a, b, sorted(shared, key=lambda s: (held.frequency.get(s, 0), s))))
    found.sort(key=lambda f: (-f[0], f[1], f[2]))
    return [
        {"items": [a.short(pool.home), b.short(pool.home)], "cosine": round(c, 2), "spans": shared}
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
    """An issue's newest trusted triage verdict's goals (triage_state.py's VERDICT_SERVES)"""
    ts = triage_states.script()
    body = ts.trusted_verdict([c.node() for c in item.comments], _MARKER, bot_login)
    if body is None:
        return Serves(())
    found = ts.VERDICT_SERVES.search(ts.first_line(body))
    return Serves(tuple(ts.GOAL_IDS.findall(found.group(1))) if found else ())


def plan_serves(item: Item, line: PlanServes) -> Serves | None:
    """A pull request's plan's `Serves:` line, None without one (pr_gate.py's plan_serves)"""
    serves = line(item.body)
    if serves is None:
        return None
    quality = QUALITY_BAR in serves.lower() or _QUALITY.search(serves) is not None
    return Serves(tuple(_GOAL.findall(serves)), quality)


def served(pool: Pool, bot_login: str | None, line: PlanServes) -> dict[Ref, Serves | None]:
    return {i.ref: plan_serves(i, line) if i.pull else verdict_serves(i, bot_login) for i in pool.items.values()}


def against_direction(pool: Pool, serves: Mapping[Ref, Serves | None], direction: Direction | None) -> list[Proposal]:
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
            "pull": pull.ref.short(pool.home),
            "serves": list(said.goals),
            "open_goals": sorted(listed),
        }
        print_ = fingerprint(str(pull.ref), pull.head or "", *sorted(listed))
        found.append(Proposal(proposal_id(Kind.NO_GOAL, (pull.ref,)), Kind.NO_GOAL, (pull.ref,), evidence, print_))
    naming: dict[str, list[Ref]] = {}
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


def project_head(pool: Pool, ref: Ref) -> Ref | None:
    """The project head an item belongs to: itself, or the nearest ancestor labelled project; a
    pull request's is that of the first issue it closes"""
    item = pool.items.get(ref)
    if item is not None and item.pull:
        return next((h for h in (project_head(pool, c) for c in item.closes) if h is not None), None)
    seen: set[Ref] = set()
    while item is not None and item.ref not in seen:
        if PROJECT in item.labels:
            return item.ref
        seen.add(item.ref)
        item = None if item.parent is None else pool.items.get(item.parent)
    return None


def holds(pool: Pool) -> dict[Ref, int]:
    """For each head, the open items outside its project that its own open sub-issues hold by a
    blocked-by relation"""
    found: dict[Ref, int] = {}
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
        fewest = min((r for r in active if r != best), key=lambda r: (held[r], r))
        slot = {"hold": fewest.short(pool.home)}
    home = pool.home
    evidence = {
        "focus": best.short(home),
        "unfocus": None if current is None else current.short(home),
        "slot": slot,
        "holds": {r.short(home): held[r] for r in sorted(held)},
        "slots": slots,
    }
    items = (best,) if current is None else (best, current)
    print_ = fingerprint(str(best), "" if current is None else str(current), *(f"{r}={held[r]}" for r in sorted(held)))
    return [Proposal(proposal_id(Kind.FOCUS, items), Kind.FOCUS, items, evidence, print_, held[best])]


# -- clusters: a session's judgment, recorded with `pool propose cluster` -----------------------


def cluster(pool: Pool, root: Ref, members: Sequence[Ref], case: str) -> Proposal:
    """A root-cause cluster with its evidence: the root, the members, each member's open pull
    requests, and the session's case; its fingerprint over each one's lastEditedAt"""
    pulls = open_pulls(pool)
    home = pool.home
    ordered = sorted(members)
    evidence = {
        "root": root.short(home),
        "members": [m.short(home) for m in ordered],
        "pulls": {m.short(home): [p.short(home) for p in pulls.get(m, [])] for m in ordered},
        "case": case,
    }
    items = (root, *ordered)
    edits = (f"{r}={pool.items[r].edited or ''}" if r in pool.items else str(r) for r in items)
    return Proposal(proposal_id(Kind.CLUSTER, items), Kind.CLUSTER, items, evidence, fingerprint(*edits), len(ordered))


def waits_on(pool: Pool, start: Ref) -> set[Ref]:
    """Every open item start waits on, through blocked-by relations, transitively"""
    found: set[Ref] = set()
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
    pool: Pool, joined: Mapping[Ref, set[Ref]], serves: Mapping[Ref, Serves | None], held: Spans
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
                "number": ref.short(home),
                "kind": "pull" if item.pull else "issue",
                "title": item.title,
                "serves": [] if said is None else [*said.goals, *([QUALITY_BAR] if said.quality else [])],
                "labels": sorted(item.labels),
                "project": None if head is None else head.short(home),
                "joins": [j.short(home) for j in sorted(joined.get(ref, set()))],
                "pulls": [p.short(home) for p in pulls.get(ref, [])],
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
    joined: Mapping[Ref, set[Ref]] = field(default_factory=dict)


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
RECORD_MARKER = "<!-- shipmill:pool-review -->"
OPEN_CAP = 30  # open proposals the body lists
NEW_CAP = 10  # new proposals one run adds (G-22)
RECORD_COMMENTS = 100  # the record's newest comments read: its runs and its decline notes
_RUN = re.compile(r"^<!-- shipmill:pool-run (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}Z) -->$")
_STATE = re.compile(r"^<!-- shipmill:pool-state open=([0-9a-f]{8}) direction=([0-9a-f]{8}|none) -->$", re.MULTILINE)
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


def minute(at: dt.datetime) -> str:
    """A run's time: UTC, ISO 8601 to the minute"""
    return at.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%MZ")


def run_marker(at: dt.datetime) -> str:
    return f"<!-- shipmill:pool-run {minute(at)} -->"


def parse_ref(text: str) -> Ref:
    found = _REF.fullmatch(text)
    if found is None:
        raise ReleaseError(f"the pool review's record names {text!r}, which is no owner/name#N")
    return Ref.of(found["repo"], int(found["number"]))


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
            return f"{', '.join(e['members'])} wait on {e['root']} as their root cause: {e['case']}"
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
    lines = [
        RECORD_MARKER,
        "The pool review's open proposals, ranked (spec 145). `shipmill pool take <P-id>` takes one the App may "
        f'take; decline one with `shipmill decision note {number} --by <login> --text "decline P-<id>: <why>" '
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


def run_comment(at: dt.datetime, open_digest: str, direction: str, count: int, lines: Sequence[str]) -> str:
    head = [
        run_marker(at),
        f"<!-- shipmill:pool-state open={open_digest} direction={direction} -->",
        f"Pool review run: {count} open proposals.",
        "",
    ]
    return "\n".join([*head, *(lines or ["Nothing proposed, taken, declined, or lapsed."])]) + "\n"


@dataclass(frozen=True, slots=True)
class Run:
    """One run comment: its id (REST's, to edit it), when it was posted, the run's time, its
    body, and the open set and direction digests it ran on"""

    id: str
    created: dt.datetime
    time: dt.datetime
    body: str
    open_digest: str | None
    direction: str | None


@dataclass(frozen=True, slots=True)
class Happened:
    """One event line of a run comment"""

    event: Event
    id: ProposalId
    fingerprint: Fingerprint
    kind: Kind | None
    items: tuple[Ref, ...]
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


RECORD_QUERY = (
    "query($owner: String!, $name: String!) { viewer { login } repository(owner: $owner, name: $name) {"
    f' issues(states: OPEN, labels: ["{POOL_REVIEW}"], first: 10,'
    " orderBy: {field: CREATED_AT, direction: ASC}) { nodes { number author { login __typename }"
    " editor { login __typename } body"
    f" comments(last: {RECORD_COMMENTS}) {{ nodes {{ databaseId {AUTHOR} authorAssociation body createdAt }} }}"
    " } } } }"
)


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
    labelled shipmill-pool-review whose body starts with the marker and whose author is the App"""
    owner, _, name = repo.partition("/")
    answer = graphql(RECORD_QUERY, {"owner": owner, "name": name})
    data = answer.get("data")
    viewer = data.get("viewer") if isinstance(data, dict) else None
    bot = viewer.get("login") if isinstance(viewer, dict) else None
    if not isinstance(bot, str) or not bot:
        raise refused("the answer names no viewer, so whose record is whose can't be read", answer)
    ts = triage_states.script()
    for node in _nodes(item_list.repository(answer), "issues"):
        if not isinstance(node, dict) or not item_list.whole(node.get("number")):
            raise refused("a record issue needs its number", node)
        text = str(node.get("body") or "")
        if ts.first_line(text) != RECORD_MARKER or not ts.same_login(author(node.get("author")), bot):
            continue
        editor = node.get("editor")
        trusted = editor is None or ts.same_login(author(editor), bot)
        proposals = tuple(deserialized(d) for d in map(_read_hidden, text.splitlines()) if d) if trusted else ()
        runs: list[Run] = []
        events: list[Happened] = []
        times: list[dt.datetime] = []
        comments = _nodes(node, "comments")
        for c in comments:
            if not isinstance(c, dict):
                raise refused("a record comment must be an object", c)
            created = item_list.moment(c.get("createdAt"), "a record comment's createdAt")
            times.append(created)
            said = str(c.get("body") or "")
            run = _RUN.fullmatch(ts.first_line(said))
            if run is None or not ts.same_login(author(c.get("author")), bot):
                continue
            state = _STATE.search(said)
            at = dt.datetime.strptime(run.group(1), "%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.UTC)
            ident = c.get("databaseId")
            if not item_list.whole(ident):
                raise refused("a run comment needs its databaseId", c)
            runs.append(
                Run(str(ident), created, at, said, state.group(1) if state else None, state.group(2) if state else None)
            )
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
